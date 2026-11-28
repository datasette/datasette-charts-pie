"Rose charts: a count or an aggregate around a cycle of months, weekdays or hours"

from __future__ import annotations

import datetime

from datasette_charts import SOURCE_CTE, Candidate, Channel, CompiledQuery

from .base import (
    PieChartType,
    SpecError,
    aggregate_sql,
    measure_sql,
    null_penalty,
    plural,
    quote,
    value_title,
)

# The key for each step of each cycle, from a date and time as SQLite's date
# functions take it
CYCLE_KEYS = {
    "month": "cast(strftime('%m', {args}) as integer)",
    # Monday is 0, as weeks start on Monday in core
    "weekday": "(cast(strftime('%w', {args}) as integer) + 6) % 7",
    "hour": "cast(strftime('%H', {args}) as integer)",
}
CYCLE_STEPS = {"month": 12, "weekday": 7, "hour": 24}
CYCLE_NAMES = {
    "month": "month of the year",
    "weekday": "day of the week",
    "hour": "hour of the day",
}
# The shortest span of time that gets each cycle suggested, in days, longest
# cycle first, and the unit its span is described in
SUGGEST_SPANS = [
    ("month", 2 * 365, "year", 365.25),
    ("weekday", 8 * 7, "week", 7),
    ("hour", 7, "day", 1),
]
SCORE = 0.46
MAX_CANDIDATES = 2


def time_args(column: str, kind: str) -> str:
    "A column as SQLite's date functions need it, for its temporal kind"
    q = quote(column)
    if kind == "unix_seconds":
        return f"{q}, 'unixepoch'"
    if kind == "unix_ms":
        return f"{q} / 1000, 'unixepoch'"
    return q


def parse_iso(value) -> datetime.datetime | None:
    "The start of an ISO 8601 date or datetime, as the profile writes them"
    if not value:
        return None
    text = str(value).strip().replace("T", " ")
    for fmt, length in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.datetime.strptime(text[:length], fmt)
        except ValueError:
            continue
    return None


def span_days(temporal) -> float | None:
    "How many days there are between a column's earliest and latest times"
    start, end = parse_iso(temporal.min), parse_iso(temporal.max)
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds() / 86400)


class RoseChart(PieChartType):
    name = "rose"
    label = "Rose chart"
    description = (
        "A count or an aggregate for each month of the year, day of the week"
        " or hour of the day, drawn around a circle"
    )
    js_file = "rose.js"
    icon = (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M12 12 12 2a10 10 0 0 1 7.07 2.93z"/>'
        '<path d="M12 12l5-5a7.07 7.07 0 0 1 2.07 5z"/>'
        '<path d="M12 12h8.5a8.5 8.5 0 0 1-2.49 6.01z"/>'
        '<path d="M12 12l4 4a5.66 5.66 0 0 1-4 1.66z"/>'
        '<path d="M12 12v7a7 7 0 0 1-4.95-2.05z"/>'
        '<path d="M12 12l-3 3a4.24 4.24 0 0 1-1.24-3z"/>'
        '<path d="M12 12H3a9 9 0 0 1 2.64-6.36z"/>'
        '<path d="M12 12 7.76 7.76A6 6 0 0 1 12 6z"/></svg>'
    )
    channels = [
        Channel(name="x", label="Date or time", roles=("temporal",)),
        Channel(
            name="y",
            label="Value",
            roles=("measure",),
            aggregates=("count", "sum", "avg", "min", "max", "count_distinct"),
            column_required=False,
        ),
    ]
    options = {
        "cycle": {
            "label": "Around",
            "values": ["month", "weekday", "hour"],
            "default": "month",
        },
    }
    max_rows = 24
    annotation_types = ("text",)
    annotation_axes = {}

    def compile(self, spec, source, profile) -> CompiledQuery:
        encoding = spec["encoding"]
        x = encoding["x"]
        y = encoding.get("y") or {"aggregate": "count"}
        cycle = self.option(spec, "cycle")
        column = x["column"]
        column_profile = profile.column(column) if profile else None
        temporal = column_profile.temporal if column_profile else None
        # These pass validate(), which only sees column names
        if temporal is None:
            raise SpecError(f"{column} is not a date or time column")
        if temporal.kind == "year":
            raise SpecError("A column of years has no months, weekdays or hours")
        if temporal.kind == "iso_date" and cycle == "hour":
            raise SpecError(f"{column} holds dates with no time of day")
        key = CYCLE_KEYS[cycle].format(args=time_args(column, temporal.kind))
        # A value SQLite cannot read as a time has no key, and is left out.
        # Steps with no rows are not returned: the renderer draws them empty.
        sql = f"""{source.with_clause()},
_chart_base as (select {key} as k, {measure_sql(y)} as v from {SOURCE_CTE})
select k as key, {aggregate_sql(y)} as value
from _chart_base where k is not null
group by 1 order by 1
limit {self.max_rows + 1}"""
        return CompiledQuery(
            sql=sql,
            params=dict(source.params or {}),
            max_rows=self.max_rows,
            meta={
                "x": column,
                "y": value_title(y),
                # For the chart's text alternative
                "title": self.title(spec),
                "cycle": cycle,
            },
        )

    def title(self, spec) -> str:
        encoding = spec["encoding"]
        return "{} by {} ({})".format(
            value_title(encoding.get("y")),
            CYCLE_NAMES[self.option(spec, "cycle")],
            encoding["x"]["column"],
        )

    def candidates(self, profile) -> list:
        found = []
        for column in profile.columns:
            temporal = column.temporal
            if column.role != "temporal" or temporal is None or temporal.kind == "year":
                continue
            days = span_days(temporal)
            if days is None:
                continue
            for cycle, least, unit, unit_days in SUGGEST_SPANS:
                if days < least or (cycle == "hour" and temporal.kind == "iso_date"):
                    continue
                score = SCORE - null_penalty(column.null_rate, 0.4)
                found.append(
                    Candidate(
                        spec=self.spec(
                            {"x": {"column": column.name}, "y": {"aggregate": "count"}},
                            {"cycle": cycle},
                        ),
                        score=round(score, 4),
                        reason="Rows for each {}, across {} of {}".format(
                            CYCLE_NAMES[cycle],
                            plural(max(1, round(days / unit_days)), unit),
                            column.name,
                        ),
                        signals={
                            "span_days": round(days, 1),
                            "cycle": cycle,
                            "kind": temporal.kind,
                        },
                    )
                )
                break
        # The best first, ties by column position (sorted() is stable)
        found = sorted(found, key=lambda candidate: -candidate.score)
        return found[:MAX_CANDIDATES]
