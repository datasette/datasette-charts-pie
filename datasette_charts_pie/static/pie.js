// Draws pie and donut charts from the rows PieChart.compile() returns:
// key, is_other, value, negative and, for a foreign key, label. Slices are
// already in order, largest first, with "Other" last.
import { HOLE, labelPlan, layout, shareText, sliceAngles, sweepAngles } from "./arcs.js";
import { fontFamily, htmlEl, legend, message, sliceColors, svgEl, textOn, tooltip } from "./draw.js";

// A pie's radius at full size is never more than this, so a wide panel
// does not get a huge half circle
const MAX_RADIUS = 190;
const LABEL_HEIGHT = 14;

export function render(el, ctx) {
  const { d3, theme, meta, helpers } = ctx;
  const { mount, isThumbnail, fmt, fmtCompact, categoryName, uniqueNames, seriesColor, textWidth, annotate } = helpers;
  const thumbnail = isThumbnail(ctx);
  const chartName = meta.hole ? "A donut chart" : "A pie chart";

  const negative = Math.max(0, ...ctx.data.map((d) => d.negative || 0));
  if (negative) {
    const are = negative === 1 ? "is" : "are";
    return message(el, ctx, `${chartName} cannot show negative values: ${fmt(negative)} of these ${are} below zero`);
  }
  const rows = ctx.data.filter((d) => typeof d.value === "number" && d.value > 0);
  if (!rows.length) return message(el, ctx, "Nothing to show");

  const family = fontFamily(el);
  const sweep = meta.sweep === "half" ? "half" : "full";
  const angles = sliceAngles(
    rows.map((d) => d.value),
    sweepAngles(sweep)
  );
  const total = rows.reduce((sum, d) => sum + d.value, 0);
  const names = uniqueNames(rows.map((d) => categoryName(d.key, d.is_other, d.label)));
  const colors = sliceColors(rows, theme, seriesColor);
  const slices = rows.map((d, i) => ({ ...angles[i], value: d.value, name: names[i], color: colors[i] }));

  // Labels on the slices: the share, the value or nothing
  const labelMode = thumbnail ? "none" : meta.labels || "percent";
  const labelFont = `500 12px ${family}`;
  for (const slice of slices) {
    slice.label = labelMode === "percent" ? shareText(slice.share) : labelMode === "value" ? fmtCompact(slice.value) : "";
    slice.width = slice.label ? Math.ceil(textWidth(slice.label, labelFont)) + 2 : 0;
    slice.height = LABEL_HEIGHT;
  }

  const key = thumbnail
    ? null
    : legend(
        ctx,
        slices.map((slice) => ({
          name: slice.name,
          color: slice.color,
          value: fmt(slice.value),
          share: shareText(slice.share),
        })),
        { family, maxNameWidth: Math.min(220, Math.max(120, ctx.width * 0.3)) }
      );
  const box = layout(ctx.width, ctx.height, {
    thumbnail,
    sweep,
    legendWidth: key ? key.width : 0,
    labelWidth: Math.max(0, ...slices.map((slice) => slice.width)),
    maxRadius: MAX_RADIUS,
  });
  const radius = box.radius;
  const inner = meta.hole ? radius * HOLE : 0;

  // The largest slice, for the text alternative: "Other" only if it is all
  const largest = slices.filter((s, i) => !rows[i].is_other).sort((a, b) => b.value - a.value)[0] || slices[0];
  const title = meta.title || `Share of ${String(meta.y || "rows").toLowerCase()} by ${meta.x}`;
  const svg = svgEl("svg", {
    width: box.svgWidth,
    height: box.svgHeight,
    viewBox: `0 0 ${box.svgWidth} ${box.svgHeight}`,
    // Its slices are labelled for screen readers, so it is not one image
    role: thumbnail ? "img" : "figure",
    "aria-label": `${title}. Largest: ${largest.name}, ${shareText(largest.share)}.`,
    "font-size": 12,
    style: `display: block; overflow: visible; flex: none; font-family: inherit; color: ${theme.ink2}`,
  });
  const g = svgEl("g", { transform: `translate(${box.cx},${box.cy})` });
  svg.append(g);

  const arc = d3.arc().innerRadius(inner).outerRadius(radius);
  const wedges = svgEl("g", {
    stroke: theme.surface,
    "stroke-width": thumbnail ? 1 : 2,
    "stroke-linejoin": "round",
  });
  for (const slice of slices) {
    const path = svgEl("path", { d: arc({ startAngle: slice.start, endAngle: slice.end }), fill: slice.color });
    if (!thumbnail) tooltip(el, ctx, path, [slice.name, fmt(slice.value), shareText(slice.share)]);
    wedges.append(path);
  }
  g.append(wedges);

  if (labelMode !== "none") drawLabels(g, slices, { radius, inner, theme, labelFont, bottom: box.svgHeight - box.cy - 2 });
  if (meta.hole && meta.center !== "none" && !thumbnail) {
    drawCenter(g, { total, label: meta.y, inner, sweep, family, theme, fmtCompact, textWidth });
  }

  const figure = htmlEl("figure", {
    margin: "0",
    display: "flex",
    flexDirection: box.legend === "right" ? "row" : "column",
    alignItems: "center",
    gap: box.legend === "right" ? "24px" : "8px",
  });
  figure.className = "dcp-chart";
  figure.append(svg);
  if (key) figure.append(key.list);
  // No axes: text notes only, placed by fractions of the drawing
  const drawn = annotate(el, ctx, figure, {});
  mount(el, ctx, drawn);
}

