"Sunburst charts: two categories as rings, the outer one inside the inner"

from __future__ import annotations

from datasette_charts import SOURCE_CTE, Channel, CompiledQuery

from .base import (
    PieChartType,
    aggregate_sql,
    label_sql,
    measure_sql,
    quote,
    value_title,
)

DEFAULT_X_LIMIT = 6
DEFAULT_SERIES_LIMIT = 5
# seriesColor() has eight colors, one for each inner slice
MOST_PARENTS = 8
# Tints of a parent's color, the palest for "Other"
MOST_CHILDREN = 8
CATEGORY_ROLES = ("category", "boolean", "foreign_key")


class SunburstChart(PieChartType):
    name = "sunburst"
    label = "Sunburst chart"
    description = (
        "Two categories as rings: each slice of the inner ring broken down"
        " by a second column"
    )
    js_file = "sunburst.js"
    icon = (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M12.5 7V3.5a8.5 8.5 0 0 1 8.5 8.5h-3.5a5 5 0 0 0-5-5z"/>'
        '<path d="M21 13.5a8.5 8.5 0 0 1-8.5 8.5v-3.5a5 5 0 0 0 5-5z"/>'
        '<path d="M11 22a8.5 8.5 0 0 1 0-17V8.5a3.5 3.5 0 0 0 0 7z"/>'
        '<path d="M12.5 9a3 3 0 0 1 3 3h-3z"/></svg>'
    )
    channels = [
        Channel(
            name="x",
            label="Inner ring",
            roles=CATEGORY_ROLES,
            allows_limit=True,
        ),
        Channel(
            name="series",
            label="Outer ring",
            roles=CATEGORY_ROLES,
            allows_limit=True,
        ),
        Channel(
            name="y",
            label="Value",
            roles=("measure",),
            aggregates=("count", "sum"),
            column_required=False,
        ),
    ]
    # 8 inner slices of 8 outer slices and "Other", and the inner "Other"
    max_rows = MOST_PARENTS * (MOST_CHILDREN + 1) + 1
    annotation_types = ("text",)
    annotation_axes = {}

    def validate(self, spec, columns):
        errors = super().validate(spec, columns)
        encoding = spec.get("encoding") if isinstance(spec, dict) else None
        if isinstance(encoding, dict):
            x, series = encoding.get("x"), encoding.get("series")
            if (
                isinstance(x, dict)
                and isinstance(series, dict)
                and x.get("column") is not None
                and x.get("column") == series.get("column")
            ):
                errors.append("series must be a different column from x")
        return errors

    def limits(self, spec: dict) -> tuple:
        "The inner and outer limits, clamped to the most each ring can color"
        encoding = spec["encoding"]
        x_limit = encoding["x"].get("limit") or DEFAULT_X_LIMIT
        series_limit = encoding["series"].get("limit") or DEFAULT_SERIES_LIMIT
        return (
            max(1, min(int(x_limit), MOST_PARENTS)),
            max(1, min(int(series_limit), MOST_CHILDREN)),
        )

    def compile(self, spec, source, profile) -> CompiledQuery:
        encoding = spec["encoding"]
        x, series = encoding["x"], encoding["series"]
        y = encoding.get("y") or {"aggregate": "count"}
        x_limit, series_limit = self.limits(spec)
        columns = "parent, parent_is_other, child, child_is_other, value"
        parent_label = label_sql(profile, x["column"], "t.parent")
        child_label = label_sql(profile, series["column"], "t.child")
        if parent_label:
            columns += f", {parent_label} as parent_label"
        if child_label:
            columns += f", {child_label} as child_label"
        max_rows = x_limit * (series_limit + 1) + 1
        # Children are ranked within each parent, which is what makes this a
        # hierarchy and not a stacked bar bent round. The inner "Other" is one
        # row, with no breakdown. Cells at or below zero are left out.
        sql = f"""{source.with_clause()},
_chart_base as (
  select {quote(x["column"])} as p, {quote(series["column"])} as c,
    {measure_sql(y)} as v
  from {SOURCE_CTE}
),
_chart_cells as (
  select p, c, {aggregate_sql(y)} as value from _chart_base
  group by 1, 2 having value > 0
),
_chart_parents as (
  select p, row_number() over (order by sum(value) desc, p) as prn
  from _chart_cells group by 1
),
_chart_children as (
  select cells.p, cells.c, cells.value, parents.prn,
    row_number() over (partition by cells.p order by cells.value desc, cells.c) as crn
  from _chart_cells cells join _chart_parents parents on parents.p is cells.p
)
select {columns} from (
  select
    case when prn <= :chart_x_limit then p end as parent,
    max(prn > :chart_x_limit) as parent_is_other,
    case when prn <= :chart_x_limit and crn <= :chart_series_limit then c end as child,
    max(prn > :chart_x_limit or crn > :chart_series_limit) as child_is_other,
    sum(value) as value,
    min(prn, :chart_x_limit + 1) as parent_position,
    case when prn > :chart_x_limit then 0
      else min(crn, :chart_series_limit + 1) end as child_position
  from _chart_children
  group by parent_position, child_position
) t
order by parent_position, child_position
limit {max_rows}"""
        return CompiledQuery(
            sql=sql,
            params={
                **(source.params or {}),
                "chart_x_limit": x_limit,
                "chart_series_limit": series_limit,
            },
            max_rows=max_rows,
            meta={
                "x": x["column"],
                "series": series["column"],
                "y": value_title(y),
                # For the chart's text alternative
                "title": self.title(spec),
                "limit": x_limit,
                "series_limit": series_limit,
            },
        )

    def title(self, spec) -> str:
        encoding = spec["encoding"]
        return "{} by {}, then {}".format(
            value_title(encoding.get("y")),
            encoding["x"]["column"],
            encoding["series"]["column"],
        )

    # Never proposed: the profile cannot tell whether series nests inside x
