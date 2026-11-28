// Geometry and layout for circular charts. Pure functions, with no DOM
// access, so they can be tested in node.
//
// Angles are in radians, as d3.arc() takes them: 0 is 12 o'clock and they
// grow clockwise. Points are [x, y] from the center of the circle, with y
// growing downwards as on the screen.

export const TAU = 2 * Math.PI;
// The donut's hole, as a share of its radius
export const HOLE = 0.58;
// Room left around the circle: for labels at full size, and on a thumbnail
export const PAD = 28;
export const THUMBNAIL_PAD = 6;
// The legend goes beside the circle at this width and more, otherwise below
export const LEGEND_RIGHT_MIN_WIDTH = 520;
// Slices below this share of the whole get no label
export const MIN_LABEL_SHARE = 0.04;
// Between the circle and the legend beside it
export const GAP = 24;

// The angles a sweep covers: the whole circle, or the top half from
// 9 o'clock to 3 o'clock
export function sweepAngles(sweep) {
  return sweep === "half" ? { start: -Math.PI / 2, end: Math.PI / 2 } : { start: 0, end: TAU };
}

// The point at an angle and a distance from the center
export function polar(angle, radius) {
  return [radius * Math.sin(angle), -radius * Math.cos(angle)];
}

// Start and end angles for each value, in order, so that each one's angle
// is in proportion to its value. Values that are not above zero get no
// angle. The angles always add up to the sweep, from start to end.
export function sliceAngles(values, { start = 0, end = TAU } = {}) {
  const sizes = values.map((value) => (typeof value === "number" && value > 0 ? value : 0));
  const total = sizes.reduce((sum, value) => sum + value, 0);
  let angle = start;
  let running = 0;
  return sizes.map((size) => {
    const from = angle;
    running += size;
    // From the running total, so rounding cannot leave a gap at the end
    angle = total ? start + ((end - start) * running) / total : start;
    return { start: from, end: angle, share: total ? size / total : 0 };
  });
}

// A share as a label: whole percents, and "<1%" for anything that would
// round to zero. Shares are not adjusted to add up to 100.
export function shareText(share) {
  if (!(share > 0)) return "0%";
  if (share < 0.005) return "<1%";
  return `${Math.round(share * 100)}%`;
}

// Whether a point is inside a ring sector, `inset` pixels in from its edges
export function inSector([x, y], { start, end, inner, outer }, inset = 0) {
  const r = Math.hypot(x, y);
  if (r < inner + inset || r > outer - inset) return false;
  if (end - start >= TAU - 1e-9) return true;
  // The point's angle, measured like a slice's, brought into range
  let angle = Math.atan2(x, -y);
  while (angle < start) angle += TAU;
  while (angle >= start + TAU) angle -= TAU;
  if (angle > end) return false;
  // Far enough from both straight edges, if the slice is not too wide for
  // that to mean anything
  if (end - start > Math.PI) return true;
  const distance = (edge) => Math.abs(x * Math.cos(edge) + y * Math.sin(edge));
  return distance(start) >= inset && distance(end) >= inset;
}

// Whether a box w by h centred on a point is inside a ring sector
export function boxInSector([x, y], w, h, sector, inset = 2) {
  const corners = [
    [x - w / 2, y - h / 2],
    [x + w / 2, y - h / 2],
    [x - w / 2, y + h / 2],
    [x + w / 2, y + h / 2],
  ];
  return corners.every((corner) => inSector(corner, sector, inset));
}

