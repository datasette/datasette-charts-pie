import collections

import pytest
from conftest import chart_data, event_times, spec, suggestions
from datasette.app import Datasette

# One column for each temporal kind, all holding the same times
KINDS = {
    "at_text": "iso_datetime",
    "on_date": "iso_date",
    "seen_at": "unix_seconds",
    "ms_time": "unix_ms",
}
STEP = {
    "month": lambda moment: moment.month,
    # Monday is 0
    "weekday": lambda moment: moment.weekday(),
    "hour": lambda moment: moment.hour,
}


def rose(column, cycle=None, y=None, **kwargs):
    return spec(
        "rose",
        x={"column": column},
        y=y or {"aggregate": "count"},
        options={"cycle": cycle} if cycle else None,
        **kwargs,
    )


def expected_counts(cycle):
    counts = collections.Counter(STEP[cycle](moment) for moment in event_times())
    return [[key, counts[key]] for key in sorted(counts)]


@pytest.mark.asyncio
async def test_rose_listed(ds):
    response = await ds.client.get("/-/charts/types.json")
    types = {t["name"]: t for t in response.json()["types"]}
    rose_type = types["rose"]
    assert rose_type["label"] == "Rose chart"
    assert rose_type["js_url"] == "/-/static-plugins/datasette-charts-pie/rose.js"
    assert rose_type["icon"].startswith("<svg")
    assert rose_type["max_rows"] == 24
    assert rose_type["options"] == {
        "cycle": {"label": "Around", "values": ["month", "weekday", "hour"], "default": "month"}
    }
    x, y = rose_type["channels"]
    assert (x["name"], x["label"], x["roles"], x["allows_time_unit"]) == (
        "x",
        "Date or time",
        ["temporal"],
        False,
    )
    assert y["aggregates"] == ["count", "sum", "avg", "min", "max", "count_distinct"]
    assert set(types) >= {"pie", "donut", "sunburst", "rose"}
    response = await ds.client.get("/-/static-plugins/datasette-charts-pie/rose.js")
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("column", list(KINDS))
@pytest.mark.parametrize("cycle", ["month", "weekday", "hour"])
async def test_each_cycle_and_kind(ds, column, cycle):
    if KINDS[column] == "iso_date" and cycle == "hour":
        return  # an error: see test_compile_errors
    status, data = await chart_data(ds, "events", rose(column, cycle))
    assert status == 200, data
    assert data["columns"] == ["key", "value"]
    # The row SQLite cannot read as a time is left out
    assert data["rows"] == expected_counts(cycle)


@pytest.mark.asyncio
async def test_monday_is_zero(ds):
    mondays = sum(1 for moment in event_times() if moment.strftime("%A") == "Monday")
    sundays = sum(1 for moment in event_times() if moment.strftime("%A") == "Sunday")
    status, data = await chart_data(ds, "events", rose("at_text", "weekday"))
    assert status == 200, data
    assert data["rows"][0] == [0, mondays]
    assert data["rows"][6] == [6, sundays]


@pytest.mark.asyncio
async def test_default_cycle_title_and_meta(ds):
    status, data = await chart_data(ds, "events", rose("at_text"))
    assert status == 200, data
    assert data["title"] == "Rows by month of the year (at_text)"
    assert data["meta"] == {
        "x": "at_text",
        "y": "Rows",
        "title": "Rows by month of the year (at_text)",
        "cycle": "month",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "aggregate,title",
    [
        ("sum", "Total temp by hour of the day (seen_at)"),
        ("avg", "Average temp by hour of the day (seen_at)"),
        ("min", "Minimum temp by hour of the day (seen_at)"),
        ("max", "Maximum temp by hour of the day (seen_at)"),
        ("count_distinct", "Distinct temp by hour of the day (seen_at)"),
        ("count", "Count of temp by hour of the day (seen_at)"),
    ],
)
async def test_aggregates(ds, aggregate, title):
    y = {"column": "temp", "aggregate": aggregate}
    status, data = await chart_data(ds, "events", rose("seen_at", "hour", y=y))
    assert status == 200, data
    assert data["title"] == title
    assert len(data["rows"]) == 24


