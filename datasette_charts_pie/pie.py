"Pie and donut charts: each value of a category as a share of the whole"

from __future__ import annotations

from datasette_charts import SOURCE_CTE, Candidate, Channel, CompiledQuery

from .base import (
    PieChartType,
    aggregate_sql,
    category_columns,
    label_sql,
    lower_first,
    measure_sql,
    null_penalty,
    quote,
    value_name,
    value_title,
)

DEFAULT_LIMIT = 6
# seriesColor() has eight colors: everything after them would be "Other" gray
MOST_SLICES = 8
ORDER_BY = {
    "-value": "t.value desc, t.key",
    # Smallest first is not offered: slices always run largest first
    "value": "t.value desc, t.key",
    "key": "t.key",
    "-key": "t.key desc",
}
# What a category needs to be suggested as a pie
MIN_VALUES = 3
MAX_VALUES = 6
MAX_NULL_RATE = 0.2
MAX_TOP_SHARE = 0.9
MIN_SMALLEST_SHARE = 0.02
MAX_CANDIDATES = 2


class PieBase(PieChartType):
    js_file = "pie.js"
    channels = [
        Channel(
            name="x",
            label="Slices",
            roles=("category", "boolean", "foreign_key"),
            allows_limit=True,
            allows_sort=True,
        ),
        Channel(
            name="y",
            label="Value",
            roles=("measure",),
            aggregates=("count", "sum"),
            column_required=False,
        ),
    ]
    max_rows = MOST_SLICES + 1
    annotation_types = ("text",)
    annotation_axes = {}
    hole = False

    def limit(self, spec: dict) -> int:
        "The spec's limit, clamped to the most slices a pie can color"
        limit = spec["encoding"]["x"].get("limit") or DEFAULT_LIMIT
        return max(1, min(int(limit), MOST_SLICES))

    def compile(self, spec, source, profile) -> CompiledQuery:
        encoding = spec["encoding"]
        x = encoding["x"]
        y = encoding.get("y") or {"aggregate": "count"}
        limit = self.limit(spec)
        order = ORDER_BY[x.get("sort") or "-value"]
        label = label_sql(profile, x["column"], "t.key")
        columns = "t.key as key, t.is_other as is_other, t.value as value"
        columns += ", n.negative as negative"
        if label:
            columns += f", {label} as label"
        # "Other" is always on, and only groups above zero are slices. The
        # count of groups below zero comes back on every row, and on a row of
        # its own when no group is above zero, so the renderer can say why
        # it cannot draw a pie.
        sql = f"""{source.with_clause()},
_chart_base as (
  select {quote(x["column"])} as k, {measure_sql(y)} as v from {SOURCE_CTE}
),
_chart_grouped as (select k as key, {aggregate_sql(y)} as value from _chart_base group by 1),
_chart_ranked as (
  select key, value, row_number() over (order by value desc, key) as rn
  from _chart_grouped where value > 0
),
_chart_negative as (select count(*) as negative from _chart_grouped where value < 0)
select {columns}
from _chart_negative n left join (
  select case when rn <= :chart_limit then key end as key,
    max(rn > :chart_limit) as is_other, sum(value) as value
  from _chart_ranked group by min(rn, :chart_limit + 1)
) t on 1
where t.is_other is not null or n.negative > 0
order by t.is_other, {order}
limit :chart_limit + 1"""
        return CompiledQuery(
            sql=sql,
            params={**(source.params or {}), "chart_limit": limit},
            max_rows=limit + 1,
            meta={
                "x": x["column"],
                "y": value_title(y),
                # For the chart's text alternative
                "title": self.title(spec),
                "limit": limit,
                "hole": self.hole,
                **self.all_options(spec),
            },
        )

    def title(self, spec) -> str:
        encoding = spec["encoding"]
        return "Share of {} by {}".format(
            lower_first(value_title(encoding.get("y"))), encoding["x"]["column"]
        )


class PieChart(PieBase):
    name = "pie"
    label = "Pie chart"
    description = "Each value of a category as a share of the whole, for up to 8 values"
    icon = (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M12.5 12.5V3.5a9 9 0 1 1-9 9z"/>'
        '<path d="M11 11H2a9 9 0 0 1 9-9z"/></svg>'
    )
    options = {
        "labels": {
            "label": "Labels",
            "values": ["percent", "value", "none"],
            "default": "percent",
        },
        "sweep": {"label": "Shape", "values": ["full", "half"], "default": "full"},
    }

    def candidates(self, profile) -> list:
        found = []
        for column in category_columns(profile):
            distinct = column.distinct_count or 0
            top = column.top_values or []
            non_null = column.non_null or 0
            # Every value has to be in top_values to know the smallest share
            if not (MIN_VALUES <= distinct <= MAX_VALUES) or len(top) != distinct:
                continue
            if column.null_rate >= MAX_NULL_RATE or not non_null:
                continue
            counts = [count for _, count in top]
            nulls = (column.type_counts or {}).get("null", 0)
            top_share = counts[0] / non_null
            min_share = min(counts) / non_null
            if top_share > MAX_TOP_SHARE or min_share < MIN_SMALLEST_SHARE:
                continue
            # Values that are all about as common as each other: core's test
            if max(counts) - min(counts) <= 0.2 * max(counts):
                continue
            score = (
                0.50
                + (0.04 if distinct <= 4 else 0)
                - null_penalty(column.null_rate, 0.4)
            )
            found.append(
                Candidate(
                    spec=self.spec(
                        {
                            "x": {
                                "column": column.name,
                                "limit": DEFAULT_LIMIT,
                                "other": True,
                            },
                            "y": {"aggregate": "count"},
                        }
                    ),
                    score=round(score, 4),
                    # Of all rows, nulls included, as the pie shows them
                    reason="{} has {} values; {} makes up {}% of rows".format(
                        column.name,
                        distinct,
                        value_name(top[0][0]),
                        round(100 * counts[0] / (non_null + nulls)),
                    ),
                    signals={
                        "distinct": distinct,
                        "null_rate": column.null_rate,
                        "top_share": round(top_share, 4),
                        "min_share": round(min_share, 4),
                    },
                )
            )
        # The best first, ties by column position (sorted() is stable)
        found = sorted(found, key=lambda candidate: -candidate.score)
        return found[:MAX_CANDIDATES]


class DonutChart(PieBase):
    name = "donut"
    label = "Donut chart"
    description = "A pie chart with a hole in the middle that shows the total"
    icon = (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M12.5 3.5a9 9 0 1 1-9 9H8a4.5 4.5 0 1 0 4.5-4.5z"/>'
        '<path d="M2 11a9 9 0 0 1 9-9v4.5A4.5 4.5 0 0 0 6.5 11z"/></svg>'
    )
    options = {
        **PieChart.options,
        "center": {"label": "Center", "values": ["total", "none"], "default": "total"},
    }
    hole = True
    # Never proposed: it would duplicate the pie of the same column (P2)
