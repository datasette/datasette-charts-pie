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

// --- Tooltips -----------------------------------------------------------------

// A tooltip for a region of the chart, `lines` of text with the name first,
// shown at once beside the pointer and styled like the tips on core's Plot
// charts. A native <title> waits a second and never shows on touch, so on
// touch a tap shows the tip and a tap anywhere else hides it. The region
// gets the same text as its aria-label. `highlight` marks the hovered
// region: "outline" strokes it, "shade" tints it (for transparent targets).
export function tooltip(el, ctx, path, lines, { highlight = "outline" } = {}) {
  const text = lines.filter((line) => line !== "" && line !== null && line !== undefined).map(String);
  path.setAttribute("role", "img");
  path.setAttribute("aria-label", text.join(", "));
  const show = (event) => {
    const state = tipState(el, ctx);
    if (state.region !== path) {
      unmark(state);
      state.region = path;
      state.highlight = highlight;
      state.outline = mark(path, ctx.theme, highlight);
      state.tip.replaceChildren(
        ...text.map((line, i) => htmlEl("div", i ? {} : { fontWeight: "600" }, line))
      );
      state.tip.style.display = "block";
    }
    place(state.tip, el, event);
  };
  const hide = () => {
    const state = tips.get(el);
    if (state && state.region === path) hideTip(state);
  };
  path.addEventListener("pointerenter", (event) => event.pointerType !== "touch" && show(event));
  path.addEventListener("pointermove", (event) => event.pointerType !== "touch" && show(event));
  path.addEventListener("pointerleave", (event) => event.pointerType !== "touch" && hide());
  path.addEventListener("pointerdown", (event) => event.pointerType === "touch" && show(event));
  regions.add(path);
}

// Each chart container has one tip, made when first needed. A new drawing
// replaces the container's contents, the old tip with them.
const tips = new WeakMap();
const regions = new WeakSet();

function tipState(el, ctx) {
  let state = tips.get(el);
  if (state && state.tip.isConnected) return state;
  const { theme } = ctx;
  // As core's Plot tips look: the page's surface, a thin border in the
  // chart's text color, square corners, a soft shadow and the chart's 12px
  const tip = htmlEl("div", {
    position: "absolute",
    left: "0",
    top: "0",
    zIndex: "10",
    display: "none",
    pointerEvents: "none",
    boxSizing: "border-box",
    maxWidth: "280px",
    padding: "6px 8px",
    background: theme.surface,
    color: theme.ink,
    border: `1px solid ${theme.ink2}`,
    boxShadow: "0 3px 4px rgba(0, 0, 0, 0.2)",
    font: `12px/1.3 ${fontFamily(el)}`,
    fontVariantNumeric: "tabular-nums",
    whiteSpace: "nowrap",
    overflow: "hidden",
    textOverflow: "ellipsis",
  });
  tip.className = "dcp-tip";
  tip.setAttribute("aria-hidden", "true");
  // The tip is placed within the container, so the container is its frame
  if (getComputedStyle(el).position === "static") el.style.position = "relative";
  el.append(tip);
  state = { tip, region: null };
  tips.set(el, state);
  // A tap outside every region hides the tip; the listener goes with the tip
  const away = (event) => {
    if (!tip.isConnected) return document.removeEventListener("pointerdown", away, true);
    if (event.pointerType === "touch" && !regions.has(event.target)) hideTip(state);
  };
  document.addEventListener("pointerdown", away, true);
  return state;
}

function hideTip(state) {
  unmark(state);
  state.region = null;
  state.tip.style.display = "none";
}

function mark(path, theme, highlight) {
  if (highlight === "shade") {
    path.setAttribute("fill", theme.ink);
    path.setAttribute("fill-opacity", 0.07);
    return null;
  }
  // A copy of the outline, last in the group so that the neighbours do not
  // cover it. Moving the region itself to the end instead would lose its
  // pointerleave in Chrome.
  const outline = svgEl("path", {
    d: path.getAttribute("d"),
    fill: "none",
    stroke: theme.ink2,
    "stroke-width": 1.5,
    "pointer-events": "none",
  });
  path.parentNode.append(outline);
  return outline;
}

function unmark(state) {
  const path = state.region;
  if (!path) return;
  if (state.outline) state.outline.remove();
  state.outline = null;
  if (state.highlight === "shade") {
    path.removeAttribute("fill");
    path.removeAttribute("fill-opacity");
  }
}

// Above the pointer, or below it where there is no room above, and moved
// in from the sides so that it stays inside the container
function place(tip, el, event) {
  const GAP = 12;
  const box = el.getBoundingClientRect();
  const x = event.clientX - box.left - el.clientLeft;
  const y = event.clientY - box.top - el.clientTop;
  const width = tip.offsetWidth;
  const height = tip.offsetHeight;
  const left = Math.max(0, Math.min(x - width / 2, el.clientWidth - width));
  let top = y - GAP - height;
  if (top < 0) top = y + GAP;
  top = Math.max(0, Math.min(top, el.clientHeight - height));
  tip.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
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
