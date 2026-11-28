"""
The geometry in static/arcs.js, run in node. Skipped without node.
"""

import json
import math
import pathlib
import shutil
import subprocess

import pytest

ARCS = pathlib.Path(__file__).parent.parent / "datasette_charts_pie" / "static" / "arcs.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def arcs(expression):
    "The value of a JavaScript expression, with arcs.js imported as `a`"
    script = f"""
    const a = await import({json.dumps(ARCS.as_uri())});
    console.log(JSON.stringify(await (async () => ({expression}))()));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_angles_add_up_to_the_sweep():
    slices = arcs("a.sliceAngles([5, 3, 1.5, 0.5])")
    assert slices[0]["start"] == 0
    assert slices[-1]["end"] == pytest.approx(2 * math.pi)
    # Each starts where the last ended, in proportion to its value
    for before, after in zip(slices, slices[1:]):
        assert after["start"] == before["end"]
    assert [s["share"] for s in slices] == [0.5, 0.3, 0.15, 0.05]
    assert slices[1]["end"] - slices[1]["start"] == pytest.approx(0.3 * 2 * math.pi)


def test_values_not_above_zero_get_no_angle():
    slices = arcs("a.sliceAngles([2, 0, null, -1, 2])")
    assert [s["end"] - s["start"] for s in slices][1:4] == [0, 0, 0]
    assert slices[-1]["end"] == pytest.approx(2 * math.pi)


def test_single_slice_is_a_full_circle():
    assert arcs("a.sliceAngles([42])") == [{"start": 0, "end": 2 * math.pi, "share": 1}]


def test_half_sweep():
    assert arcs("a.sweepAngles('half')") == {"start": -math.pi / 2, "end": math.pi / 2}
    slices = arcs("a.sliceAngles([1, 1], a.sweepAngles('half'))")
    assert slices[0] == {"start": -math.pi / 2, "end": 0, "share": 0.5}
    assert slices[1]["end"] == pytest.approx(math.pi / 2)


def test_share_text():
    assert arcs("[0.31, 0.004, 0.005, 0.999, 1, 0].map(a.shareText)") == [
        "31%",
        "<1%",
        "1%",
        "100%",
        "100%",
        "0%",
    ]


def test_polar_runs_clockwise_from_twelve():
    points = arcs("[0, Math.PI / 2, Math.PI].map((angle) => a.polar(angle, 10))")
    assert points[0] == pytest.approx([0, -10])
    assert points[1] == pytest.approx([10, 0])
    assert points[2] == pytest.approx([0, 10], abs=1e-9)


def plan(values, width=24, **options):
    "The label plan for slices of these values, each label `width` wide"
    return arcs(f"""
    a.labelPlan(
      a.sliceAngles({json.dumps(values)}).map((s) => ({{ ...s, width: {width}, height: 14 }})),
      {json.dumps({"radius": 120, **options})}
    )
    """)


def test_label_thresholds():
    # 60% and 30% fit inside; 6% is too thin but big enough to go outside;
    # 3% and 1% are under 4% and get no label
    modes = [p["mode"] for p in plan([60, 30, 6, 3, 1])]
    assert modes == ["inside", "inside", "outside", "none", "none"]


def test_outside_label_has_a_leader_on_its_side():
    places = plan([60, 30, 6, 3, 1])
    outside = places[2]
    # 6% starting at 90% of the way round: on the left, near 12 o'clock
    assert outside["anchor"] == "end"
    assert outside["x"] < 0 and outside["y"] < 0
    (x1, y1), (x2, y2) = outside["leader"]
    assert math.hypot(x1, y1) == pytest.approx(122)
    assert x2 < x1


def test_outside_labels_do_not_overlap():
    # Many thin slices on the same side
    places = [p for p in plan([80, 5, 5, 5, 5]) if p["mode"] == "outside"]
    assert len(places) >= 3
    ys = sorted(p["y"] for p in places if p["anchor"] == "end")
    for before, after in zip(ys, ys[1:]):
        assert after - before >= 14


def test_a_wide_label_goes_outside():
    assert plan([50, 50], width=300)[0]["mode"] == "outside"


def test_single_slice_label_in_the_middle():
    assert plan([5]) == [{"mode": "inside", "x": 0, "y": 0, "anchor": "middle"}]


def test_donut_labels_on_the_ring():
    place = plan([50, 50], inner=70)[0]
    assert place["mode"] == "inside"
    assert math.hypot(place["x"], place["y"]) == pytest.approx(95)


def test_layout_legend_right_from_520():
    box = arcs("a.layout(640, 340, { legendWidth: 200 })")
    assert box["legend"] == "right"
    assert box["svgHeight"] == 340
    assert box["radius"] == 340 / 2 - 28
    assert box["cy"] == 170
    narrow = arcs("a.layout(519, 340, { legendWidth: 200 })")
    assert narrow["legend"] == "below"
    assert narrow["svgWidth"] == 519
    assert narrow["radius"] <= 519 / 2 - 28


def test_layout_thumbnail():
    box = arcs("a.layout(208, 112, { thumbnail: true })")
    assert box == {
        "legend": "none",
        "svgWidth": 208,
        "svgHeight": 112,
        "cx": 104,
        "cy": 56,
        "radius": 50,
    }


def test_layout_half_sweep():
    box = arcs("a.layout(640, 340, { sweep: 'half', maxRadius: 190 })")
    assert box["legend"] == "below"
    assert box["radius"] == 190
    # The straight edge is near the bottom of the drawing
    assert box["svgHeight"] - box["cy"] == 12
    thumb = arcs("a.layout(208, 112, { thumbnail: true, sweep: 'half' })")
    assert thumb["radius"] == 98
    assert thumb["cy"] - thumb["radius"] == 112 - thumb["cy"]


# --- Sunburst -------------------------------------------------------------------


def test_nest_groups_runs_of_parents():
    rows = [
        {"parent": "UK", "parent_is_other": 0, "child": "London", "value": 6},
        {"parent": "UK", "parent_is_other": 0, "child": None, "child_is_other": 1, "value": 4},
        {"parent": None, "parent_is_other": 0, "child": "Nowhere", "value": 1},
        {"parent": None, "parent_is_other": 1, "child": None, "value": 3},
        {"parent": "US", "parent_is_other": 0, "child": "Austin", "value": 0},
    ]
    parents = arcs(f"a.nest({json.dumps(rows)})")
    # A null parent and the "Other" parent are told apart; zero is left out
    assert [(p["parent"], p["parent_is_other"], p["value"]) for p in parents] == [
        ("UK", False, 10),
        (None, False, 1),
        (None, True, 3),
    ]
    assert [c["child"] for c in parents[0]["children"]] == ["London", None]


def test_sunburst_children_fill_their_parent():
    parents = arcs("""
    a.sunburstAngles([
      { value: 3, children: [{ value: 2 }, { value: 1 }] },
      { value: 1, children: [{ value: 1 }] },
    ])
    """)
    first, second = parents
    assert first["start"] == 0
    assert first["end"] == pytest.approx(0.75 * 2 * math.pi)
    assert first["children"][0]["start"] == first["start"]
    assert first["children"][-1]["end"] == pytest.approx(first["end"])
    assert first["children"][0]["share"] == pytest.approx(0.5)
    assert first["children"][0]["shareOfParent"] == pytest.approx(2 / 3)
    assert second["children"][0]["end"] == pytest.approx(2 * math.pi)


def test_tints_fade_by_rank_with_other_palest():
    amounts = arcs("[0, 1, 2, 3].map((i) => a.tintAmount(i, 4)).concat([a.tintAmount(4, 4, true), a.tintAmount(0, 1)])")
    *ranked, other, only = amounts
    assert ranked == sorted(ranked) and len(set(ranked)) == 4
    assert other > ranked[-1]
    assert only == ranked[0]


def test_radial_label():
    ring = {"inner": 64, "outer": 100}
    # Fits: a quarter of the ring, a label 30 wide in a ring 36 wide
    place = arcs(f"a.radialLabel({{start: 0, end: Math.PI / 2}}, {json.dumps({**ring, 'width': 26})})")
    assert math.hypot(place["x"], place["y"]) == pytest.approx(82)
    assert place["rotate"] == pytest.approx(-45)
    # On the left it is turned round so it is not upside down
    left = arcs(f"a.radialLabel({{start: 1.4 * Math.PI, end: 1.6 * Math.PI}}, {json.dumps({**ring, 'width': 20})})")
    assert left["rotate"] == pytest.approx(0)
    # Too long for the ring, or a sector too thin for the text's height
    assert arcs(f"a.radialLabel({{start: 0, end: 1}}, {json.dumps({**ring, 'width': 40})})") is None
    assert arcs(f"a.radialLabel({{start: 0, end: 0.1}}, {json.dumps({**ring, 'width': 10})})") is None


# --- Rose -----------------------------------------------------------------------


def test_rose_radius():
    # From the hole at r0 to R, so that the area filled is in proportion
    radii = arcs("[0, 25, 100, 400].map((v) => a.roseRadius(v, 100, 0, 120))")
    assert radii == [0, 60, 120, 120]
    r0, R = 6, 120
    values = arcs(f"[0, 25, 100].map((v) => a.roseRadius(v, 100, {r0}, {R}))")
    assert values[0] == r0 and values[2] == R
    area = lambda r: r * r - r0 * r0  # noqa: E731
    assert area(values[1]) == pytest.approx(area(R) / 4)
    assert arcs("a.roseRadius(-3, 100, 6, 120)") == 6


def test_ring_values():
    assert arcs("a.ringValues(330)") == [100, 200, 300]
    assert arcs("a.ringValues(100)") == [25, 50, 75]
    assert arcs("a.ringValues(7)") == [2, 4, 6]
    assert arcs("a.ringValues(0.9)") == [0.25, 0.5, 0.75]
    assert arcs("a.ringValues(0)") == []
    for top in (1, 3, 9.5, 12, 999, 1234567):
        rings = arcs(f"a.ringValues({top})")
        assert len(rings) == 3 and rings[2] <= top


def test_outside_label_anchors():
    places = arcs("[0, Math.PI / 2, Math.PI, 1.5 * Math.PI].map((angle) => a.outsideLabel(angle, 100))")
    assert [p["anchor"] for p in places] == ["middle", "start", "middle", "end"]
    assert places[0]["y"] < -100 and places[2]["y"] > 100
    assert places[1]["x"] == pytest.approx(106)


def test_rose_layout():
    box = arcs("a.roseLayout(640, 340, { labelWidth: 24, caption: 22, maxRadius: 190 })")
    assert box["svgHeight"] == 318
    assert box["radius"] == 318 / 2 - 22
    assert box["cx"] == 320
    thumb = arcs("a.roseLayout(208, 112, { thumbnail: true })")
    assert thumb == {"svgWidth": 208, "svgHeight": 112, "cx": 104, "cy": 56, "radius": 50}


ROSE = ARCS.parent / "rose.js"


def test_cycle_steps():
    script = f"""
    const r = await import({json.dumps(ROSE.as_uri())});
    console.log(JSON.stringify(["month", "weekday", "hour"].map((c) => r.cycleSteps(c))
      .concat([r.cycleSteps("month", true)])));
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True
    )
    months, weekdays, hours, narrow = json.loads(result.stdout)
    assert [m["key"] for m in months] == list(range(1, 13))
    assert months[0]["label"] == "Jan" and narrow[0]["label"] == "J"
    assert weekdays[0] == {"key": 0, "name": "Monday", "label": "Mon"}
    assert [h["label"] for h in hours if h["label"]] == ["00", "03", "06", "09", "12", "15", "18", "21"]
    assert hours[23]["name"] == "23:00 to 00:00"
