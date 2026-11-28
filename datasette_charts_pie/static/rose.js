// Draws rose charts from the rows RoseChart.compile() returns: key, the
// step of the cycle (1 to 12 for months, 0 for Monday to 6 for Sunday, 0
// to 23 for hours), and value. Steps with no rows are not in the rows.
import { ROSE_HOLE, TAU, outsideLabel, ringValues, roseLayout, roseRadius } from "./arcs.js";
import { fontFamily, htmlEl, message, svgEl, tooltip } from "./draw.js";

const MAX_RADIUS = 190;
// Under this width, months are written as single letters
const NARROW = 420;
const CAPTION_HEIGHT = 22;

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const pad2 = (n) => String(n).padStart(2, "0");

// The steps of a cycle: their keys, full names and labels around the edge
export function cycleSteps(cycle, narrow = false) {
  if (cycle === "weekday") {
    return WEEKDAYS.map((name, i) => ({ key: i, name, label: name.slice(0, 3) }));
  }
  if (cycle === "hour") {
    return Array.from({ length: 24 }, (_, h) => ({
      key: h,
      name: `${pad2(h)}:00 to ${pad2((h + 1) % 24)}:00`,
      // Every third hour is labelled
      label: h % 3 === 0 ? pad2(h) : "",
    }));
  }
  return MONTHS.map((name, i) => ({ key: i + 1, name, label: narrow ? name[0] : name.slice(0, 3) }));
}

export function render(el, ctx) {
  const { d3, theme, meta, helpers } = ctx;
  const { mount, isThumbnail, fmt, fmtCompact, textWidth, annotate } = helpers;
  const thumbnail = isThumbnail(ctx);

  const values = ctx.data.map((d) => d.value).filter((v) => typeof v === "number");
  if (values.some((v) => v < 0)) return message(el, ctx, "A rose chart cannot show negative values");
  const max = Math.max(0, ...values);
  if (!(max > 0)) return message(el, ctx, "Nothing to show");

  const family = fontFamily(el);
  const byKey = new Map(ctx.data.map((d) => [d.key, d.value]));
  const steps = cycleSteps(meta.cycle || "month", ctx.width < NARROW).map((step) => ({
    ...step,
    value: byKey.has(step.key) ? byKey.get(step.key) : null,
  }));
  const labelFont = `12px ${family}`;
  const labelWidth = thumbnail ? 0 : Math.max(0, ...steps.map((s) => textWidth(s.label, labelFont)));
  const box = roseLayout(ctx.width, ctx.height, {
    thumbnail,
    labelWidth,
    caption: thumbnail ? 0 : CAPTION_HEIGHT,
    maxRadius: MAX_RADIUS,
  });
  const R = box.radius;
  const r0 = R * ROSE_HOLE;
  const angle = TAU / steps.length;

  const highest = steps.reduce((best, s) => ((s.value || 0) > (best.value || 0) ? s : best), steps[0]);
  const title = meta.title || `${meta.y || "Rows"} by ${meta.cycle} (${meta.x})`;
  const svg = svgEl("svg", {
    width: box.svgWidth,
    height: box.svgHeight,
    viewBox: `0 0 ${box.svgWidth} ${box.svgHeight}`,
    // Its steps are labelled for screen readers, so it is not one image
    role: thumbnail ? "img" : "figure",
    "aria-label": `${title}. Highest: ${highest.name}, ${fmt(highest.value)}.`,
    "font-size": 12,
    style: `display: block; overflow: visible; font-family: inherit; color: ${theme.ink2}`,
  });
  const g = svgEl("g", { transform: `translate(${box.cx},${box.cy})` });
  svg.append(g);

  const arc = d3.arc();
  const wedges = svgEl("g", {
    fill: theme.series[0],
    stroke: theme.surface,
    "stroke-width": thumbnail ? 0.5 : 1,
    "stroke-linejoin": "round",
  });
  steps.forEach((step, i) => {
    if (!(step.value > 0)) return;
    const outer = roseRadius(step.value, max, r0, R);
    wedges.append(
      svgEl("path", {
        d: arc({ innerRadius: r0, outerRadius: outer, startAngle: i * angle, endAngle: (i + 1) * angle }),
      })
    );
  });
  g.append(wedges);

  if (!thumbnail) {
    drawRings(g, { max, r0, R, theme, family, fmtCompact });
    drawLabels(g, steps, { R, angle, theme, labelFont });
    // A target for each step's tooltip, the full radius, so an empty or
    // small wedge can be hovered as easily as the largest
    const targets = svgEl("g", { fill: "transparent" });
    steps.forEach((step, i) => {
      const path = svgEl("path", {
        d: arc({ innerRadius: 0, outerRadius: R, startAngle: i * angle, endAngle: (i + 1) * angle }),
      });
      tooltip(el, ctx, path, [step.name, step.value === null ? "No rows" : fmt(step.value)], { highlight: "shade" });
      targets.append(path);
    });
    g.append(targets);
  }

  const figure = htmlEl("figure", { margin: "0", display: "flex", flexDirection: "column", alignItems: "center" });
  figure.className = "dcp-chart";
  figure.append(svg);
  if (!thumbnail && meta.y) {
    // What the radius shows, as there is no axis to say it
    const caption = htmlEl(
      "figcaption",
      { fontSize: "12px", lineHeight: `${CAPTION_HEIGHT}px`, color: theme.ink2, textAlign: "center" },
      meta.y
    );
    figure.append(caption);
  }
  const drawn = annotate(el, ctx, figure, {});
  mount(el, ctx, drawn);
}

// Three rings at round values, over the wedges, each labelled up the
// 12 o'clock line
function drawRings(g, { max, r0, R, theme, family, fmtCompact }) {
  const layer = svgEl("g", { class: "dcp-rings", "pointer-events": "none" });
  const font = `10px ${family}`;
  for (const value of ringValues(max)) {
    const r = roseRadius(value, max, r0, R);
    layer.append(svgEl("circle", { r, fill: "none", stroke: theme.grid, "stroke-width": 1 }));
    layer.append(
      svgEl(
        "text",
        {
          x: 3,
          y: -r - 2,
          fill: theme.ink2,
          stroke: theme.surface,
          "stroke-width": 3,
          "stroke-linejoin": "round",
          "paint-order": "stroke",
          style: `font: ${font}`,
        },
        fmtCompact(value)
      )
    );
  }
  g.append(layer);
}

// The steps' names around the outside, at the middle of each wedge
function drawLabels(g, steps, { R, angle, theme, labelFont }) {
  const layer = svgEl("g", { class: "dcp-labels", "pointer-events": "none", "dominant-baseline": "central" });
  steps.forEach((step, i) => {
    if (!step.label) return;
    // An hour's label goes on the line where it starts, as on a clock
    const at = steps.length === 24 ? i * angle : (i + 0.5) * angle;
    const place = outsideLabel(at, R);
    layer.append(
      svgEl(
        "text",
        { x: place.x, y: place.y, "text-anchor": place.anchor, fill: theme.ink2, style: `font: ${labelFont}` },
        step.label
      )
    );
  });
  g.append(layer);
}
