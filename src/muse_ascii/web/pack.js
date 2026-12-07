// Decodes an ASCII avatar pack (docs/pack-format.md) and draws frames exactly as the gadget's
// renderer does. Shared by the dashboard and the node test (tests/js/pack.test.mjs).

export const IDLE = 0, WORKING = 1;

export function parsePack(buffer) {
  const dv = new DataView(buffer);
  const magic = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3));
  if (magic !== "ASCP") throw new Error("not an ASCII avatar pack");
  const version = dv.getUint16(4, true);
  if (version !== 1) throw new Error(`pack version ${version}, this reads 1`);
  const canvas = dv.getUint16(6, true);
  const n = dv.getUint16(8, true);
  const levels = [];
  for (let i = 0; i < n; i++) {
    const t = 12 + 36 * i;
    const cell = dv.getUint16(t, true), cols = dv.getUint16(t + 2, true), rows = dv.getUint16(t + 4, true);
    const nglyphs = dv.getUint16(t + 6, true), goff = dv.getUint32(t + 8, true);
    const glyphs = new Uint8Array(buffer, goff, nglyphs * cell * cell);
    const clips = [];
    for (let c = 0; c < 2; c++) {
      const e = t + 12 + 12 * c;
      const count = dv.getUint16(e, true), fpsRaw = dv.getUint16(e + 2, true);
      const oo = dv.getUint32(e + 4, true), dd = dv.getUint32(e + 8, true);
      const offsets = new Uint32Array(buffer.slice(oo, oo + 4 * (count + 1)));
      const data = new Uint16Array(buffer.slice(dd, dd + 2 * offsets[count]));
      clips.push({ count, fps: fpsRaw & 0x7fff, pingpong: !!(fpsRaw & 0x8000), offsets, data });
    }
    levels.push({ cell, cols, rows, nglyphs, glyphs, clips });
  }
  return { canvas, levels, size: buffer.byteLength };
}

export function decodeFrame(level, clip, frame, out) {
  const c = level.clips[clip];
  const n = level.cols * level.rows;
  const cells = out || new Uint16Array(n);
  cells.fill(0);
  let i = 0;
  for (let p = c.offsets[frame]; p < c.offsets[frame + 1] && i < n; p++) {
    const v = c.data[p];
    if (v >> 12 === 0) i += v & 0xfff;
    else cells[i++] = v;
  }
  return cells;
}

// The frame a clip shows `t` seconds in (ping-pong clips play forward then back).
export function frameAt(clip, t) {
  let f = Math.floor(t * clip.fps);
  if (clip.pingpong && clip.count > 1) {
    const period = 2 * clip.count - 2;
    f %= period;
    if (f >= clip.count) f = period - f;
  } else {
    f %= clip.count;
  }
  return f;
}

// Draws one frame into an RGBA ImageData of size canvas x canvas (the renderer's blend:
// colour from RGB444 x17 x brightness, times the glyph's alpha over black).
export function drawCells(level, cells, canvas, image, brightness = 1) {
  const px = image.data;
  px.fill(0);   // empty cells stay transparent: the ring behind them shows, as on the gadget
  const { cell, cols, rows, glyphs } = level;
  const area = cell * cell;
  const off = Math.floor((canvas - cols * cell) / 2);
  const k = brightness * 17;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const v = cells[r * cols + c];
      const g = v >> 12;
      if (!g) continue;
      const R = Math.min(255, ((v >> 8) & 15) * k), G = Math.min(255, ((v >> 4) & 15) * k), B = Math.min(255, (v & 15) * k);
      const gbase = (g - 1) * area;
      for (let y = 0; y < cell; y++) {
        let o = ((off + r * cell + y) * canvas + off + c * cell) * 4;
        for (let x = 0; x < cell; x++, o += 4) {
          const a = glyphs[gbase + y * cell + x] / 255;
          px[o] = R * a; px[o + 1] = G * a; px[o + 2] = B * a; px[o + 3] = a > 0 ? 255 : 0;
        }
      }
    }
  }
  return image;
}
