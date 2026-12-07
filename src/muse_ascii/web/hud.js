// The Muse UI around the avatar, drawn with the SDK's own placement rules and colours
// (components/muse/muse_ui.c and muse_home.c, the Wi-Fi layout with the progress ring), so the
// previews show what covers the avatar. The mic and power icons sit where each board's file puts
// them (boards.json talk/aux, from the board's talk_hint/aux_hint).

const C = {
  ring: "#140f22",       // COLOR_RING_BG
  button: "#1d1733",     // COLOR_METER_OFF: the speaker button
  dim: "#8b84a8",        // COLOR_DIM: status line, icons
  accent: "#a77dff",     // COLOR_ACCENT: the mic once paired, idle
  state: "#ffffff",      // the state label ("Ready")
  dotOn: "#ffffff",      // COLOR_DOT_ON
  dotOff: "#464646",     // COLOR_DOT_OFF
};
const SPEAKER_PX = 64, SPEAKER_GROW_PX = 8;
const MIC_PX = 26, POWER_PX = 28;

// LVGL's lv_obj_align: the object's top-left for an align, offset and size.
function align(a, x, y, ow, oh, w, h) {
  const X = { LEFT: 0, MID: (w - ow) / 2, RIGHT: w - ow };
  const Y = { TOP: 0, MID: (h - oh) / 2, BOTTOM: h - oh };
  const [vy, hx] = a === "CENTER" ? ["MID", "MID"] : a === "LEFT_MID" ? ["MID", "LEFT"] : a === "RIGHT_MID" ? ["MID", "RIGHT"]
    : a.split("_");
  return { x: X[hx] + x, y: Y[vy] + y };
}

export function hudLayout(board) {
  const { screen_w: w, screen_h: h, round } = board;
  let dy = (h - 466) >> 1;                         // s_dy
  if (round && dy < 0) dy = 0;
  const ringD = Math.min(w, h) - 8;                // the ring's arc: diameter min - 8, 6 px wide
  const ringIn = Math.floor(Math.min(w, h) / 2) - 10;
  const k = Math.min(w, h) / 466;                  // muse_home_geom's scale
  const spkR = (SPEAKER_PX + SPEAKER_GROW_PX) / 2;
  let sx = -w / 2 + 8 + spkR, sy = -h / 2 + 8 + spkR;   // build_answer()
  if (round) {
    sy = Math.trunc(-ringIn * 5 / 8);
    const d = ringIn - spkR - 4;
    sx = -Math.trunc(Math.sqrt(d * d - sy * sy));
  }
  const icon = (hint, size) => {
    if (!hint) return null;
    const p = align(hint[0], hint[1], hint[2], size, size, w, h);
    return { x: p.x + size / 2, y: p.y + size / 2, size };
  };
  return {
    ring: { cx: w / 2, cy: h / 2, r: ringD / 2 - 3, width: 6 },
    status: { y: 20 + dy + 7 },                    // the status row's top, centre of 14 px icons
    state: { y: 40 + dy + 12 },                    // "Ready", montserrat 20
    speaker: { x: w / 2 + sx, y: h / 2 + sy, r: SPEAKER_PX / 2 },
    mic: icon(board.talk, MIC_PX),
    power: icon(board.aux, POWER_PX),
    dots: { cy: h - Math.round(31.5 * k), d: Math.max(4, Math.round(8 * k)), pitch: Math.max(10, Math.round(20 * k)), n: 2 },
  };
}

const NS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
}

function speakerIcon(g, x, y, s, colour) {
  const u = s / 24;
  el("path", { d: `M${x - 9 * u} ${y - 4 * u}h${5 * u}l${6 * u} ${-5 * u}v${18 * u}l${-6 * u} ${-5 * u}h${-5 * u}z`, fill: colour }, g);
  for (const r of [6, 10]) {
    el("path", { d: `M${x + (2 + r * 0.55) * u} ${y - r * 0.8 * u}a${r * u} ${r * u} 0 0 1 0 ${r * 1.6 * u}`,
      fill: "none", stroke: colour, "stroke-width": 2 * u, "stroke-linecap": "round" }, g);
  }
}

