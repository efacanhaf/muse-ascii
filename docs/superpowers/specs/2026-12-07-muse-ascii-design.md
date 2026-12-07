# muse-ascii — design

Date: 2026-12-07. Status: approved.

## Goal

An open-source (Apache-2.0) tool that puts a person's own Muse avatar on their Muse Gadget as
colour ASCII art in the PASSTHRU ASCII style, with no AI in the loop:

1. find the gadget on USB;
2. export the avatar's clips from it (the gadget downloads them from the paired Muse);
3. convert them to ASCII cells for the gadget's avatar size, at a chosen cell size and frame
   rate;
4. preview them in a local web dashboard exactly as the gadget will draw them;
5. write only the pack to the gadget (firmware, pairing and Wi-Fi untouched).

Works for any board the companion firmware supports; the dashboard previews any board in the
catalog, connected or not.

## Two repositories

| Repo | What | Depends on |
|---|---|---|
| `muse-ascii` (this) | Python package `muse_ascii`: CLI + dashboard (FastAPI + one HTML page), pack format spec, board catalog | the gadget's USB console protocol and esptool; never the SDK's source |
| `muse-ascii-firmware` | Muse Gadget SDK as a pinned submodule, the ASCII renderer (`avatar/muse_pixel.c`), an sdkconfig fragment (export on, memory settings), the optional ring patch, CI that publishes firmware per board in Releases | the SDK |

The contract between them is the pack format (`docs/pack-format.md`, versioned) and the
console commands. An SDK update touches only the firmware repo.

## Pack format (v1)

Little-endian, every offset from the pack start, 4-byte aligned. Written to the `ota_1`
partition, which the renderer maps from flash.

- header (12 B): `"ASCP"`, u16 version = 1, u16 canvas (px, square), u16 level count, u16 0
- level table (36 B each): u16 cell, cols, rows, glyph count; u32 glyph offset;
  2 clips (idle, working) × { u16 frame count, u16 fps (bit 15: ping-pong), u32 frame-offsets
  offset, u32 data offset }
- glyphs: u8 alpha [glyphs][cell × cell], darkest glyph first
- frame offsets: u32 [count + 1], in u16 units from the data offset
- data: u16 cells, run-length coded. `0x0NNN` = NNN empty cells; otherwise
  `glyph+1 (4 bits) | RGB444`.

A clip a level doesn't have points at the idle clip. The renderer shows idle in every mode but
THINKING (working). Cells outside the board's avatar mask (the ring's circle on round layouts)
are empty.

## Components (`src/muse_ascii/`)

| Module | Job |
|---|---|
| `pack.py` | build and parse packs; RLE encode/decode |
| `convert.py` | clip frames → cells: crop (head to top, clip bottom to bottom), backdrop matte, normalised colour blur at cell centres, brightness → glyph, Colorize saturation 1.64; glyph masks drawn procedurally (dot, bar, plus, hollow square, filled square) |
| `clips.py` | read MP4s (imageio-ffmpeg), resample to fps |
| `boards.py` + `boards.json` | catalog: id, name, screen w/h, round, avatar canvas px, mask (circle/square), flash size; `verified` flag |
| `partitions.py` | parse an ESP-IDF partition table (finds `ota_1` on any board) |
| `device.py` | find gadgets (Espressif USB VID 0x303A, then `>status`), console line I/O, busy-port errors |
| `export.py` | the clip export protocol (`>avatar.source=personal`, `>avatar.refresh`, wait "Up to date", `>avatar.assets`, `>avatar.asset=i,off`, base64 chunks with CRC32, restore source); cache by avatar revision |
| `flash.py` | esptool: read the partition table, write the pack to `ota_1` with verify, reset (default-reset → watchdog-reset fallback) |
| `jobs.py` | background jobs with progress for the dashboard |
| `server.py` | FastAPI: `/api/boards`, `/api/device`, `/api/avatars`, `/api/export`, `/api/packs` (build), `/api/packs/{id}.bin`, `/api/flash`, `/api/jobs/{id}` |
| `web/` | `index.html`, `app.js`, `pack.js` (decoder, same as the renderer), `style.css` |
| `cli.py` | `muse-ascii devices | export | build | flash | sync | serve` |

## Data

Everything per user lives in a cache directory (`%LOCALAPPDATA%/muse-ascii` /
`~/.cache/muse-ascii`): exported clips per avatar revision, built packs keyed by a hash of their
parameters. Nothing personal is ever in the repo.

## Errors

Busy port → names the process hint and what to do. Firmware without export → says to install
the companion firmware. Not paired / offline → says so. Pack over the partition → refuses
before writing. A write counts only after esptool's "Hash of data verified".

## Testing

pytest: pack round trip, RLE, partition parser, catalog schema, converter on a synthetic clip,
device + export against a fake serial port, server API with a fake device. Node: `pack.js`
decodes the same fixture pack to the same cells as Python. Hardware check on the Waveshare S3
AMOLED 1.8.

## Out of scope (v1)

Building firmware locally; editing the avatar; audio; boards without an `ota_1` of 4 MB or
whatever the pack needs (the dashboard says the pack doesn't fit).
