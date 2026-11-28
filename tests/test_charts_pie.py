import json
import urllib.parse

import pytest
from conftest import chart_data, spec, suggestions
from datasette.app import Datasette

COUNT = {"aggregate": "count"}
CAPACITY = {"column": "capacity", "aggregate": "sum"}
AMOUNT = {"column": "amount", "aggregate": "sum"}


@pytest.mark.asyncio
async def test_plugin_is_installed():
    datasette = Datasette(memory=True)
    response = await datasette.client.get("/-/plugins.json")
    assert response.status_code == 200
    installed_plugins = {p["name"] for p in response.json()}
    assert "datasette-charts-pie" in installed_plugins


# --- types.json -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_types_listed(ds):
    response = await ds.client.get("/-/charts/types.json")
    types = {t["name"]: t for t in response.json()["types"]}
    pie, donut = types["pie"], types["donut"]
    assert pie["label"] == "Pie chart"
    assert donut["label"] == "Donut chart"
    assert pie["js_url"] == "/-/static-plugins/datasette-charts-pie/pie.js"
    assert donut["js_url"] == pie["js_url"]
    for chart_type in (pie, donut):
        assert chart_type["icon"].startswith("<svg")
        assert 'fill="currentColor"' in chart_type["icon"]
        assert chart_type["max_rows"] == 9
        assert chart_type["annotations"]["types"] == ["text"]
        assert chart_type["annotations"]["axes"] == {}
        x, y = chart_type["channels"]
        assert (x["name"], x["label"], x["allows_limit"], x["allows_sort"]) == (
            "x",
            "Slices",
            True,
            True,
        )
        assert x["roles"] == ["category", "boolean", "foreign_key"]
        assert (y["name"], y["label"], y["aggregates"], y["column_required"]) == (
            "y",
            "Value",
            ["count", "sum"],
            False,
        )
    assert list(pie["options"]) == ["labels", "sweep"]
    assert pie["options"]["labels"]["values"] == ["percent", "value", "none"]
    assert pie["options"]["sweep"] == {
        "label": "Shape",
        "values": ["full", "half"],
        "default": "full",
    }
    assert list(donut["options"]) == ["labels", "sweep", "center"]
    assert donut["options"]["center"]["default"] == "total"


@pytest.mark.asyncio
async def test_renderer_is_served(ds):
    for name in ("pie.js", "arcs.js", "draw.js"):
        response = await ds.client.get(f"/-/static-plugins/datasette-charts-pie/{name}")
        assert response.status_code == 200, name


# --- data.json ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_count_rows(ds):
    chart = spec("pie", x={"column": "fuel"}, y=COUNT)
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["title"] == "Share of rows by fuel"
    assert data["columns"] == ["key", "is_other", "value", "negative"]
    assert data["rows"] == [
        ["Solar", 0, 160, 0],
        ["Hydro", 0, 120, 0],
        ["Wind", 0, 80, 0],
        ["Gas", 0, 40, 0],
    ]
    assert data["meta"] == {
        "x": "fuel",
        "y": "Rows",
        "title": "Share of rows by fuel",
        "limit": 6,
        "hole": False,
        "labels": "percent",
        "sweep": "full",
    }


@pytest.mark.asyncio
async def test_sum_ties_broken_by_key(ds):
    chart = spec(
        "donut", x={"column": "fuel"}, y=CAPACITY, options={"labels": "value"}
    )
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["title"] == "Share of total capacity by fuel"
    assert [row[:3] for row in data["rows"]] == [
        ["Hydro", 0, 600.0],
        ["Gas", 0, 400.0],
        ["Solar", 0, 160.0],
        ["Wind", 0, 160.0],
    ]
    assert data["meta"] == {
        "x": "fuel",
        "y": "Total capacity",
        "title": "Share of total capacity by fuel",
        "limit": 6,
        "hole": True,
        "labels": "value",
        "sweep": "full",
        "center": "total",
    }