@pytest.mark.asyncio
async def test_negative_values_come_back(ds):
    # Below zero in January and February: the renderer shows a message
    y = {"column": "temp", "aggregate": "avg"}
    status, data = await chart_data(ds, "events", rose("at_text", "month", y=y))
    assert status == 200, data
    assert data["rows"][:3] == [[1, -5.0], [2, -5.0], [3, 3.0]]


@pytest.mark.asyncio
async def test_missing_steps_are_not_rows(ds):
    status, data = await chart_data(ds, "span_10_days", rose("at", "month"))
    assert status == 200, data
    assert data["rows"] == [[1, 100]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "column,cycle,message",
    [
        ("note", "month", "note is not a date or time column"),
        ("year", "month", "A column of years has no months, weekdays or hours"),
        ("year", "hour", "A column of years has no months, weekdays or hours"),
        ("on_date", "hour", "on_date holds dates with no time of day"),
    ],
)
async def test_compile_errors(ds, column, cycle, message):
    status, data = await chart_data(ds, "events", rose(column, cycle))
    assert status == 400
    assert data["error"] == message


@pytest.mark.asyncio
async def test_unknown_cycle_is_rejected(ds):
    status, data = await chart_data(ds, "events", rose("at_text", "week"))
    assert status == 400


@pytest.mark.asyncio
async def test_annotations(ds):
    note = {"type": "text", "left": 0.02, "top": 0.95, "text": "Source: a survey"}
    status, data = await chart_data(ds, "events", rose("at_text", annotations=[note]))
    assert status == 200, data
    line = {"type": "line", "y": 3, "text": "Target"}
    status, data = await chart_data(ds, "events", rose("at_text", annotations=[line]))
    assert status == 400


# --- Suggestions ----------------------------------------------------------------


def roses(items):
    return [s for s in items if s["spec"]["type"] == "rose"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "table,cycle,reason",
    [
        ("span_3_years", "month", "Rows for each month of the year, across 3 years of at"),
        ("span_3_months", "weekday", "Rows for each day of the week, across 13 weeks of at"),
        ("span_10_days", "hour", "Rows for each hour of the day, across 10 days of at"),
    ],
)
async def test_rose_suggested_for_span(ds, table, cycle, reason):
    found = roses(await suggestions(ds, table, debug=True))
    assert len(found) == 1
    rose_suggestion = found[0]
    assert rose_suggestion["spec"] == {
        "v": 1,
        "type": "rose",
        "encoding": {"x": {"column": "at"}, "y": {"aggregate": "count"}},
        "options": {"cycle": cycle},
    }
    assert rose_suggestion["reason"] == reason
    assert rose_suggestion["signals"]["raw_score"] == 0.46
    assert rose_suggestion["signals"]["cycle"] == cycle
    assert rose_suggestion["signals"]["kind"] in ("iso_date", "iso_datetime")


@pytest.mark.asyncio
@pytest.mark.parametrize("table", ["span_10_dates", "span_6_days"])
async def test_no_rose_for_short_spans(ds, table):
    # Ten days of dates have no hours; six days are too few for a cycle
    assert roses(await suggestions(ds, table)) == []


@pytest.mark.asyncio
async def test_at_most_two_roses_and_none_for_years(ds):
    found = roses(await suggestions(ds, "events", debug=True))
    assert [s["spec"]["encoding"]["x"]["column"] for s in found] == ["at_text", "on_date"]
    assert found[0]["title"] == "Rows by day of the week (at_text)"


@pytest.mark.asyncio
async def test_suggest_false(db_path):
    datasette = Datasette(
        [db_path],
        config={
            "plugins": {
                "datasette-charts": {"max_suggestions": 50},
                "datasette-charts-pie": {"suggest": False},
            }
        },
    )
    await datasette.invoke_startup()
    for table in ("span_3_years", "events"):
        assert roses(await suggestions(datasette, table)) == []
