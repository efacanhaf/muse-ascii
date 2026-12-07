// The drawn UI must land where the gadget puts it: positions measured on a Waveshare 1.8.
import { hudLayout } from "../../src/muse_ascii/web/hud.js";
const L = hudLayout({ screen_w: 368, screen_h: 448, round: false, talk: ["RIGHT_MID", -10, -124], aux: ["RIGHT_MID", -10, 126] });
const near = (a, b, tol = 2) => Math.abs(a - b) <= tol;
const checks = [
  [near(L.speaker.x, 44) && near(L.speaker.y, 44), "speaker"],
  [near(L.mic.x, 345) && near(L.mic.y, 99), "mic"],
  [near(L.power.x, 344) && near(L.power.y, 349), "power"],
  [near(L.dots.cy, 423), "dots"],
  [near(L.ring.cx, 184) && near(L.ring.r, 177), "ring"],
];
const bad = checks.filter(([ok]) => !ok).map(([, n]) => n);
if (bad.length) { console.error("FAIL", bad.join(", "), JSON.stringify(L)); process.exit(1); }
console.log("hud.js ok");
