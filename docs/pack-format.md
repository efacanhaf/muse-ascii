# ASCII avatar pack, format v1

The pack is the only thing `muse-ascii` writes to a gadget. The companion firmware
(`muse-ascii-firmware`) maps it from the `ota_1` app partition and draws it; nothing else on
the gadget changes. Both sides must agree on this document. A change to it bumps the version,
and the firmware refuses a version it doesn't know.

All integers are little endian. Every offset counts from the start of the pack, and every
section starts on a 4-byte boundary.

## Header (12 bytes)

| Offset | Type | Value |
|---|---|---|
| 0 | char[4] | `ASCP` |
| 4 | u16 | version, `1` |
| 6 | u16 | canvas: the square, in pixels, the cells were laid out in |
| 8 | u16 | number of levels |
| 10 | u16 | 0 |

## Level table (36 bytes per level, right after the header)

A level is one cell size.

| Offset | Type | Value |
|---|---|---|
| 0 | u16 | cell size, pixels |
| 2 | u16 | columns |
| 4 | u16 | rows |
| 6 | u16 | glyph count |
| 8 | u32 | offset of the glyph masks |
| 12 | clip | idle clip |
| 24 | clip | working clip (the idle clip's entry repeated when a level has none) |

A clip entry (12 bytes):

| Offset | Type | Value |
|---|---|---|
| 0 | u16 | frame count |
| 2 | u16 | frames per second; bit 15 set = play forward then back (ping-pong) |
| 4 | u32 | offset of the frame offsets |
| 8 | u32 | offset of the cell data |

## Glyph masks

`glyph count × cell × cell` bytes of alpha (0–255), row by row, darkest glyph first. At most 15
glyphs (the cell code keeps glyph + 1 in 4 bits). The glyphs are whatever the style drew:
the renderer doesn't know styles, so a new style needs no firmware change.

## Frame offsets

`frame count + 1` u32 values: where each frame starts in the cell data, in u16 units; the last
one is the data's length.

## Cell data

u16 words, `columns × rows` cells per frame, row by row, run-length coded:

- `0x0NNN` (top nibble 0): `NNN` empty cells (1–4095). Empty cells show the background.
- anything else: one cell. Top nibble = glyph index + 1; low 12 bits = colour as RGB444,
  already saturated. The renderer scales the colour by its brightness and blends it with the
  glyph's alpha.

The cells are centred in the canvas; the renderer scales the canvas to the avatar's size on
screen, and when it shows the avatar smaller than the canvas it draws whole glyphs at the
smaller size instead of sampling them.

## Which clip plays

The idle clip in every state but THINKING, which plays the working clip.