// Where each slice's label goes. `slices` are [{start, end, share, width,
// height}], width and height being the label's size in pixels. Returns, for
// each slice, {mode: "inside" | "outside" | "none", x, y, anchor, leader},
// with the label's middle at x, y from the center. An outside label is
// written from x, y towards the outside, and `leader` is the line from the
// slice to it.
//
// A label goes inside its slice when it fits, outside with a short leader
// when the slice is too thin but at least minShare of the whole, and
// nowhere otherwise. Outside labels on each side are moved apart so they
// do not overlap, and kept above `bottom`, if it is given.
export function labelPlan(slices, { radius, inner = 0, minShare = MIN_LABEL_SHARE, bottom = null } = {}) {
  const middleRadius = inner > 0 ? (inner + radius) / 2 : radius * 0.62;
  const plan = slices.map((slice) => {
    const { start, end, share, width = 0, height = 0 } = slice;
    if (!(share > 0) || !width) return { mode: "none" };
    const sector = { start, end, inner, outer: radius };
    const whole = end - start >= TAU - 1e-9;
    const mid = (start + end) / 2;
    // A pie of one slice has its label in the middle
    const at = whole && !inner ? [0, 0] : polar(mid, middleRadius);
    if (boxInSector(at, width, height, sector)) {
      return { mode: "inside", x: at[0], y: at[1], anchor: "middle" };
    }
    if (share < minShare) return { mode: "none" };
    const [ex, ey] = polar(mid, radius + 10);
    const side = Math.sin(mid) < -1e-9 ? -1 : 1;
    return { mode: "outside", side, mid, x: ex + side * 4, y: ey, width, height, anchor: side < 0 ? "end" : "start" };
  });

  // Move outside labels apart, one side at a time, top to bottom
  for (const side of [-1, 1]) {
    const placed = plan.filter((p) => p.mode === "outside" && p.side === side).sort((a, b) => a.y - b.y);
    for (let i = 1; i < placed.length; i++) {
      const previous = placed[i - 1];
      const least = previous.y + (previous.height + placed[i].height) / 2 + 2;
      if (placed[i].y < least) placed[i].y = least;
    }
    // Then back up from the bottom edge, keeping them apart
    if (bottom !== null) {
      let limit = bottom;
      for (let i = placed.length - 1; i >= 0; i--) {
        const p = placed[i];
        if (p.y + p.height / 2 > limit) p.y = limit - p.height / 2;
        limit = p.y - p.height / 2 - 2;
      }
    }
  }
  return plan.map((p) => {
    if (p.mode !== "outside") return p;
    const { mid, side, ...rest } = p;
    return {
      ...rest,
      leader: [polar(mid, radius + 2), [p.x - side * 3, p.y]],
    };
  });
}

// Where the circle and the legend go. Returns {legend, svgWidth, svgHeight,
// cx, cy, radius}: legend is "right", "below" or "none", and cx, cy is the
// circle's center within an svg svgWidth by svgHeight.
//
// - a thumbnail: the circle only, as large as fits
// - full size, at least 520 wide: the circle on the left, the legend right
// - full size, narrower, or a half sweep: the circle on top, legend below
//
// `labelWidth` is the widest label that might go outside the circle: there
// has to be room for it beside the circle, as well as for its leader.
// `legendWidth` is how wide the legend beside the circle would be.
export function layout(
  width,
  height,
  { thumbnail = false, sweep = "full", legendWidth = 0, labelWidth = 0, maxRadius = Infinity } = {}
) {
  const half = sweep === "half";
  const pad = thumbnail ? THUMBNAIL_PAD : PAD;
  const padX = thumbnail ? pad : Math.max(pad, Math.ceil(labelWidth) + 18);
  if (thumbnail) {
    const radius = half
      ? Math.max(1, Math.min(width / 2 - pad, height - 2 * pad))
      : Math.max(1, Math.min(width, height) / 2 - pad);
    return {
      legend: "none",
      svgWidth: width,
      svgHeight: height,
      cx: width / 2,
      cy: half ? (height + radius) / 2 : height / 2,
      radius,
    };
  }
  if (half) {
    // Room under the baseline, for labels beside the ends of the arc
    const bottom = 12;
    const radius = Math.max(20, Math.min(width / 2 - padX, height - pad - bottom, maxRadius));
    return {
      legend: "below",
      svgWidth: width,
      svgHeight: Math.ceil(pad + radius + bottom),
      cx: width / 2,
      cy: pad + radius,
      radius,
    };
  }
  if (width >= LEGEND_RIGHT_MIN_WIDTH) {
    const room = width - legendWidth - GAP;
    const radius = Math.max(20, Math.min(room / 2 - padX, height / 2 - pad, maxRadius));
    const svgWidth = Math.ceil(2 * (radius + padX));
    return { legend: "right", svgWidth, svgHeight: height, cx: svgWidth / 2, cy: height / 2, radius };
  }
  const radius = Math.max(20, Math.min(width / 2 - padX, height / 2 - pad, maxRadius));
  const svgHeight = Math.ceil(2 * (radius + pad));
  return { legend: "below", svgWidth: width, svgHeight, cx: width / 2, cy: svgHeight / 2, radius };
}

// --- Sunburst -----------------------------------------------------------------

// The two rings, as shares of the radius
export const INNER_RING = [0.28, 0.62];
export const OUTER_RING = [0.64, 1];

// Rows from SunburstChart.compile(), in order, grouped into parents: one
// for each run of rows with the same parent. Each parent is {parent,
// parent_is_other, parent_label, value, children}, and each child is its
// row. Rows that are not above zero are left out.
export function nest(rows) {
  const parents = [];
  let current = null;
  for (const row of rows) {
    if (!(typeof row.value === "number" && row.value > 0)) continue;
    const isOther = !!row.parent_is_other;
    if (!current || current.parent_is_other !== isOther || current.parent !== row.parent) {
      current = { parent: row.parent, parent_is_other: isOther, parent_label: row.parent_label, value: 0, children: [] };
      parents.push(current);
    }
    current.value += row.value;
    current.children.push(row);
  }
  return parents;
}

