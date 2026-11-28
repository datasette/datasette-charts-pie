"""
Builds demo/demo.db: small, made-up tables for trying out every chart type
in datasette-charts-pie. Deterministic: the same file every time.

    uv run python demo/build_demo.py
    uv run datasette demo/demo.db

Tables:

- orders: 3,000 orders over three years, with a status (four values in
  uneven numbers), a sales channel (a foreign key to channels), a product
  (18 values, for "Other"), a payment method (with nulls), an amount and a
  placed_at time with a seasonal, weekday and hour of day pattern
- channels: the label table for orders.channel_id
- customers: 2,000 customers, with a country and a city in it (a
  hierarchy, for sunburst charts), a segment, and a signup_date (dates
  with no time of day)
- ledger: 1,200 entries whose amounts total below zero for some kinds
- readings: hourly temperatures over 10 days, some below zero, with
  read_at as Unix seconds
- sessions: 2,500 app sessions over three months, started_time in Unix
  milliseconds
"""

import datetime
import math
import pathlib
import random
import sqlite3

HERE = pathlib.Path(__file__).parent
PATH = HERE / "demo.db"

STATUSES = [("Delivered", 70), ("Shipped", 16), ("Cancelled", 9), ("Returned", 5)]
CHANNELS = [(1, "Website", 46), (2, "Mobile app", 27), (3, "Marketplace", 15), (4, "Phone", 8), (5, "In store", 4)]
PRODUCTS = [
    "Coffee beans", "Tea sampler", "Mug", "French press", "Grinder", "Kettle",
    "Filter papers", "Travel cup", "Espresso machine", "Milk frother",
    "Cold brew kit", "Scale", "Gift card", "Descaler", "Pour-over stand",
    "Tea infuser", "Cocoa", "Syrup set",
]  # fmt: skip
PAYMENTS = [("Card", 55), ("PayPal", 20), ("Apple Pay", 9), ("Gift card", 4), (None, 12)]
# Busier in November and December, quieter in the summer
MONTH_WEIGHT = [0.9, 0.8, 0.9, 0.9, 1.0, 0.8, 0.7, 0.7, 1.0, 1.1, 1.6, 2.0]
# Monday to Sunday
WEEKDAY_WEIGHT = [1.1, 1.0, 1.0, 1.05, 1.2, 0.8, 0.6]
# A lunchtime and an evening peak
HOUR_WEIGHT = [
    0.2, 0.1, 0.1, 0.1, 0.1, 0.2, 0.4, 0.8, 1.0, 1.1, 1.2, 1.5,
    1.9, 1.8, 1.2, 1.0, 1.0, 1.1, 1.4, 1.8, 1.9, 1.5, 0.9, 0.5,
]  # fmt: skip

COUNTRIES = {
    "United Kingdom": [("London", 50), ("Manchester", 18), ("Leeds", 10), ("Bristol", 9), ("Glasgow", 8)],
    "United States": [("New York", 30), ("Chicago", 16), ("Austin", 11), ("Seattle", 10)],
    "Germany": [("Berlin", 20), ("Munich", 13), ("Hamburg", 9)],
    "France": [("Paris", 25), ("Lyon", 8), ("Marseille", 6)],
    "Japan": [("Tokyo", 18), ("Osaka", 8)],
    "Brazil": [("São Paulo", 10), ("Rio de Janeiro", 6)],
    "Australia": [("Sydney", 7), ("Melbourne", 6)],
}
COUNTRY_WEIGHT = {
    "United Kingdom": 30, "United States": 26, "Germany": 14, "France": 11,
    "Japan": 8, "Brazil": 6, "Australia": 5,
}  # fmt: skip
SEGMENTS = [("Consumer", 62), ("Business", 28), ("Education", 10)]

# Kinds of ledger entry: the range of each amount
LEDGER = [
    ("Sales", 50, (20, 400)),
    ("Interest", 6, (1, 30)),
    ("Refunds", 14, (-300, -15)),
    ("Fees", 18, (-40, -2)),
    ("Adjustments", 12, (-80, 60)),
]


def pick(rng, weighted):
    "One value from [(value, weight), ...]"
    values = [item[0] for item in weighted]
    weights = [item[-1] for item in weighted]
    return rng.choices(values, weights)[0]


