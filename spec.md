# datasette-charts-pie: specification

- **Status:** Draft 1
- **Date:** 2026-11-27
- **Name:** `datasette-charts-pie` (Python package `datasette_charts_pie`)
- **Baseline:** datasette-charts commit `162236f` (Release 0.4a0). References to "core" mean datasette-charts at that commit, and to "the plugin docs" mean its `docs/plugins.md`.
- **Not yet run:** every SQL statement and code fragment here is a sketch. None of it has been executed.

## 1. Summary

A Datasette plugin that adds four chart types to datasette-charts through its `register_chart_types` hook:

| Type | Shows | Suggested |
|------|-------|-----------|
| `pie` | Each value of a category as a share of the whole: the top slices plus "Other" | Sometimes, and always ranked below the bar chart of the same column |
| `donut` | The same, with the total in the hole | Never; build by hand |
| `sunburst` | Two categories as two rings: each inner slice broken down by a second column | Never in this version |
| `rose` | A count or aggregate around a cycle: month of year, day of week or hour of day | Sometimes, for date columns that span enough cycles |

These are popular chart types that core leaves out on purpose. The plugin's job is to draw them as honestly as the form allows, and to keep them from crowding out better charts in the suggestions row.

It needs no changes to core. Section 13 lists changes to core that would make it better.

## 2. Goals and non-goals

### Goals

1. **Be there when asked for.** Someone who wants a pie chart can pick one in the builder, link to it with `#chart=`, embed it, and get one from Datasette Agent.
2. **Never mislead by construction.** Slices always add up to the whole. Areas are proportional to values. A chart that cannot be drawn honestly shows a message instead.
3. **Stay out of the way.** Suggestions from this plugin score below core's chart for the same columns, and can be turned off.
4. **Look native.** Use core's theme, colors, number formats and category names, so these charts match the built-in ones in light and dark mode.
5. **Use only the public plugin interface**, with the one guarded exception in section 12.1.

### Non-goals for the first version

- Exploded, 3D and pie-of-pie charts.
- Progress rings and gauges. They need a target number, and a spec's `options` can only hold a choice from a fixed list of strings.
- Small multiples (a pie for each value of a second column).
- Pies on a map, parliament charts, radial bars and nested donuts.
- Rich hover tooltips. Slices get a native `<title>` tooltip (section 9.6).
- Drill-down or any other interaction.

## 3. Decisions

| # | Topic | Decision | Why |
|---|-------|----------|-----|
| P1 | Pie and donut | Two chart types sharing one Python base class and one renderer | People look for "Donut chart" by name in the builder's list, and Datasette Agent's model picks chart types by name and description. An option on `pie` would hide it from both |
| P2 | Duplicate suggestions | Only `pie` proposes. `donut` never does | Core's ranker only removes a duplicate of the same type and columns, so a pie and a donut of one column would both be shown |
| P3 | Aggregates | `pie`, `donut` and `sunburst` take `count` and `sum` only. `rose` takes all six | Slices must add up. An average per slice is not a share of anything. A rose encodes magnitude, not share, so an average per month is fine |
| P4 | "Other" | Always on for `pie`, `donut` and `sunburst`. `other: false` in a spec is ignored | Dropping the small slices would make the rest look like the whole |
| P5 | Slice limit | At most 8 slices plus "Other". A larger `limit` is clamped, not rejected | Core's `seriesColor()` has eight colors and draws everything after them in the "Other" gray. The builder's default `limit` is 10 and it carries `limit` over from the previous chart type, so rejecting 10 would break switching from a bar chart |
| P6 | Channel names | `x`, `series` and `y`, as on `bar` and `stacked_bar` | The builder keeps a column when the new chart type has a channel of the same name, so a bar chart turns into a pie of the same data |
| P7 | Rendering | D3's `arc` from `ctx.d3`, drawn into the plugin's own `<svg>`, with angles from `arcs.js` | Observable Plot has no arc mark. `ctx.d3` is the full D3 7 bundle, so nothing is vendored |
| P8 | Rose radius | Square-root scale from zero, so area is proportional to value | A linear radius makes a value twice as large look four times as large |
| P9 | Rose categories | Time cycles only: the wedges come from a date column and a `cycle` option | A cycle has a fixed, complete set of wedges in a known order. Arbitrary categories in a circle are a bar chart that is harder to read |
| P10 | Annotations | `text` notes only, on all four types | These charts have no x or y axis for lines, ranges or callouts to sit on |
| P11 | Private helpers | Reimplement the few small helpers needed (quoting, aggregate SQL, titles, foreign key labels, time arguments) | The plugin docs say core's `sqlgen`, `label_sql()` and scoring helpers can change in any release |