// Angles for a sunburst: each parent's in proportion to its value, and its
// children's within it. Returns the parents with {start, end, share} added,
// and the same on each child, its share being of the whole.
export function sunburstAngles(parents, sweep = { start: 0, end: TAU }) {
  const angles = sliceAngles(
    parents.map((p) => p.value),
    sweep
  );
  return parents.map((parent, i) => {
    const { start, end, share } = angles[i];
    const inner = sliceAngles(
      parent.children.map((c) => c.value),
      { start, end }
    );
    const children = parent.children.map((child, j) => ({
      ...child,
      start: inner[j].start,
      end: inner[j].end,
      share: share * inner[j].share,
      shareOfParent: inner[j].share,
    }));
    return { ...parent, start, end, share, children };
  });
}

// How far a child's color is mixed toward the background: the largest
// child is closest to its parent's color, and each one after it paler.
// An "Other" child is the palest of all.
export function tintAmount(rank, count, isOther = false) {
  const [least, most] = [0.18, 0.62];
  if (isOther) return 0.74;
  if (count <= 1) return least;
  return least + ((most - least) * rank) / (count - 1);
}

// A label written along the radius of a ring sector, reading outwards on
// the right and inwards on the left, so it is never upside down. Returns
// {x, y, rotate} for its middle, rotate in degrees, or null when the sector
// is too thin for text `height` high or the ring too narrow for `width`.
export function radialLabel({ start, end }, { inner, outer, width, height = 12, pad = 4 }) {
  if (!(end > start)) return null;
  const middle = (inner + outer) / 2;
  if (width + 2 * pad > outer - inner) return null;
  // The arc across the sector, where it is narrowest: at the ring's inside
  if ((end - start) * inner < height + 2) return null;
  const mid = (start + end) / 2;
  const [x, y] = polar(mid, middle);
  let rotate = (mid * 180) / Math.PI - 90;
  if (Math.sin(mid) < 0) rotate += 180;
  if (rotate > 180) rotate -= 360;
  return { x, y, rotate };
}

// --- Rose ---------------------------------------------------------------------

// The rose's center hole, as a share of its radius
export const ROSE_HOLE = 0.06;

// The radius of a rose wedge, so that the area it fills, between the hole
// r0 and its edge, is in proportion to its value: 0 is r0 and max is R
export function roseRadius(value, max, r0, R) {
  if (!(max > 0) || !(value > 0)) return r0;
  const share = Math.min(1, value / max);
  return Math.sqrt(r0 * r0 + (R * R - r0 * r0) * share);
}

// Three round values for the rose's rings, all at or below max: the
// largest step from 1, 2, 2.5 and 5 times a power of ten that fits three
// times. Returns [] for a max that is not above zero.
export function ringValues(max) {
  if (!(max > 0) || !Number.isFinite(max)) return [];
  const target = max / 3;
  let power = 10 ** Math.floor(Math.log10(target));
  let step = power;
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * power <= target * (1 + 1e-9)) step = m * power;
  }
  // Round away floating point dust, such as 0.30000000000000004
  const clean = (v) => Number(v.toPrecision(12));
  return [1, 2, 3].map((n) => clean(n * step));
}

// Where a label outside a circle goes: its anchor point and alignment, so
// that it sits clear of the circle at every angle
export function outsideLabel(angle, radius, { gap = 6, height = 12 } = {}) {
  const sin = Math.sin(angle);
  const cos = Math.cos(angle);
  // Near 12 and 6 o'clock the text's height, not its width, faces the circle
  const [x, y] = polar(angle, radius + gap + (Math.abs(cos) * height) / 2);
  const anchor = sin > 0.2 ? "start" : sin < -0.2 ? "end" : "middle";
  return { x, y, anchor };
}

// Where a rose goes: a circle with room for its labels outside it, and a
// caption under it. Returns {svgWidth, svgHeight, cx, cy, radius}.
export function roseLayout(
  width,
  height,
  { thumbnail = false, labelWidth = 0, labelHeight = 12, caption = 0, maxRadius = Infinity } = {}
) {
  if (thumbnail) {
    const radius = Math.max(1, Math.min(width, height) / 2 - THUMBNAIL_PAD);
    return { svgWidth: width, svgHeight: height, cx: width / 2, cy: height / 2, radius };
  }
  const padX = Math.ceil(labelWidth) + 10;
  const padY = labelHeight + 10;
  const svgHeight = Math.max(40, height - caption);
  const radius = Math.max(20, Math.min(width / 2 - padX, svgHeight / 2 - padY, maxRadius));
  return { svgWidth: width, svgHeight, cx: width / 2, cy: svgHeight / 2, radius };
}
