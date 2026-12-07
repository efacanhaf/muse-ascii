// node tests/js/pack.test.mjs FIXTURE.bin EXPECTED.json
// Checks that the dashboard's decoder reads the pack Python built exactly as Python does.
import { readFileSync } from "node:fs";
import { parsePack, decodeFrame, frameAt, drawCells } from "../../src/muse_ascii/web/pack.js";

const [bin, expectedPath] = process.argv.slice(2);
const buf = readFileSync(bin);
const pack = parsePack(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
const expected = JSON.parse(readFileSync(expectedPath, "utf8"));

let failures = 0;
const check = (ok, what) => { if (!ok) { failures++; console.error("FAIL", what); } };

check(pack.canvas === expected.canvas, "canvas");
check(pack.levels.length === expected.levels.length, "level count");
expected.levels.forEach((lv, li) => {
  const L = pack.levels[li];
  check(L.cell === lv.cell && L.cols === lv.cols && L.rows === lv.rows, `level ${li} grid`);
  lv.clips.forEach((clip, ci) => {
    const C = L.clips[ci];
    check(C.count === clip.count && C.fps === clip.fps && C.pingpong === clip.pingpong, `clip ${li}/${ci} header`);
    clip.frames.forEach((frame, fi) => {
      const got = Array.from(decodeFrame(L, ci, fi));
      check(got.length === frame.length && got.every((v, i) => v === frame[i]), `frame ${li}/${ci}/${fi}`);
    });
  });
});
// ping-pong order: 0 1 2 1 0 1 ...
const pp = { count: 3, fps: 1, pingpong: true };
check([0, 1, 2, 3, 4, 5].map((t) => frameAt(pp, t)).join() === "0,1,2,1,0,1", "ping-pong order");
// drawing doesn't throw and lights pixels
const L = pack.levels[0];
const img = { data: new Uint8ClampedArray(pack.canvas * pack.canvas * 4) };
drawCells(L, decodeFrame(L, 0, 0), pack.canvas, img, 1);
check(img.data.some((v, i) => i % 4 !== 3 && v > 0), "drawn pixels");
check(img.data[3] === 0, "empty corner is transparent");

if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
console.log("pack.js ok");