function micIcon(g, x, y, s, colour) {
  const u = s / 24;
  el("rect", { x: x - 4 * u, y: y - 11 * u, width: 8 * u, height: 14 * u, rx: 4 * u, fill: colour }, g);
  el("path", { d: `M${x - 8 * u} ${y - 1 * u}a${8 * u} ${8 * u} 0 0 0 ${16 * u} 0`, fill: "none", stroke: colour, "stroke-width": 2 * u }, g);
  el("path", { d: `M${x} ${y + 7 * u}v${4 * u}M${x - 5 * u} ${y + 11 * u}h${10 * u}`, stroke: colour, "stroke-width": 2 * u, "stroke-linecap": "round" }, g);
}

function powerIcon(g, x, y, s, colour) {
  const u = s / 28, r = 11 * u;
  el("path", { d: `M${x - r * 0.7} ${y - r * 0.7}a${r} ${r} 0 1 0 ${r * 1.4} 0`, fill: "none", stroke: colour,
    "stroke-width": 3 * u, "stroke-linecap": "round" }, g);
  el("path", { d: `M${x} ${y - 13 * u}v${12 * u}`, stroke: colour, "stroke-width": 3 * u, "stroke-linecap": "round" }, g);
}

function wifiIcon(g, x, y, s, colour) {
  const u = s / 14;
  for (const r of [3, 6, 9]) {
    el("path", { d: `M${x - r * 0.75 * u} ${y - r * 0.4 * u}a${r * u} ${r * u} 0 0 1 ${r * 1.5 * u} 0`,
      fill: "none", stroke: colour, "stroke-width": 1.8 * u, "stroke-linecap": "round" }, g);
  }
  el("circle", { cx: x, cy: y + 3 * u, r: 1.4 * u, fill: colour }, g);
}

// An SVG the size of the screen; scale it with CSS.
export function hudSvg(board, power = "USB power", state = "Ready") {
  const { screen_w: w, screen_h: h } = board;
  const L = hudLayout(board);
  const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, width: w, height: h, class: "hud" });
  el("circle", { cx: L.ring.cx, cy: L.ring.cy, r: L.ring.r, fill: "none", stroke: C.ring, "stroke-width": L.ring.width }, svg);
  // Status row, centred: wifi icon, 8 px, then the power text (unscii 8: 8 px a glyph).
  const textW = power.length * 8, rowW = 14 + 8 + textW, x0 = w / 2 - rowW / 2;
  wifiIcon(svg, x0 + 7, L.status.y, 14, C.dim);
  const t = el("text", { x: x0 + 22, y: L.status.y + 4, fill: C.dim, "font-size": 10, "font-family": "ui-monospace, monospace",
    textLength: textW, lengthAdjust: "spacingAndGlyphs" }, svg);
  t.textContent = power;
  const s = el("text", { x: w / 2, y: L.state.y + 7, fill: C.state, "font-size": 20, "text-anchor": "middle",
    "font-family": "Montserrat, system-ui, sans-serif" }, svg);
  s.textContent = state;
  el("circle", { cx: L.speaker.x, cy: L.speaker.y, r: L.speaker.r, fill: C.button }, svg);
  speakerIcon(svg, L.speaker.x, L.speaker.y, 26, C.dim);
  if (L.mic) micIcon(svg, L.mic.x, L.mic.y, L.mic.size, C.accent);
  if (L.power) powerIcon(svg, L.power.x, L.power.y, L.power.size, C.dim);
  for (let i = 0; i < L.dots.n; i++) {
    const dx = Math.round((i - (L.dots.n - 1) / 2) * L.dots.pitch);
    el("circle", { cx: w / 2 + dx, cy: L.dots.cy, r: L.dots.d / 2, fill: i === 0 ? C.dotOn : C.dotOff }, svg);
  }
  return svg;
}