## 4. Package layout

```
datasette-charts-pie/
    pyproject.toml
    README.md
    datasette_charts_pie/
        __init__.py        # hook implementation, config
        base.py            # quote(), value SQL, titles, FK label SQL, scoring
        pie.py             # PieChart, DonutChart
        sunburst.py        # SunburstChart
        rose.py            # RoseChart
        static/
            arcs.js        # pure geometry and layout, no DOM
            draw.js        # shared drawing: legend, labels, messages
            pie.js         # renders pie and donut
            sunburst.js
            rose.js
    tests/
```

- Created from the `simonw/datasette-plugin` cookiecutter with a static directory.
- Dependency: `datasette-charts`, unpinned until a release with `SOURCE_CTE` and `ctx.helpers` is out (0.3a0 has neither). In development it comes from a checkout at `../datasette-charts`, through `[tool.uv.sources]`.
- Renderer URLs are `/-/static-plugins/datasette-charts-pie/pie.js` and so on. The renderers import `arcs.js` and `draw.js` with relative imports, which resolve against the same directory.

## 5. Registration and configuration

```python
@hookimpl
def register_chart_types(datasette):
    config = datasette.plugin_config("datasette-charts-pie") or {}
    suggest = bool(config.get("suggest", True))
    return [configured(cls, suggest) for cls in (PieChart, DonutChart, SunburstChart, RoseChart)]
```

The hook returns classes, so `configured()` returns a subclass with a `suggest` class attribute. `propose()` returns `[]` when it is false.

```yaml
plugins:
  datasette-charts-pie:
    suggest: true    # false: these charts are never suggested, only built by hand
```

This is the only setting.

## 6. Shared rules

### 6.1 Values

For `pie`, `donut` and `sunburst`, the value of a slice is `count(*)` or `sum(column)`.

- A slice whose value is zero or null is left out.
- If any group's value is negative, there is no whole to take shares of. The SQL reports how many groups are negative, and the renderer shows "A pie chart cannot show negative values: N of these are below zero" in place of the chart ("A donut chart" on a donut). The same rule applies to a rose (section 10.5).
- A null category is a real slice, named "(null)" by core's `categoryName()`, as on a bar chart.

### 6.2 Limits

| Type | Channel | Default `limit` | Most |
|------|---------|-----------------|------|
| `pie`, `donut` | `x` | 6 | 8 |
| `sunburst` | `x` (inner ring) | 6 | 8 |
| `sunburst` | `series` (outer ring), within each inner slice | 5 | 8 |

A spec's `limit` is used as `min(limit, most)`. The effective limit goes to the renderer in `meta.limit`.

### 6.3 Order

Slices run clockwise from 12 o'clock, largest first, with "Other" last. `"sort": "key"` or `"-key"` on `x` orders them by category value instead, for categories with a natural order. `"sort": "value"` (smallest first) is accepted and treated as `-value`.

### 6.4 Colors

- Slice `i` gets `seriesColor(theme, i)`. "Other" gets `theme.other`.
- Slices are separated by a 2 pixel stroke in `theme.surface`, not by an outline.
- Color follows the slice's position in the chart, as on core's stacked bars.

### 6.5 Foreign keys

When the category column has a foreign key with a `label_column` in the profile, the SQL adds a `label` column:

```sql
(select "name" from main."countries" where "id" = t.key) as label
```

The table is written as `main."table"`, as the plugin docs' rules for chart SQL require.

