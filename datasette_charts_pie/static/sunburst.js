// Draws sunburst charts from the rows SunburstChart.compile() returns:
// parent, parent_is_other, child, child_is_other, value and, for foreign
// keys, parent_label and child_label. Rows are in order: parents largest
// first, each one's children largest first, "Other" last in both.
import {
  INNER_RING,
  OUTER_RING,
  boxInSector,
  layout,
  nest,
  polar,
  radialLabel,
  shareText,
  sunburstAngles,
  tintAmount,
} from "./arcs.js";
import { fontFamily, htmlEl, legend, message, mix, sliceColors, svgEl, textOn, tooltip } from "./draw.js";

// As on a pie: a wide panel does not get a huge circle
const MAX_RADIUS = 190;
const LABEL_HEIGHT = 12;

export function render(el, ctx) {
  const { d3, theme, meta, helpers } = ctx;
  const { mount, isThumbnail, fmt, categoryName, uniqueNames, seriesColor, textWidth, truncate, annotate } = helpers;
  const thumbnail = isThumbnail(ctx);

  const parents = sunburstAngles(nest(ctx.data));
  if (!parents.length) return message(el, ctx, "Nothing to show");

  const family = fontFamily(el);
  const parentNames = uniqueNames(parents.map((p) => categoryName(p.parent, p.parent_is_other, p.parent_label)));
  const parentColors = sliceColors(
    parents.map((p) => ({ is_other: p.parent_is_other })),
    theme,
    seriesColor
  );
  parents.forEach((parent, i) => {
    parent.name = parentNames[i];
    parent.color = parentColors[i];
    const childNames = uniqueNames(parent.children.map((c) => categoryName(c.child, c.child_is_other, c.child_label)));
    // Children that are not "Other", for ranking their tints
    const ranked = parent.children.filter((c) => !c.child_is_other).length;
    parent.children.forEach((child, j) => {
      child.name = childNames[j];
      child.color = parent.parent_is_other
        ? theme.other
        : mix(parent.color, theme.surface, tintAmount(j, ranked, !!child.child_is_other));
    });
  });

  const key = thumbnail
    ? null
    : legend(
        ctx,
        parents.map((p) => ({ name: p.name, color: p.color, value: fmt(p.value), share: shareText(p.share) })),
        { family, maxNameWidth: Math.min(220, Math.max(120, ctx.width * 0.3)) }
      );
  const box = layout(ctx.width, ctx.height, {
    thumbnail,
    legendWidth: key ? key.width : 0,
    maxRadius: MAX_RADIUS,
  });
  const radius = box.radius;
  const ring1 = { inner: radius * INNER_RING[0], outer: radius * INNER_RING[1] };
  const ring2 = { inner: radius * OUTER_RING[0], outer: radius * OUTER_RING[1] };

  const largest = parents.filter((p) => !p.parent_is_other).sort((a, b) => b.value - a.value)[0] || parents[0];
  const title = meta.title || `${meta.y || "Rows"} by ${meta.x}, then ${meta.series}`;
  const svg = svgEl("svg", {
    width: box.svgWidth,
    height: box.svgHeight,
    viewBox: `0 0 ${box.svgWidth} ${box.svgHeight}`,
    // Its arcs are labelled for screen readers, so it is not one image
    role: thumbnail ? "img" : "figure",
    "aria-label": `${title}. Largest: ${largest.name}, ${shareText(largest.share)}.`,
    "font-size": 12,
    style: `display: block; overflow: visible; flex: none; font-family: inherit; color: ${theme.ink2}`,
  });
  const g = svgEl("g", { transform: `translate(${box.cx},${box.cy})` });
  svg.append(g);

  const wedges = svgEl("g", {
    stroke: theme.surface,
    "stroke-width": thumbnail ? 1 : 2,
    "stroke-linejoin": "round",
  });
  const innerArc = d3.arc().innerRadius(ring1.inner).outerRadius(ring1.outer);
  const outerArc = d3.arc().innerRadius(ring2.inner).outerRadius(ring2.outer);
  for (const parent of parents) {
    const path = svgEl("path", {
      d: innerArc({ startAngle: parent.start, endAngle: parent.end }),
      fill: parent.color,
    });
    if (!thumbnail) tooltip(el, ctx, path, [parent.name, fmt(parent.value), shareText(parent.share)]);
    wedges.append(path);
    for (const child of parent.children) {
      const childPath = svgEl("path", {
        d: outerArc({ startAngle: child.start, endAngle: child.end }),
        fill: child.color,
      });
      if (!thumbnail) {
        // The inner "Other" has no breakdown, so its outer arc is just "Other"
        const lines = parent.parent_is_other
          ? [parent.name, fmt(child.value), shareText(child.share)]
          : [
              `${parent.name}: ${child.name}`,
              fmt(child.value),
              `${shareText(child.share)} of the whole`,
              `${shareText(child.shareOfParent)} of ${parent.name}`,
            ];
        tooltip(el, ctx, childPath, lines);
      }
      wedges.append(childPath);
    }
  }
  g.append(wedges);

  if (!thumbnail) drawLabels(g, parents, { ring1, ring2, theme, family, textWidth, truncate });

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

// Shares on the inner ring, where they fit across the slice, and the
// children's names along the radius of the outer ring, where the arc is
// long enough. Names that do not fit are shortened, down to a few letters.
function drawLabels(g, parents, { ring1, ring2, theme, family, textWidth, truncate }) {
  const shareFont = `500 12px ${family}`;
  const nameFont = `11px ${family}`;
  const layer = svgEl("g", { class: "dcp-labels", "pointer-events": "none", "dominant-baseline": "central" });
  const text = (attrs, value, font, fill) =>
    layer.append(svgEl("text", { ...attrs, "text-anchor": "middle", fill, style: `font: ${font}` }, value));
  const room = ring2.outer - ring2.inner - 8;
  for (const parent of parents) {
    const share = shareText(parent.share);
    const width = Math.ceil(textWidth(share, shareFont)) + 2;
    const at = polar((parent.start + parent.end) / 2, (ring1.inner + ring1.outer) / 2);
    if (boxInSector(at, width, LABEL_HEIGHT + 2, { start: parent.start, end: parent.end, ...ring1 })) {
      text({ x: at[0], y: at[1] }, share, shareFont, textOn(parent.color, theme));
    }
    // The inner "Other" has one plain arc outside it, which needs no name
    if (parent.parent_is_other) continue;
    for (const child of parent.children) {
      let name = child.name;
      for (let max = name.length; max >= 4 && textWidth(name, nameFont) > room; max--) {
        name = truncate(child.name, max);
      }
      const width = Math.ceil(textWidth(name, nameFont));
      const place = radialLabel(child, { ...ring2, width, height: LABEL_HEIGHT });
      if (!place) continue;
      text(
        { x: place.x, y: place.y, transform: `rotate(${place.rotate} ${place.x} ${place.y})` },
        name,
        nameFont,
        textOn(child.color, theme)
      );
    }
  }
  g.append(layer);
}
