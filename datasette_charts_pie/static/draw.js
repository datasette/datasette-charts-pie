// Drawing shared by this plugin's renderers: SVG elements, the legend, text
// colors and the message shown in place of a chart that cannot be drawn.

const SVG = "http://www.w3.org/2000/svg";

// An SVG element. Text goes in as a text node, never as markup.
export function svgEl(tag, attrs = {}, text) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== null && value !== undefined && value !== false) el.setAttribute(key, value);
  }
  if (text !== undefined) el.textContent = String(text);
  return el;
}

// An HTML element, with inline styles from an object
export function htmlEl(tag, style = {}, text) {
  const el = document.createElement(tag);
  Object.assign(el.style, style);
  if (text !== undefined) el.textContent = String(text);
  return el;
}

// A native tooltip: one line for each item
export function tooltip(parent, lines) {
  parent.append(svgEl("title", {}, lines.filter((line) => line !== "" && line !== null).join("\n")));
}

// --- Colors -------------------------------------------------------------------

export function parseColor(value) {
  const text = String(value || "").trim();
  let match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text);
  if (match) {
    let hex = match[1];
    if (hex.length === 3) hex = [...hex].map((c) => c + c).join("");
    return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
  }
  match = /rgba?\(([^)]+)\)/.exec(text);
  if (match) return match[1].split(/[,\s/]+/).filter(Boolean).slice(0, 3).map(Number);
  return null;
}

// WCAG relative luminance, from 0 for black to 1 for white
export function luminance(color) {
  const rgb = parseColor(color);
  if (!rgb) return 0;
  const [r, g, b] = rgb.map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a, b) {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

// The text color for a label written on a fill: white, or whichever of the
// theme's ink and surface contrasts more with it, so that it reads on
// every slice color in light and dark themes
export function textOn(fill, theme) {
  const choices = ["#ffffff", theme.ink, theme.surface];
  return choices.reduce((best, color) => (contrast(fill, color) > contrast(fill, best) ? color : best));
}

// A color mixed `amount` of the way from `a` to `b`, as rgb(): for tints
// of a series color that fade toward the background
export function mix(a, b, amount) {
  const from = parseColor(a);
  const to = parseColor(b);
  if (!from || !to) return a;
  const [r, g, bl] = from.map((c, i) => Math.round(c + (to[i] - c) * amount));
  return `rgb(${r}, ${g}, ${bl})`;
}

// A color for each row: the series colors in order, "Other" in gray. The
// color follows a slice's place in the chart, as on core's stacked bars.
export function sliceColors(rows, theme, seriesColor) {
  let slot = 0;
  return rows.map((row) => (row.is_other ? theme.other : seriesColor(theme, slot++)));
}

// --- Text ---------------------------------------------------------------------

export function fontFamily(el) {
  return getComputedStyle(el).fontFamily || "system-ui, sans-serif";
}

// --- The legend ---------------------------------------------------------------

// An HTML list: a swatch, the name, the value and the share for each item,
// so the chart reads without hovering or telling the colors apart.
// `items` are [{name, color, value, share}], already formatted.
export function legend(ctx, items, { family, maxNameWidth = 200 } = {}) {
  const { theme, helpers } = ctx;
  const font = `13px ${family}`;
  const measure = (text) => Math.ceil(helpers.textWidth(text, font));
  const valueWidth = Math.max(0, ...items.map((item) => measure(item.value)));
  const shareWidth = Math.max(0, ...items.map((item) => measure(item.share)));
  const nameWidth = Math.min(maxNameWidth, Math.max(0, ...items.map((item) => measure(item.name))));
  const list = htmlEl("ul", {
    listStyle: "none",
    margin: "0",
    padding: "0",
    fontSize: "13px",
    lineHeight: "1.35",
    color: theme.ink2,
  });
  list.className = "dcp-legend";
  for (const item of items) {
    const row = htmlEl("li", { display: "flex", alignItems: "baseline", gap: "8px", padding: "2px 0" });
    const swatch = htmlEl("span", {
      flex: "none",
      width: "12px",
      height: "12px",
      borderRadius: "2px",
      background: item.color,
      alignSelf: "center",
    });
    swatch.setAttribute("aria-hidden", "true");
    const name = htmlEl(
      "span",
      {
        flex: "1 1 auto",
        minWidth: "0",
        // The name's own width, measured, with a little to spare
        width: `${nameWidth + 4}px`,
        maxWidth: `${maxNameWidth}px`,
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: "nowrap",
        color: theme.ink,
      },
      item.name
    );
    name.title = item.name;
    const value = htmlEl(
      "span",
      { flex: "none", minWidth: `${valueWidth}px`, textAlign: "right", fontVariantNumeric: "tabular-nums", marginLeft: "4px" },
      item.value
    );
    const share = htmlEl(
      "span",
      { flex: "none", minWidth: `${shareWidth}px`, textAlign: "right", fontVariantNumeric: "tabular-nums" },
      item.share
    );
    row.append(swatch, name, value, share);
    list.append(row);
  }
  // How wide it is with its longest name: for laying out the chart beside it
  const width = 12 + 8 + nameWidth + 4 + 8 + 4 + valueWidth + 8 + shareWidth + 2;
  return { list, width };
}

// --- Messages -----------------------------------------------------------------

// A chart that cannot be drawn is a message, at the chart's height, so the
// panel does not jump when it is drawn
export function message(el, ctx, text) {
  const { theme, helpers } = ctx;
  const thumbnail = helpers.isThumbnail(ctx);
  const p = htmlEl(
    "p",
    {
      margin: "0",
      boxSizing: "border-box",
      width: `${ctx.width}px`,
      minHeight: `${ctx.height}px`,
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      textAlign: "center",
      padding: thumbnail ? "6px" : "24px",
      fontSize: thumbnail ? "11px" : "14px",
      color: theme.ink2,
    },
    text
  );
  p.className = "dcp-message";
  helpers.mount(el, ctx, p);
  return p;
}