@pytest.mark.asyncio
async def test_count_of_a_column_title(ds):
    y = {"column": "region", "aggregate": "count"}
    chart = spec("pie", x={"column": "fuel"}, y=y)
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["title"] == "Share of count of region by fuel"
    assert data["meta"]["y"] == "Count of region"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sort,expected",
    [
        ("key", ["Gas", "Hydro", "Solar", "Wind"]),
        ("-key", ["Wind", "Solar", "Hydro", "Gas"]),
        ("-value", ["Solar", "Hydro", "Wind", "Gas"]),
        # Smallest first is treated as largest first
        ("value", ["Solar", "Hydro", "Wind", "Gas"]),
    ],
)
async def test_sort(ds, sort, expected):
    chart = spec("pie", x={"column": "fuel", "sort": sort}, y=COUNT)
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert [row[0] for row in data["rows"]] == expected


@pytest.mark.asyncio
async def test_other_and_null_category(ds):
    # A 12 ... L 1, and 7 nulls, which rank after E (8) and before F (7)
    status, data = await chart_data(ds, "many", spec("pie", x={"column": "letter"}))
    assert status == 200, data
    assert data["rows"] == [
        ["A", 0, 12, 0],
        ["B", 0, 11, 0],
        ["C", 0, 10, 0],
        ["D", 0, 9, 0],
        ["E", 0, 8, 0],
        [None, 0, 7, 0],
        [None, 1, 7 + 6 + 5 + 4 + 3 + 2 + 1, 0],
    ]


@pytest.mark.asyncio
async def test_other_false_is_ignored(ds):
    chart = spec("pie", x={"column": "letter", "limit": 3, "other": False})
    status, data = await chart_data(ds, "many", chart)
    assert status == 200, data
    assert data["rows"] == [
        ["A", 0, 12, 0],
        ["B", 0, 11, 0],
        ["C", 0, 10, 0],
        [None, 1, 52, 0],
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [9, 10, 100])
async def test_limit_clamped_to_8(ds, limit):
    chart = spec("pie", x={"column": "letter", "limit": limit, "other": True})
    status, data = await chart_data(ds, "many", chart)
    assert status == 200, data
    assert data["meta"]["limit"] == 8
    assert len(data["rows"]) == 9
    assert [row[0] for row in data["rows"][:8]] == [
        "A",
        "B",
        "C",
        "D",
        "E",
        None,
        "F",
        "G",
    ]
    assert data["rows"][8] == [None, 1, 5 + 4 + 3 + 2 + 1, 0]


@pytest.mark.asyncio
async def test_other_largest_still_last(ds):
    chart = spec("pie", x={"column": "letter", "limit": 1})
    status, data = await chart_data(ds, "many", chart)
    assert status == 200, data
    assert data["rows"] == [["A", 0, 12, 0], [None, 1, 73, 0]]


@pytest.mark.asyncio
async def test_foreign_key_label(ds):
    chart = spec("pie", x={"column": "country_id"})
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["columns"] == ["key", "is_other", "value", "negative", "label"]
    assert data["rows"] == [
        [1, 0, 200, 0, "France"],
        [2, 0, 120, 0, "Spain"],
        [3, 0, 80, 0, "Peru"],
    ]


@pytest.mark.asyncio
async def test_negative_count(ds):
    # a 100, b 50, c -30, d -10, e 0: zero is left out, two are below zero
    chart = spec("pie", x={"column": "account"}, y=AMOUNT)
    status, data = await chart_data(ds, "ledger", chart)
    assert status == 200, data
    assert data["rows"] == [["a", 0, 100.0, 2], ["b", 0, 50.0, 2]]


@pytest.mark.asyncio
async def test_all_negative_still_reports_count(ds):
    chart = spec("pie", x={"column": "account"}, y=AMOUNT)
    status, data = await chart_data(ds, "losses", chart)
    assert status == 200, data
    assert data["rows"] == [[None, None, None, 2]]


@pytest.mark.asyncio
async def test_no_rows(ds):
    chart = spec("pie", x={"column": "account"}, y=AMOUNT)
    query = urllib.parse.urlencode(
        {
            "source": json.dumps(
                {"kind": "query", "sql": "select * from ledger where amount > 1000"}
            ),
            "spec": json.dumps(chart),
        }
    )
    response = await ds.client.get(f"/pie/-/charts/data.json?{query}")
    data = response.json()
    assert data["ok"], data
    assert data["rows"] == []