### 6.6 Titles

| Type | Title |
|------|-------|
| `pie`, `donut` | `Share of rows by primary_fuel`, `Share of total capacity_mw by primary_fuel` |
| `sunburst` | `Rows by country, then primary_fuel` |
| `rose` | `Rows by month of the year (started_at)`, `Average temp_c by hour of the day (read_at)` |

## 7. `pie` and `donut`

### 7.1 Class attributes

```python
class PieBase(ChartType):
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
    max_rows = 9
    annotation_types = ("text",)
    annotation_axes = {}


class PieChart(PieBase):
    name = "pie"
    label = "Pie chart"
    description = "Each value of a category as a share of the whole, for up to 8 values"
    js_url = "/-/static-plugins/datasette-charts-pie/pie.js"
    options = {
        "labels": {"label": "Labels", "values": ["percent", "value", "none"], "default": "percent"},
        "sweep": {"label": "Shape", "values": ["full", "half"], "default": "full"},
    }


class DonutChart(PieBase):
    name = "donut"
    label = "Donut chart"
    description = "A pie chart with a hole in the middle that shows the total"
    js_url = "/-/static-plugins/datasette-charts-pie/pie.js"
    options = {
        **PieChart.options,
        "center": {"label": "Center", "values": ["total", "none"], "default": "total"},
    }
```

Each type also has an `icon`: a 24 by 24 inline SVG with `fill="currentColor"`.

### 7.2 Example spec

```json
{
  "v": 1,
  "type": "donut",
  "encoding": {
    "x": {"column": "primary_fuel", "limit": 6, "other": true},
    "y": {"column": "capacity_mw", "aggregate": "sum"}
  },
  "options": {"labels": "percent", "sweep": "full", "center": "total"}
}
```

### 7.3 Validation

The default `validate()` is enough. Nothing extra is rejected: an oversized `limit` and `other: false` are tolerated (P4, P5).

### 7.4 SQL

```sql
with _chart_source as (...),
_chart_base as (select "primary_fuel" as k, "capacity_mw" as v from _chart_source),
_chart_grouped as (
  select k as key, sum(case when typeof(v) in ('integer', 'real') then v end) as value
  from _chart_base group by 1
),
_chart_ranked as (
  select key, value, row_number() over (order by value desc, key) as rn
  from _chart_grouped where value > 0
),
_chart_negative as (select count(*) as negative from _chart_grouped where value < 0)
select t.key as key, t.is_other as is_other, t.value as value, n.negative as negative
from _chart_negative n left join (
  select case when rn <= :chart_limit then key end as key,
    max(rn > :chart_limit) as is_other, sum(value) as value
  from _chart_ranked group by min(rn, :chart_limit + 1)
) t on 1
where t.is_other is not null or n.negative > 0
order by t.is_other, t.value desc, t.key
limit :chart_limit + 1
```

- This is core's bar chart query with three changes: "Other" is always on, groups at or below zero are left out of the ranking, and `negative` reports how many groups were below zero.
- `negative` comes from a one-row CTE joined to the slices, so that when every group is below zero the query still returns one row, `[null, null, null, N]`, and the renderer can say why. With no rows at all it returns nothing.
- As in core, `sum` only adds up numbers: text in a numeric column is ignored.
- With `"sort": "key"` the last `order by` is `is_other, key`.
- For a count, `value` is `count(*)` and `_chart_base.v` is `null`.
- Parameters: the source's own, plus `chart_limit`.

`CompiledQuery.meta`:

```json
{"x": "primary_fuel", "y": "Total capacity_mw", "title": "Share of total capacity_mw by primary_fuel", "limit": 6, "hole": true, "labels": "percent", "sweep": "full", "center": "total"}
```

`hole` is true for `donut`. `title` is for the `aria-label` (section 9.6): a renderer is not handed the chart's title. Putting the options in `meta` with their defaults applied means the renderer never reads `spec.options`.

### 7.5 Edge cases

