import pytest
from conftest import chart_data, spec, suggestions

COUNT = {"aggregate": "count"}


def sunburst(x_limit=None, series_limit=None, x="country", series="city", **kwargs):
    x = {"column": x}
    series = {"column": series}
    if x_limit:
        x["limit"] = x_limit
    if series_limit:
        series["limit"] = series_limit
    return spec("sunburst", x=x, series=series, **kwargs)


@pytest.mark.asyncio
async def test_sunburst_listed(ds):
    response = await ds.client.get("/-/charts/types.json")
    types = {t["name"]: t for t in response.json()["types"]}
    sunburst_type = types["sunburst"]
    assert sunburst_type["label"] == "Sunburst chart"
    assert sunburst_type["js_url"] == "/-/static-plugins/datasette-charts-pie/sunburst.js"
    assert sunburst_type["icon"].startswith("<svg")
    assert sunburst_type["max_rows"] == 73
    assert sunburst_type["options"] == {}
    assert sunburst_type["annotations"]["types"] == ["text"]
    x, series, y = sunburst_type["channels"]
    assert (x["name"], x["label"], x["allows_limit"], x["allows_sort"]) == (
        "x",
        "Inner ring",
        True,
        False,
    )
    assert (series["name"], series["label"], series["allows_limit"]) == (
        "series",
        "Outer ring",
        True,
    )
    assert x["roles"] == series["roles"] == ["category", "boolean", "foreign_key"]
    assert y["aggregates"] == ["count", "sum"]
    response = await ds.client.get("/-/static-plugins/datasette-charts-pie/sunburst.js")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_children_ranked_within_each_parent(ds):
    status, data = await chart_data(ds, "places", sunburst(x_limit=3, series_limit=2))
    assert status == 200, data
    assert data["title"] == "Rows by country, then city"
    assert data["columns"] == ["parent", "parent_is_other", "child", "child_is_other", "value"]
    assert data["rows"] == [
        ["UK", 0, "London", 0, 6],
        ["UK", 0, "Leeds", 0, 3],
        ["UK", 0, None, 1, 1],
        ["US", 0, "Austin", 0, 5],
        ["US", 0, "Boston", 0, 2],
        # Lyon is France's largest city, though Paris would rank higher
        # across the whole table
        ["France", 0, "Lyon", 0, 4],
        ["France", 0, "Paris", 0, 1],
        # The inner "Other" is one row: Peru and the null country
        [None, 1, None, 1, 3],
    ]
    assert data["meta"] == {
        "x": "country",
        "series": "city",
        "y": "Rows",
        "title": "Rows by country, then city",
        "limit": 3,
        "series_limit": 2,
    }


@pytest.mark.asyncio
async def test_default_limits_and_null_parent(ds):
    status, data = await chart_data(ds, "places", sunburst())
    assert status == 200, data
    assert data["meta"]["limit"] == 6
    assert data["meta"]["series_limit"] == 5
    # Every country fits, so there is no "Other"; null is a real slice
    assert [row[:2] for row in data["rows"]][-2:] == [["Peru", 0], [None, 0]]
    assert data["rows"][-1] == [None, 0, "Nowhere", 0, 1]


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [9, 50])
async def test_limits_clamped_to_8(ds, limit):
    status, data = await chart_data(
        ds, "many", sunburst(x="letter", series="id", x_limit=limit, series_limit=limit)
    )
    assert status == 200, data
    assert (data["meta"]["limit"], data["meta"]["series_limit"]) == (8, 8)
    parents = {(row[0], row[1]) for row in data["rows"]}
    assert len(parents) == 9


@pytest.mark.asyncio
async def test_sum_and_foreign_key_labels(ds):
    chart = sunburst(
        x="country_id",
        series="fuel",
        series_limit=2,
        y={"column": "capacity", "aggregate": "sum"},
    )
    status, data = await chart_data(ds, "plants", chart)
    assert status == 200, data
    assert data["title"] == "Total capacity by country_id, then fuel"
    assert data["columns"][-1] == "parent_label"
    assert data["rows"][:3] == [
        [1, 0, "Hydro", 0, 300.0, "France"],
        [1, 0, "Gas", 0, 200.0, "France"],
        [1, 0, None, 1, 160.0, "France"],
    ]
    assert [row[-1] for row in data["rows"]][::3] == ["France", "Spain", "Peru"]


@pytest.mark.asyncio
async def test_child_foreign_key_label(ds):
    status, data = await chart_data(ds, "plants", sunburst(x="fuel", series="country_id"))
    assert status == 200, data
    assert data["columns"][-1] == "child_label"
    assert data["rows"][0] == ["Solar", 0, 1, 0, 80, "France"]


@pytest.mark.asyncio
async def test_negative_cells_left_out(ds):
    chart = sunburst(x="account", series="id", y={"column": "amount", "aggregate": "sum"})
    status, data = await chart_data(ds, "ledger", chart)
    assert status == 200, data
    assert all(row[4] > 0 for row in data["rows"])
    assert {row[0] for row in data["rows"]} == {"a", "b", "d"}


@pytest.mark.asyncio
async def test_same_column_twice_is_an_error(ds):
    status, data = await chart_data(ds, "places", sunburst(series="country"))
    assert status == 400
    assert data["errors"] == ["series must be a different column from x"]


@pytest.mark.asyncio
async def test_avg_is_rejected(ds):
    chart = sunburst(y={"column": "id", "aggregate": "avg"})
    status, data = await chart_data(ds, "places", chart)
    assert status == 400


@pytest.mark.asyncio
async def test_annotations(ds):
    note = {"type": "text", "left": 0.02, "top": 0.95, "text": "Source: a survey"}
    status, data = await chart_data(ds, "places", sunburst(annotations=[note]))
    assert status == 200, data
    line = {"type": "line", "y": 3, "text": "Target"}
    status, data = await chart_data(ds, "places", sunburst(annotations=[line]))
    assert status == 400


@pytest.mark.asyncio
async def test_never_suggested(ds):
    for table in ("places", "plants", "cats"):
        assert [s for s in await suggestions(ds, table) if s["spec"]["type"] == "sunburst"] == []
