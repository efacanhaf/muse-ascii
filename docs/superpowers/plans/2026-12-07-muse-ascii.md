# muse-ascii Implementation Plan

> Executed inline (executing-plans), task by task, tests first. Steps use checkboxes.

**Goal:** CLI + local dashboard that exports a Muse avatar from the gadget, converts it to
PASSTHRU-style colour ASCII packs, previews them identically to the gadget and flashes only
the pack; plus a clean public firmware repo with the renderer and CI releases.

**Architecture:** Python package `muse_ascii` (src layout) with one module per job (see the
spec); FastAPI serves a static page whose `pack.js` decodes the same binary the firmware maps.
The firmware repo is separate and pins the SDK.

**Tech Stack:** Python ≥ 3.10, numpy, scipy, pillow, imageio + imageio-ffmpeg, pyserial,
esptool ≥ 5, FastAPI + uvicorn, pytest; vanilla JS (no build step); node for the JS test.

## Global Constraints

- License Apache-2.0 in both repos; README in English; "not affiliated with Meta; Muse is
  their trademark".
- No avatar data, tokens, ports or personal paths in either repo.
- Pack format v1 exactly as `docs/pack-format.md` (must match the renderer).
- The tool never imports or reads the SDK's source.
- Flash writes count only after "Hash of data verified".

---

### Task 1: Package skeleton + pack format
**Files:** `pyproject.toml`, `LICENSE`, `.gitignore`, `src/muse_ascii/__init__.py`,
`src/muse_ascii/pack.py`, `docs/pack-format.md`, `tests/test_pack.py`
**Produces:** `rle_encode(cells: np.ndarray[uint16]) -> list[int]`,
`rle_decode(words, n) -> np.ndarray`, `Level`, `Clip`, `build_pack(canvas, levels) -> bytes`,
`parse_pack(data: bytes) -> Pack`, `decode_frame(pack, level, clip, frame) -> np.ndarray`.
- [ ] tests: RLE round trip incl. runs > 0xfff; pack build/parse round trip; ping-pong bit;
      idle-only level aliasing; alignment; size check against a capacity.
- [ ] implement; run; commit.

### Task 2: Converter
**Files:** `src/muse_ascii/glyphs.py`, `convert.py`, `clips.py`, `tests/test_convert.py`
**Produces:** `glyph_sheet(cell) -> np.ndarray[n, cell, cell] float`,
`frame_cells(frame_rgb, canvas, cell, mask, gain=1.15) -> np.ndarray[uint16 rows×cols]`,
`crop_square(frames) -> frames`, `load_clip(path, fps, limit=0) -> (frames, fps)`.
- [ ] tests on a synthetic clip (white backdrop + coloured disc): backdrop empty, disc lit,
      colours quantised, mask applied, glyph index rises with brightness.
- [ ] port from muse/tools/ascii (matte, normalised blur, saturation) without eye processing.

### Task 3: Board catalog + partition table
**Files:** `src/muse_ascii/boards.json`, `boards.py`, `partitions.py`, tests.
**Produces:** `load_boards() -> list[Board]`, `Board(id,name,screen_w,screen_h,round,canvas,
mask,verified)`, `parse_partitions(blob) -> list[Partition]`, `find(parts, 'ota_1')`.
- [ ] catalog: s3-18 verified (368×448, canvas 348, circle); others from the SDK's board list
      marked unverified with canvas = min(w,h) − 20 under the ring patch.
- [ ] partition parser tested on a table built in the test (0x50AA entries, MD5 row, 0xFF end).

### Task 4: Device + export + flash
**Files:** `device.py`, `export.py`, `flash.py`, `tests/fake_serial.py`, tests.
**Produces:** `find_devices() -> list[DeviceInfo]`, `Console(port)` with `command(cmd, prefix,
timeout)`, `status()`; `export_clips(console, dest, progress) -> Manifest`;
`read_partitions(port)`, `flash_pack(port, pack_path, progress)`.
- [ ] fake serial replays the board's answers; test export chunking, CRC retry, source restore.
- [ ] esptool via `python -m esptool` subprocess (same quirks as muse-gadget's scripts).

### Task 5: Jobs + server + CLI
**Files:** `jobs.py`, `server.py`, `cli.py`, tests with FastAPI TestClient and a fake device.
- [ ] endpoints per spec; packs cached by params hash; jobs report progress text + percent.
- [ ] CLI: `devices`, `export`, `build`, `flash`, `sync` (export → build → flash), `serve`.

### Task 6: Dashboard
**Files:** `src/muse_ascii/web/index.html`, `app.js`, `pack.js`, `style.css`,
`tests/js/pack.test.mjs`
- [ ] board picker with frame outline; cell sizes 1–6 side by side, animated at the pack fps;
      clip toggle; device panel (port, board, status); export/build/flash buttons with progress.
- [ ] node test: pack.js decodes the Python fixture identically.

### Task 7: Firmware repo
**Files (new repo `muse-ascii-firmware`):** `upstream/` submodule, `avatar/muse_pixel.c`,
`config/sdkconfig.fragment`, `patches/0001-avatar-fills-ring.patch`, `.github/workflows/
release.yml`, `README.md`, `LICENSE`.
- [ ] CI: build matrix (start: s3-18), artifacts zipped with flash_args, release on tag.

### Task 8: End-to-end on the Waveshare S3 AMOLED 1.8
- [ ] flash firmware from the new repo's CI (export enabled); `muse-ascii sync` exports, builds
      3 px, flashes; dashboard shows the same frames.