| Case | Result |
|------|--------|
| No rows, or every value zero | The message "Nothing to show" |
| One slice | A full circle, labelled 100% |
| Any negative group | The message from section 6.1 |
| More values than the limit | The rest are summed into "Other" |
| "Other" is the largest slice | It is still drawn last, in gray |

## 8. `sunburst`

### 8.1 Class attributes

```python
class SunburstChart(ChartType):
    name = "sunburst"
    label = "Sunburst chart"
    description = "Two categories as rings: each slice of the inner ring broken down by a second column"
    js_url = "/-/static-plugins/datasette-charts-pie/sunburst.js"
    channels = [
        Channel(name="x", label="Inner ring", roles=("category", "boolean", "foreign_key"), allows_limit=True),
        Channel(name="series", label="Outer ring", roles=("category", "boolean", "foreign_key"), allows_limit=True),
        Channel(name="y", label="Value", roles=("measure",), aggregates=("count", "sum"), column_required=False),
    ]
    max_rows = 73     # 8 inner slices x (8 outer + Other), plus the inner Other
    annotation_types = ("text",)
    annotation_axes = {}
```

There are no options in this version.

### 8.2 Validation

The default, plus one rule: `x` and `series` must be different columns. The error is `series must be a different column from x`, as in the plugin docs' example.

### 8.3 SQL

The outer ring is ranked within each inner slice, which is what makes it a hierarchy and not a stacked bar bent round:

```sql
with _chart_source as (...),
_chart_base as (select "country" as p, "primary_fuel" as c, null as v from _chart_source),
_chart_cells as (
  select p, c, count(*) as value from _chart_base group by 1, 2 having value > 0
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
select parent, parent_is_other, child, child_is_other, value from (
  select
    case when prn <= :chart_x_limit then p end as parent,
    max(prn > :chart_x_limit) as parent_is_other,
    case when prn <= :chart_x_limit and crn <= :chart_series_limit then c end as child,
    max(prn > :chart_x_limit or crn > :chart_series_limit) as child_is_other,
    sum(value) as value,
    min(prn, :chart_x_limit + 1) as parent_position,
    case when prn > :chart_x_limit then 0 else min(crn, :chart_series_limit + 1) end as child_position
  from _chart_children
  group by parent_position, child_position
)
order by parent_position, child_position
limit 73
```

- The join uses `is`, so null parents match, as core's stacked bar does.
- The inner "Other" slice is one row with no breakdown.
- Negative cells are left out by `having value > 0`. A second query to count them is not worth it; `sum` over a column with negative values is called out in the README as unsupported.
- `parent_label` and `child_label` are added for foreign keys (section 6.5).
- Both limits are clamped as in section 6.2, and the `limit` is `x limit * (series limit + 1) + 1`, which is 73 at most.
- Parameters: the source's own, plus `chart_x_limit` and `chart_series_limit`.

`CompiledQuery.meta`:

```json
{"x": "country", "series": "primary_fuel", "y": "Rows", "title": "Rows by country, then primary_fuel", "limit": 6, "series_limit": 5}
```

### 8.4 Drawing

- Inner ring: one arc per parent, sized by the sum of its rows, colored with `seriesColor()`.
- Outer ring: each parent's children within the parent's angle, in tints of the parent's color: the largest child closest to it, fading toward `theme.surface` by rank. A child "Other" is the palest. The inner "Other" has a plain gray outer arc.
- Tints are mixed toward `theme.surface`: 18% for the largest child, rising evenly to 62% for the smallest, and 74% for a child "Other".
- The legend lists parents only. Children are named by direct labels where the arc is long enough, and by their `<title>` tooltip otherwise. A child's label runs along the radius, so it is never upside down, and is shortened with an ellipsis, down to three letters, to fit the ring's width. It is left out when the arc is shorter than the text is high.
- The inner ring has each parent's share written across it where it fits, as on a pie.
- A child's tooltip has its parent and its name, its value, its share of the whole and its share of its parent.

## 9. Rendering `pie`, `donut` and `sunburst`

### 9.1 Structure