@pytest.mark.asyncio
async def test_avg_is_rejected(ds):
    y = {"column": "capacity", "aggregate": "avg"}
    status, data = await chart_data(ds, "plants", spec("pie", x={"column": "fuel"}, y=y))
    assert status == 400
    assert not data["ok"]


@pytest.mark.asyncio
async def test_donut_option_on_a_pie_is_rejected(ds):
    chart = spec("pie", x={"column": "fuel"}, options={"center": "total"})
    status, data = await chart_data(ds, "plants", chart)
    assert status == 400


# --- Annotations ----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("type_", ["pie", "donut"])
async def test_text_annotation_is_valid(ds, type_):
    note = {"type": "text", "left": 0.02, "top": 0.95, "text": "Source: a survey"}
    chart = spec(type_, x={"column": "fuel"}, annotations=[note])
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["ok"]


@pytest.mark.asyncio
@pytest.mark.parametrize("type_", ["pie", "donut"])
async def test_line_annotation_is_rejected(ds, type_):
    line = {"type": "line", "y": 100, "text": "Target"}
    chart = spec(type_, x={"column": "fuel"}, annotations=[line])
    status, data = await chart_data(ds, "plants", chart)
    assert status == 400
    assert not data["ok"]


# --- Suggestions ----------------------------------------------------------------


def of_type(items, type_):
    return [s for s in items if s["spec"]["type"] == type_]


@pytest.mark.asyncio
async def test_pie_suggested_for_four_values(ds):
    pies = of_type(await suggestions(ds, "cats", debug=True), "pie")
    # seven has 7 values, dominant is 93% one value, uniform has even counts
    assert len(pies) == 1
    pie = pies[0]
    assert pie["spec"] == {
        "v": 1,
        "type": "pie",
        "encoding": {
            "x": {"column": "status", "limit": 6, "other": True},
            "y": {"aggregate": "count"},
        },
        "options": {},
    }
    assert pie["title"] == "Share of rows by status"
    assert pie["reason"] == "status has 4 values; Open makes up 50% of rows"
    assert pie["signals"]["raw_score"] == 0.54
    assert pie["signals"]["distinct"] == 4
    assert pie["signals"]["top_share"] == 0.5
    assert pie["signals"]["min_share"] == 0.05


@pytest.mark.asyncio
async def test_pie_ranks_below_bar_of_same_column(ds):
    items = await suggestions(ds, "cats", debug=True)
    bars = [
        s
        for s in of_type(items, "bar")
        if s["spec"]["encoding"]["x"]["column"] == "status"
        and s["spec"]["encoding"]["y"] == {"aggregate": "count"}
    ]
    pie = of_type(items, "pie")[0]
    assert bars[0]["score"] > pie["score"]
    assert bars[0]["signals"]["raw_score"] > pie["signals"]["raw_score"]
    assert items.index(bars[0]) < items.index(pie)


@pytest.mark.asyncio
async def test_at_most_two_pies_best_first(ds):
    pies = of_type(await suggestions(ds, "plants", debug=True), "pie")
    assert [p["spec"]["encoding"]["x"]["column"] for p in pies] == [
        "fuel",
        "country_id",
    ]
    assert pies[0]["reason"] == "fuel has 4 values; Solar makes up 40% of rows"
    assert pies[1]["reason"] == "country_id has 3 values; 1 makes up 50% of rows"


@pytest.mark.asyncio
async def test_no_pie_for_too_many_values(ds):
    assert of_type(await suggestions(ds, "many"), "pie") == []


@pytest.mark.asyncio
async def test_donut_never_suggested(ds):
    for table in ("cats", "plants", "many"):
        assert of_type(await suggestions(ds, table), "donut") == []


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
    for table in ("cats", "plants"):
        items = await suggestions(datasette, table)
        assert items
        assert of_type(items, "pie") == []
    # Still there to build by hand
    chart = spec("pie", x={"column": "fuel"})
    status, data = await chart_data(datasette, "plants", chart)
    assert status == 200 and data["ok"]
