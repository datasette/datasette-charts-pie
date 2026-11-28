import datetime
import json
import sqlite3
import urllib.parse

import pytest
import pytest_asyncio
from datasette.app import Datasette

# 400 plants: four fuels in uneven numbers, each with its own capacity
FUELS = [("Solar", 160, 1.0), ("Hydro", 120, 5.0), ("Wind", 80, 2.0), ("Gas", 40, 10.0)]
COUNTRIES = [(1, "France"), (2, "Spain"), (3, "Peru")]
# Countries and cities, for sunbursts: France's cities rank the other way
# round from the order they are listed in
PLACES = [
    ("UK", "London", 6), ("UK", "Leeds", 3), ("UK", "York", 1),
    ("US", "Austin", 5), ("US", "Boston", 2),
    ("France", "Paris", 1), ("France", "Lyon", 4),
    ("Peru", "Lima", 2),
    (None, "Nowhere", 1),
]  # fmt: skip
# 300 events, 29 hours and 17 minutes apart from the start of 2024, so they
# land on every month, weekday and hour
EVENTS_START = datetime.datetime(2024, 1, 1, 0, 30)
EVENTS_STEP = datetime.timedelta(hours=29, minutes=17)
EVENTS = 300
# Tables of times over a span of days, some of them dates with no time
SPANS = {
    "span_3_years": (3 * 365, False),
    "span_3_months": (91, True),
    "span_10_days": (10, False),
    "span_10_dates": (10, True),
    "span_6_days": (6, False),
}


def event_times():
    return [EVENTS_START + i * EVENTS_STEP for i in range(EVENTS)]


def unix(moment):
    return int(moment.replace(tzinfo=datetime.timezone.utc).timestamp())


def build_database(path):
    """
    Small tables, each built for a few of the tests. Everything is worked out
    from the row number, so the counts in the tests are exact.
    """
    conn = sqlite3.connect(path)
    conn.executescript("""
        create table countries (id integer primary key, name text);
        create table plants (
            id integer primary key, fuel text, capacity real,
            country_id integer references countries(id), region text
        );
        create table many (id integer primary key, letter text);
        create table ledger (id integer primary key, account text, amount real);
        create table losses (id integer primary key, account text, amount real);
        create table cats (
            id integer primary key, status text, seven text, dominant text,
            uniform text
        );
        create table places (id integer primary key, country text, city text);
        create table events (
            id integer primary key, at_text text, on_date text, seen_at integer,
            ms_time integer, year integer, temp real, note text
        );
        """)
    conn.executemany("insert into countries values (?, ?)", COUNTRIES)
    plants = []
    for fuel, n, capacity in FUELS:
        for _ in range(n):
            i = len(plants)
            country = 1 if i % 10 < 5 else 2 if i % 10 < 8 else 3
            region = None if i % 10 == 9 else ["North", "South", "East"][i % 7 % 3]
            plants.append((i + 1, fuel, capacity, country, region))
    conn.executemany("insert into plants values (?, ?, ?, ?, ?)", plants)
    # A to L: A has 12 rows, B 11, and so on down to L with 1, plus 7 nulls
    many = []
    for k, letter in enumerate("ABCDEFGHIJKL"):
        many.extend([letter] * (12 - k))
    many.extend([None] * 7)
    conn.executemany(
        "insert into many (letter) values (?)", [(letter,) for letter in many]
    )
    # Two accounts above zero and two below
    conn.executemany(
        "insert into ledger (account, amount) values (?, ?)",
        [("a", 60), ("a", 40), ("b", 50), ("c", -30), ("d", 5), ("d", -15), ("e", 0)],
    )
    conn.executemany(
        "insert into losses (account, amount) values (?, ?)",
        [("x", -5), ("y", -3)],
    )
    cats = []
    for i in range(300):
        status = (
            "Open" if i % 20 < 10 else "Closed" if i % 20 < 16 else
            "Pending" if i % 20 < 19 else "Draft"
        )  # fmt: skip
        seven = f"s{min(i % 10, 6)}"
        dominant = "a" if i % 100 < 93 else "b" if i % 100 < 97 else "c"
        uniform = "uvwx"[i % 4]
        cats.append((i + 1, status, seven, dominant, uniform))
    conn.executemany("insert into cats values (?, ?, ?, ?, ?)", cats)
    conn.executemany(
        "insert into places (country, city) values (?, ?)",
        [(country, city) for country, city, n in PLACES for _ in range(n)],
    )
    events = []
    for i, moment in enumerate(event_times()):
        events.append(
            (
                moment.isoformat(sep=" "),
                moment.date().isoformat(),
                unix(moment),
                unix(moment) * 1000,
                2000 + i % 20,
                # Colder in winter: below zero in January and February
                -5.0 if moment.month <= 2 else float(moment.month),
                f"note {i % 30}",
            )
        )
    conn.executemany(
        "insert into events (at_text, on_date, seen_at, ms_time, year, temp, note)"
        " values (?, ?, ?, ?, ?, ?, ?)",
        events,
    )
    # A value SQLite cannot read as a time
    conn.execute("insert into events (at_text, temp) values ('soon', 1.0)")
    # A table for each span of time, of 100 values from the first to the last
    start = datetime.datetime(2023, 1, 1, 9, 0)
    for table, (days, dates_only) in SPANS.items():
        conn.execute(f"create table {table} (id integer primary key, at text)")
        moments = [start + datetime.timedelta(days=days * i / 99) for i in range(100)]
        conn.executemany(
            f"insert into {table} (at) values (?)",
            [
                (m.date().isoformat() if dates_only else m.isoformat(sep=" "),)
                for m in moments
            ],
        )
    conn.commit()
    conn.close()


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("dbs") / "pie.db"
    build_database(path)
    return str(path)


@pytest_asyncio.fixture
async def ds(db_path):
    datasette = Datasette(
        [db_path],
        # Every suggestion, so that rankings can be compared
        config={"plugins": {"datasette-charts": {"max_suggestions": 50}}},
    )
    await datasette.invoke_startup()
    return datasette


def spec(type_, options=None, annotations=None, **encoding):
    "A spec, counting rows unless it says otherwise"
    encoding.setdefault("y", {"aggregate": "count"})
    chart = {"v": 1, "type": type_, "encoding": encoding, "options": options or {}}
    if annotations is not None:
        chart["annotations"] = annotations
    return chart


async def chart_data(ds, table, chart):
    "What the chart panel gets from data.json for a chart of a table"
    query = urllib.parse.urlencode(
        {
            "source": json.dumps({"kind": "table", "table": table}),
            "spec": json.dumps(chart),
        }
    )
    response = await ds.client.get(f"/pie/-/charts/data.json?{query}")
    return response.status_code, response.json()


async def suggestions(ds, table, debug=False):
    response = await ds.client.get(
        f"/pie/{table}/-/charts/suggest.json" + ("?_debug=1" if debug else "")
    )
    assert response.status_code == 200, response.text
    return response.json()["suggestions"]