`render(el, ctx)` builds a `<figure>` that holds the chart `<svg>` and an HTML legend, then calls `mount(el, ctx, figure)`. Core's `mount()` only sets a CSS variable and a maximum width on what it is given and puts it in `el`, so it accepts an element that Plot did not make. The plugin docs describe its argument as what `Plot.plot()` returned, an `<svg>` or a `<figure>` (see section 13.5).

### 9.2 Geometry

`arcs.js` holds pure functions with no DOM access:

- `sliceAngles(values, {start, end})`: start and end angles for each value.
- `labelPlan(slices, {radius, measure})`: which slices get a direct label, and where.
- `layout(width, height, {legend, sweep})`: the circle's center and radius, and where the legend goes.

| Size | Layout |
|------|--------|
| Full, 520 pixels wide or more | Circle on the left, legend on the right |
| Full, narrower | Circle on top, legend below |
| Thumbnail (208 by 112) | Circle only: no labels, legend or tooltips |

- Radius: as large as fits, leaving 28 pixels around the circle for labels at full size and 6 for a thumbnail.
- Donut hole: 58% of the radius.
- Sunburst rings: 28% to 62% of the radius, and 64% to 100%.
- `sweep: "half"`: the top half only, from 9 o'clock to 3 o'clock, with the legend below. A donut's total sits on the baseline.
- At full size the radius is at most 190 pixels, so a half circle in a wide panel stays a sensible size.

### 9.3 Labels

- `labels: "percent"` writes the share on or beside each slice, `"value"` writes `fmtCompact(value)`, and `"none"` writes nothing.
- A label is written inside its slice when it fits, outside with a short leader when the slice is thinner than that but at least 4% of the whole, and not at all below 4%.
- Shares are whole percents. A share under 0.5% is written "<1%". They are not adjusted to add up to 100.
- Text is `theme.ink2`, or inside a slice whichever of white, `theme.ink` and `theme.surface` contrasts more with the slice's color. In the dark theme `ink` is light too, so `surface` is what gives dark text on the brighter slice colors.

### 9.4 Legend

One row for each slice: a color swatch, `categoryName(key, is_other, label)`, the value from `fmt()`, and the share. Names go through `uniqueNames()`. The legend carries every number in the chart, so the chart is readable without hovering and without telling the colors apart.

### 9.5 Donut center

With `center: "total"`: the sum of all slices in `fmtCompact()` form, with `meta.y` under it in `theme.ink2`. It is left out if the text is wider than the hole.

### 9.6 Tooltips and accessibility

- Each slice has a `<title>`: name, value and share, on separate lines.
- The `<svg>` has `role="img"` and an `aria-label` made from the chart's title and its largest slice, such as "Share of rows by primary_fuel. Largest: Solar, 31%."
- The legend is a real HTML list.

### 9.7 Annotations

Each renderer ends with:

```javascript
const drawn = annotate(el, ctx, figure, {});
mount(el, ctx, drawn);
```

Passing a drawn element and an empty `axes` is what core's map renderer does. Text notes are placed by fractions of the drawing, or as captions under it.

### 9.8 Messages

A chart that cannot be drawn (section 6.1, section 7.5) renders a `<p>` with the message in `theme.ink2`, at the chart's height, so the panel does not jump.

## 10. `rose`

### 10.1 Class attributes

```python
class RoseChart(ChartType):
    name = "rose"
    label = "Rose chart"
    description = (
        "A count or an aggregate for each month of the year, day of the week"
        " or hour of the day, drawn around a circle"
    )
    js_url = "/-/static-plugins/datasette-charts-pie/rose.js"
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
        "cycle": {"label": "Around", "values": ["month", "weekday", "hour"], "default": "month"},
    }
    max_rows = 24
    annotation_types = ("text",)
    annotation_axes = {}
```

`x` does not take `timeUnit`. Core's time units are buckets along a timeline (`2026-11`), and the DSL has no unit for a part of a date (November of any year). The cycle is an option for that reason.

### 10.2 Example spec

```json
{
  "v": 1,
  "type": "rose",
  "encoding": {
    "x": {"column": "started_at"},
    "y": {"aggregate": "count"}
  },
  "options": {"cycle": "month"}
}
```