def order_times(rng, n):
    "n times from 2023 to 2025, following the month, weekday and hour weights"
    start = datetime.date(2023, 1, 1)
    days = [start + datetime.timedelta(days=i) for i in range((datetime.date(2026, 1, 1) - start).days)]
    # A little growth from year to year
    day_weights = [
        MONTH_WEIGHT[d.month - 1] * WEEKDAY_WEIGHT[d.weekday()] * (1 + 0.25 * (d.year - 2023))
        for d in days
    ]
    times = []
    for day in rng.choices(days, day_weights, k=n):
        hour = rng.choices(range(24), HOUR_WEIGHT)[0]
        moment = datetime.datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60))
        times.append(moment)
    return sorted(times)


def build(path=PATH):
    rng = random.Random(20261127)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript("""
        create table channels (id integer primary key, name text);
        create table orders (
            id integer primary key,
            placed_at text,
            status text,
            channel_id integer references channels(id),
            product text,
            payment text,
            amount real
        );
        create table customers (
            id integer primary key,
            name text,
            country text,
            city text,
            segment text,
            signup_date text
        );
        create table ledger (id integer primary key, posted_on text, kind text, amount real);
        create table readings (id integer primary key, read_at integer, temp_c real);
        create table sessions (id integer primary key, started_time integer, platform text, minutes real);
        """)
    conn.executemany("insert into channels values (?, ?)", [(i, name) for i, name, _ in CHANNELS])

    # Products: each a little less popular than the one before
    product_weights = [1 / (i + 1) ** 0.9 for i in range(len(PRODUCTS))]
    orders = []
    for i, placed in enumerate(order_times(rng, 3000)):
        product = rng.choices(PRODUCTS, product_weights)[0]
        base = 12 + 8 * PRODUCTS.index(product) % 90
        orders.append(
            (
                i + 1,
                placed.isoformat(sep=" "),
                pick(rng, STATUSES),
                pick(rng, [(i, w) for i, _, w in CHANNELS]),
                product,
                pick(rng, PAYMENTS),
                round(base * rng.uniform(0.6, 2.4), 2),
            )
        )
    conn.executemany("insert into orders values (?, ?, ?, ?, ?, ?, ?)", orders)

    customers = []
    first = datetime.date(2019, 3, 1)
    for i in range(2000):
        country = pick(rng, list(COUNTRY_WEIGHT.items()))
        city = pick(rng, COUNTRIES[country])
        signup = first + datetime.timedelta(days=int(rng.triangular(0, 2450, 2300)))
        customers.append((i + 1, f"Customer {i + 1}", country, city, pick(rng, SEGMENTS), signup.isoformat()))
    conn.executemany("insert into customers values (?, ?, ?, ?, ?, ?)", customers)

    ledger = []
    for i in range(1200):
        kind, _, (low, high) = rng.choices(LEDGER, [w for _, w, _ in LEDGER])[0]
        day = datetime.date(2025, 1, 1) + datetime.timedelta(days=rng.randrange(365))
        ledger.append((i + 1, day.isoformat(), kind, round(rng.uniform(low, high), 2)))
    conn.executemany("insert into ledger values (?, ?, ?, ?)", ledger)

    # Ten days of hourly temperatures in winter: coldest before dawn
    readings = []
    start = int(datetime.datetime(2026, 1, 10, tzinfo=datetime.timezone.utc).timestamp())
    for hour in range(240):
        daily = -4 * math.cos(2 * math.pi * ((hour % 24) - 4) / 24)
        readings.append((hour + 1, start + 3600 * hour, round(1.5 + daily + rng.gauss(0, 1.2), 1)))
    conn.executemany("insert into readings values (?, ?, ?)", readings)

    # Three months of sessions: busiest at weekends
    sessions = []
    begin = datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc)
    weights = []
    for minute in range(0, 92 * 24 * 60, 30):
        moment = begin + datetime.timedelta(minutes=minute)
        weekend = 1.8 if moment.weekday() >= 5 else 1.0
        weights.append(weekend * HOUR_WEIGHT[moment.hour])
    slots = rng.choices(range(len(weights)), weights, k=2500)
    for i, slot in enumerate(sorted(slots)):
        moment = begin + datetime.timedelta(minutes=30 * slot + rng.randrange(30))
        sessions.append(
            (
                i + 1,
                int(moment.timestamp() * 1000),
                pick(rng, [("iOS", 48), ("Android", 41), ("Web", 11)]),
                round(rng.expovariate(1 / 9), 1),
            )
        )
    conn.executemany("insert into sessions values (?, ?, ?, ?)", sessions)
    conn.commit()
    conn.close()
    return path


if __name__ == "__main__":
    print(f"Wrote {build()}")
