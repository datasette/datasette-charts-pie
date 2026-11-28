"""
Helpers shared by this plugin's chart types.

datasette-charts has helpers like these, but they are not part of its public
interface (spec decision P11), so the few that are needed are written here.
"""

from __future__ import annotations

from datasette_charts import ChartType

try:
    # Not exported from datasette_charts: the one private import (spec 12.1)
    from datasette_charts.sqlgen import SpecError
except ImportError:  # pragma: no cover

    class SpecError(ValueError):
        "A spec that passed validation but cannot be compiled"


PLUGIN_NAME = "datasette-charts-pie"
STATIC = f"/-/static-plugins/{PLUGIN_NAME}/"

# How each aggregate is written in titles: "Total capacity_mw"
AGGREGATE_TITLES = {
    "count": "Count of",
    "sum": "Total",
    "avg": "Average",
    "min": "Minimum",
    "max": "Maximum",
    "count_distinct": "Distinct",
}


def quote(name) -> str:
    "A column or table name, quoted for SQLite"
    return '"' + str(name).replace('"', '""') + '"'


def table_ref(table: str) -> str:
    "Another table in the database, which a CTE of the same name cannot hide"
    return "main." + quote(table)


def measure_sql(y: dict | None) -> str:
    "The column a value channel aggregates, or null for a count of rows"
    column = (y or {}).get("column")
    return quote(column) if column is not None else "null"


def aggregate_sql(y: dict | None, value: str = "v") -> str:
    """
    A value channel's aggregate, applied to ``value``, the alias that
    measure_sql() was given. Only numbers are added up: text in a mostly
    numeric column is ignored, not turned into zero.
    """
    y = y or {}
    aggregate = y.get("aggregate") or "count"
    if aggregate not in AGGREGATE_TITLES:
        raise SpecError(f"Unknown aggregate: {aggregate}")
    if y.get("column") is None:
        if aggregate != "count":
            raise SpecError(f"{aggregate} needs a column")
        return "count(*)"
    if aggregate == "count":
        return f"count({value})"
    if aggregate == "count_distinct":
        return f"count(distinct {value})"
    return (
        f"{aggregate}(case when typeof({value}) in ('integer', 'real')"
        f" then {value} end)"
    )


def value_title(y: dict | None) -> str:
    "Rows, Total capacity_mw, Average temp_c, ..."
    y = y or {}
    column = y.get("column")
    if column is None:
        return "Rows"
    return "{} {}".format(AGGREGATE_TITLES[y.get("aggregate") or "count"], column)


def lower_first(text: str) -> str:
    "Total capacity_mw -> total capacity_mw, for the middle of a sentence"
    return text[:1].lower() + text[1:]


def label_sql(profile, column: str, key_sql: str) -> str | None:
    "A subquery for a foreign key value's label, or None if it has none"
    column_profile = profile.column(column) if profile else None
    fk = column_profile.foreign_key if column_profile else None
    if not fk or not fk.get("label_column"):
        return None
    return "(select {} from {} where {} = {})".format(
        quote(fk["label_column"]), table_ref(fk["table"]), quote(fk["column"]), key_sql
    )


def null_penalty(null_rate: float, weight: float) -> float:
    "Nothing off up to 20% null, then up to ``weight`` for a column of nulls"
    return weight * max(0.0, (null_rate or 0) - 0.2) / 0.8


def category_columns(profile) -> list:
    """
    Columns that core's bar chart proposes a chart of row counts for. A
    chart from this plugin is only proposed for these, so that the bar chart
    of the same column is always there, and ranked above it.
    """
    return [
        column
        for column in profile.columns
        if column.role in ("category", "boolean")
        or (column.role == "foreign_key" and "category" in column.secondary_roles)
    ]


def value_name(value) -> str:
    "A category value as people read it, as categoryName() writes it"
    if value is None:
        return "(null)"
    if value == "":
        return "(empty)"
    return str(value)


def plural(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


class PieChartType(ChartType):
    """
    A chart type from this plugin. ``suggest`` is set by the hook from the
    plugin's configuration: when it is false, propose() returns nothing.
    """

    suggest: bool = True
    # The renderer's file in static/
    js_file: str = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.js_file and "js_url" not in cls.__dict__:
            cls.js_url = STATIC + cls.js_file

    def option(self, spec: dict, name: str):
        "An option's value, or its default"
        value = (spec.get("options") or {}).get(name)
        if value not in self.options[name]["values"]:
            return self.options[name]["default"]
        return value

    def all_options(self, spec: dict) -> dict:
        "Every option, with defaults applied, for the renderer's meta"
        return {name: self.option(spec, name) for name in self.options}

    def spec(self, encoding: dict, options: dict | None = None) -> dict:
        return {"v": 1, "type": self.name, "encoding": encoding, "options": options or {}}

    def propose(self, profile) -> list:
        if not self.suggest:
            return []
        return self.candidates(profile)

    def candidates(self, profile) -> list:
        "What propose() returns when suggestions are on"
        return []


def configured(cls, suggest: bool):
    "A subclass of a chart type with suggestions turned on or off"
    return type(cls.__name__, (cls,), {"suggest": suggest, "__module__": cls.__module__})