### 10.3 SQL

```sql
with _chart_source as (...),
_chart_base as (
  select cast(strftime('%m', "started_at") as integer) as k, null as v from _chart_source
)
select k as key, count(*) as value
from _chart_base where k is not null
group by 1 order by 1
limit 25
```

The key expression, where `ARGS` is the column as SQLite's date functions need it:

| Cycle | Key | Range |
|-------|-----|-------|
| `month` | `cast(strftime('%m', ARGS) as integer)` | 1 to 12 |
| `weekday` | `(cast(strftime('%w', ARGS) as integer) + 6) % 7` | 0 (Monday) to 6 (Sunday) |
| `hour` | `cast(strftime('%H', ARGS) as integer)` | 0 to 23 |

| Temporal kind (from the profile) | `ARGS` |
|------|------|
| `iso_date`, `iso_datetime` | `"column"` |
| `unix_seconds` | `"column", 'unixepoch'` |
| `unix_ms` | `"column" / 1000, 'unixepoch'` |

- Everything is in UTC, as in core.
- A value SQLite cannot parse gives a null key and is left out.
- Weeks start on Monday, matching core's week buckets.
- Steps with no rows are not returned; the renderer draws them empty.
- Unlike core, numeric timestamps are not limited to the profile's detection window: a stray 0 lands in January, on a Thursday, at midnight, and stretches nothing.

### 10.4 Compile-time errors

These pass `validate()`, which only sees column names, and fail in `compile()`, which has the profile:

| Case | Message |
|------|---------|
| The column has no temporal kind in the profile | `started is not a date or time column` |
| Kind `year` | `A column of years has no months, weekdays or hours` |
| Kind `iso_date` with cycle `hour` | `created holds dates with no time of day` |

They are raised as core's `SpecError`, which its endpoints turn into a 400 response with the message (section 12.1).

### 10.5 Drawing

- One wedge for each step of the cycle (12, 7 or 24), all the same angle, starting at 12 o'clock and running clockwise. A step with no rows is an empty wedge.
- Radius: `sqrt(r0² + (R² - r0²) * value / max)`, where `r0` is a small center hole (6% of `R`), so the area a wedge fills, from the hole out, is proportional to its value. (Draft 1 had `r0 + (R - r0) * sqrt(value / max)`, which is only proportional when `r0` is zero.)
- One color: `theme.series[0]`. The wedges are one series.
- Rings at three round values, in `theme.grid`, each labelled with `fmtCompact()` up the 12 o'clock line. The values are 1, 2 and 3 times the largest step from 1, 2, 2.5 and 5 times a power of ten that fits three times under the largest value. They are drawn over the wedges, so they can be read against them.
- Labels around the outside: Jan to Dec; Mon to Sun; 00, 03, 06 and so on for hours. Under 420 pixels wide, months become single letters. Months and weekdays are labelled at the middle of their wedge, and hours on the line where they start, as on a clock.
- Each step has a `<title>` with its full name and `fmt(value)`, or "No rows", on a transparent sector the full radius, so a small or empty wedge is as easy to hover as the largest.
- No legend. `meta.y` is written under the chart as the name of what the radius shows.
- A thumbnail has wedges only.
- If any value is negative, which `avg`, `min`, `max` and `sum` allow, the message "A rose chart cannot show negative values" is shown instead.

`meta`: `{"x": "started_at", "y": "Rows", "title": "Rows by month of the year (started_at)", "cycle": "month"}`. `title` is for the `aria-label`, as on a pie: "Rows by month of the year (started_at). Highest: December, 412."

## 11. Suggestions

`propose()` is a pure function of the profile, as core requires. Every score here sits in the rubric's "plausible but unremarkable" band (0.3 to 0.6).

### 11.1 `pie`

A candidate for a column when all of these hold:

- it is one that core's bar chart proposes a count of rows for: its role is `category` or `boolean`, or it is a `foreign_key` with the secondary role `category`
- `distinct_count` is from 3 to 6
- `null_rate` is under 0.2
- its most common value covers at most 90% of non-null rows
- its least common value covers at least 2%
- its values are not all about as common as each other (core's test: the spread of the top counts is within 20% of the largest)

```
score = 0.50 + (0.04 if distinct_count <= 4 else 0) - 0.4 * max(0, null_rate - 0.2) / 0.8
```

The null term is always zero under the rule above; it is written out so the formula matches core's if the rule is relaxed.

- The most a pie scores is 0.54. Core's bar chart of a column with 3 to 30 values scores at least 0.70 before penalties, and at least 0.60 after the penalty for a value that covers over 80% of rows, so the bar chart is always picked first, and the ranker's penalty for showing the same column then lowers the pie further.
- Two values are not enough: core's bar chart of a two-value column scores 0.62, or 0.46 for a boolean, less 0.1 when one value dominates, which a pie at 0.54 could beat. Limiting the pie to core's bar chart columns keeps a bar chart of the same column in the suggestions.
- The spec counts rows: `{"x": {"column": ..., "limit": 6, "other": true}, "y": {"aggregate": "count"}}`.
- At most two candidates, best first, ties by column position.
- Reason: `primary_fuel has 4 values; Solar makes up 41% of rows`. The share is of all rows, nulls included, as the pie draws it; the 90% rule above is of non-null rows.
- Signals: `distinct`, `null_rate`, `top_share`, `min_share`.

A pie of a summed measure is never proposed: the profile cannot tell whether a column's values are parts of a meaningful whole.

### 11.2 `rose`

For each column whose role is `temporal` and whose kind is not `year`, at most one candidate. The cycle is picked from the span between `temporal.min` and `temporal.max`:

| Span | Cycle |
|------|-------|
| 2 years (730 days) or more | `month` |
| 8 weeks (56 days) or more | `weekday` |
| 7 days or more, and the kind is not `iso_date` | `hour` |
| Less | No candidate |

- Score: 0.46, less core's null penalty for a time series (up to 0.4). At most two candidates across all columns, best first, ties by column position.
- Reason: `Rows for each month of the year, across 6 years of started_at`. The span is rounded to whole years for months, weeks for weekdays and days for hours: `across 13 weeks of`, `across 10 days of`.
- Signals: `span_days`, `cycle`, `kind`.

### 11.3 `donut` and `sunburst`

Neither proposes. A donut would duplicate the pie (P2). A sunburst is only worth suggesting when the outer column really nests inside the inner one, such as city inside country, and the profile has no fact that says so. Core's `verify()` could check with one cheap query, but it is not called yet.

## 12. Use of core

### 12.1 The one private import

```python
try:
    from datasette_charts.sqlgen import SpecError
except ImportError:
    class SpecError(ValueError):
        pass
```

`SpecError` is not exported from `datasette_charts`. Core's views turn it into a 400 with its message; any other exception from `compile()` propagates as a server error. With the fallback class the plugin still works if `sqlgen` moves, but section 10.4's errors would become 500s.

### 12.2 Public interface used

- Python: `ChartType`, `Channel`, `Candidate`, `CompiledQuery`, `SOURCE_CTE`, `source.with_clause()`, `source.params`, and the profile attributes the plugin docs list (`columns`, `column()`, `role`, `has_role()`, `distinct_count`, `null_rate`, `non_null`, `top_values`, `temporal`, `foreign_key`).
- JavaScript: `ctx.data`, `ctx.meta`, `ctx.size`, `ctx.width`, `ctx.height`, `ctx.d3`, `ctx.theme`, and the helpers `mount`, `isThumbnail`, `fmt`, `fmtCompact`, `truncate`, `categoryName`, `uniqueNames`, `seriesColor`, `textWidth` and `annotate`.

## 13. Changes to core that would help

None of these block the plugin.

1. **Export `SpecError`** from `datasette_charts`, so a chart type can refuse a spec at compile time without a private import.
2. **A most-allowed `limit` on `Channel`**, so the builder offers 8 for a pie and not 10, and the clamp in P5 is visible to the user.
3. **A way to turn off suggestions by chart type** in core's configuration. That would replace this plugin's `suggest` setting and work for every plugin.
4. **A tooltip helper** for renderers that do not use Plot, so their tooltips match Plot's.
5. **Document that `mount()` takes any `<svg>` or `<figure>`**, not only Plot's output.
6. **Make `label_sql()` and `aggregate_title()` public**, which this plugin and the tutorial's lollipop chart both reimplement.
7. **Call `verify()`**, which would let `sunburst` be suggested for real hierarchies.
8. **A "part of a date" encoding** in the DSL (month of year, day of week, hour of day). Core's bar chart could then show these too, which is often the better chart, and `rose` would use it in place of its `cycle` option.

## 14. Testing

Python, following the pattern in the plugin docs' tutorial (a small SQLite fixture, then the HTTP API):

- The plugin is installed, and `/-/charts/types.json` lists all four types with their channels and options.
- `data.json` for each type: columns, row order, "Other" folding, null categories, foreign key labels, the `negative` count, clamping of `limit` to 8, and `other: false` being ignored.
- `sunburst`: children ranked within each parent; the inner "Other" has one row; `x` equal to `series` is a validation error.
- `rose`: each cycle against each temporal kind; Monday is 0; unparseable values are left out; the three compile-time errors return 400 with their messages.
- `suggest.json`: a pie is proposed for a four-value category and scores below the bar chart of the same column; none for a column with 7 values, a dominant value, or uniform counts; a rose with the right cycle for 3-year, 3-month and 10-day spans; nothing from `donut` or `sunburst`; nothing at all with `suggest: false`.
- Titles and reasons for each type, as exact strings.
- A chart with a `text` annotation validates; one with a `line` annotation is an error.

JavaScript, run in node from pytest as core's `test_renderer_helpers.py` does, skipped when node is not installed:

- `arcs.js`: angles add up to the sweep; a single slice is a full circle; half sweep; label placement thresholds; grouping a sunburst's rows into parents, children filling their parent's angle, tints by rank, and radial labels; rose radius for 0 and max gives `r0` and `R`, and max/4 fills a quarter of the area (halfway when `r0` is 0); ring values; label anchors around the rose.
- `rose.js`: the steps of each cycle, their names and labels.

Not covered by automated tests in this version: the drawn output. The README's screenshots are regenerated by hand and checked by eye in light and dark themes, at full size and as thumbnails.

## 15. Documentation

The README covers: installation, a screenshot of each type, the table from section 1, each type's channels and options, the `suggest` setting, and a short section on when a bar chart is the better choice. Screenshots get full alt text, as in core's README.

## 16. Milestones

| Release | Contents |
|---------|----------|
| 0.1a0 | `pie` and `donut`: SQL, renderer, legend, labels, suggestions, the `suggest` setting |
| 0.1a1 | `sunburst` |
| 0.1a2 | `rose` |
| 0.1 | README screenshots, annotations checked on all four, tested against the then-current datasette-charts |

## 17. Open questions

1. **Should suggestions be on by default?** This draft says yes: someone who installs a pie chart plugin wants pie charts. The alternative is off by default, with the plugin only adding to the builder.
2. **Is `rose` in scope?** It is the least pie-like of the four and the only one with its own SQL shape. It could be its own plugin.
3. **Rose from a column that already holds the cycle**, such as an integer `hour` or `month` column. This draft only reads date columns. Supporting it needs a rule for telling that an integer column is a month.
4. **Weeks starting on Sunday.** A second option on `rose`, or leave it at Monday.
5. **`count_distinct` on a pie.** Left out because distinct counts per slice do not add up to the distinct count of the whole. Is that too strict?
6. **Half sweep as an option or a chart type.** By P1's reasoning a "Half donut chart" might deserve its own entry in the builder's list.
7. **Negative values.** This draft refuses to draw. The alternative is to drop the negative groups and say so under the chart.
8. **Sunburst with more than two rings.** The channel list is fixed per chart type, so a third ring means a third optional channel.