function drawLabels(g, slices, { radius, inner, theme, labelFont, bottom }) {
  const plan = labelPlan(slices, { radius, inner, bottom });
  const layer = svgEl("g", { class: "dcp-labels", "pointer-events": "none" });
  slices.forEach((slice, i) => {
    const place = plan[i];
    if (place.mode === "none") return;
    const inside = place.mode === "inside";
    if (!inside) {
      const [[x1, y1], [x2, y2]] = place.leader;
      layer.append(svgEl("line", { x1, y1, x2, y2, stroke: theme.muted, "stroke-width": 1 }));
    }
    layer.append(
      svgEl(
        "text",
        {
          x: place.x,
          y: place.y,
          "text-anchor": place.anchor,
          "dominant-baseline": "central",
          fill: inside ? textOn(slice.color, theme) : theme.ink2,
          style: `font: ${labelFont}`,
        },
        slice.label
      )
    );
  });
  g.append(layer);
}

// The total in the donut's hole, with what it is a total of under it. Each
// is left out if it is wider than the hole.
function drawCenter(g, { total, label, inner, sweep, family, theme, fmtCompact, textWidth }) {
  const totalText = fmtCompact(total);
  const totalFont = `600 22px ${family}`;
  const labelFont = `12px ${family}`;
  const half = sweep === "half";
  // Baselines: on a half donut, the label sits on the straight edge
  const [totalY, labelY] = half ? [-22, -6] : [-2, 16];
  // How wide the hole is at a height, less a little room
  const room = (y) => 2 * Math.sqrt(Math.max(0, inner * inner - y * y)) - 12;
  const fits = (text, font, top, bottom) =>
    textWidth(text, font) <= Math.min(room(top), room(bottom));
  if (!fits(totalText, totalFont, totalY - 17, totalY + 4)) return;
  const layer = svgEl("g", { class: "dcp-center", "text-anchor": "middle", "pointer-events": "none" });
  layer.append(svgEl("text", { y: totalY, fill: theme.ink, style: `font: ${totalFont}` }, totalText));
  if (label && fits(label, labelFont, labelY - 10, labelY + 3)) {
    layer.append(svgEl("text", { y: labelY, fill: theme.ink2, style: `font: ${labelFont}` }, label));
  }
  g.append(layer);
}
