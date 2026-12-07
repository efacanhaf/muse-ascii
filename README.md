# muse-ascii

Your Muse avatar as colour ASCII art on a Muse Gadget, in the style of PASSTHRU ASCII:
dots, bars, plusses and squares tinted with the avatar's own colours, animated from the
avatar's own clips.

- **Export** the avatar's clips from the gadget (it downloads them from your paired Muse).
- **Convert** them to ASCII cells for your board's screen, at the cell size and frame rate
  you pick.
- **Preview** every option side by side in a local dashboard, drawn exactly as the gadget
  draws it.
- **Flash** only the result: firmware, pairing and Wi-Fi stay as they are.

No AI in the loop and no cloud: everything runs on your computer and your gadget.

![A Muse avatar and its ASCII version on the gadget](docs/images/hero.webp)

## Preview

The dashboard: your gadget's setup on the left, every cell size side by side, animated and
drawn exactly as the gadget will, with the gadget's own buttons and ring over it.

![The muse-ascii dashboard](docs/images/dashboard.jpg)

Cell sizes, from chunky to fine:

![Cell sizes 6 to 2 px](docs/images/sizes.png)

Styles and colours:

![Styles: passthru, classic, blocks, halftone, binary; colours: original, matrix, amber](docs/images/styles.png)

No gadget yet? `muse-ascii serve` opens with a demo avatar, so you can try every look first.
The pictures here are made from it (`python docs/make_images.py`).

> Independent community project. Not affiliated with or endorsed by Meta. "Muse" is a
> trademark of its owner.

## You need

- A Muse Gadget board with PSRAM, 16 MB of flash and a screen (see the catalog:
  `muse-ascii boards`), paired with Muse.
- The [muse-ascii firmware](https://github.com/efacanhaf/muse-ascii-firmware) on it: the Muse
  Gadget SDK with the ASCII renderer and clip export turned on. Download your board's build
  from its Releases.
- Python 3.10+.

## Install

```sh
pip install git+https://github.com/efacanhaf/muse-ascii
```

or from a clone: `pip install -e .`

## A new board

The dashboard walks through it (Gadget panel), or from the command line:

```sh
muse-ascii status                                  # what's missing: firmware, pairing, Muse
muse-ascii identify --port COM5                    # the chip: ESP32-S3? 16 MB flash? PSRAM?
muse-ascii install --port COM5 --board s3-18 --erase
muse-ascii token                                   # your SDK token, asked without echo
```

`install` downloads the board's firmware from the
[muse-ascii-firmware Releases](https://github.com/efacanhaf/muse-ascii-firmware/releases) and
writes it. `--erase` wipes the whole flash first: needed when the board ran other firmware, and
it loses that firmware, pairing and Wi-Fi — back it up first (`esptool read-flash 0 ALL
backup.bin`) if you might want it back. Then pair the gadget in the Muse app (it shows up as
`MuseGadget-XXXXXX`; press BOOT when it asks to confirm), and export.

## Use

```sh
muse-ascii serve            # the dashboard, http://127.0.0.1:8642
muse-ascii sync             # export -> build (3 px cells, 24 fps) -> flash, in one go
```

Step by step:

```sh
muse-ascii devices          # gadgets on USB, with board, pairing and Muse state
muse-ascii export           # download the avatar's clips (cached per avatar revision)
muse-ascii build --levels 3:24          # prints the pack id
muse-ascii flash <pack id>
```

Looks: `--style passthru|classic|blocks|halftone|binary` (the glyphs) and
`--palette original|matrix|amber|ice|mono` (the avatar's own colours, or one hue).

`--levels` takes one or more cell sizes, comma separated: `cell[:fps][:idle][:pp][:N]` — `idle`
leaves out the working clip, `pp` plays a clip forward then back, `N` caps the frame count.
Several cell sizes in one pack: a tap on the avatar switches between them.

Exported clips and built packs live in your user cache (`%LOCALAPPDATA%\muse-ascii`,
`~/Library/Caches/muse-ascii`, `~/.cache/muse-ascii`; `MUSE_ASCII_HOME` overrides it). Nothing
personal is kept anywhere else.

## How it fits together

```
 gadget ──USB console──▶ export ──▶ clips (MP4) ──▶ convert ──▶ pack ──esptool──▶ ota_1
                                                        │
                                                        └──▶ dashboard preview (same decoder)
```

The pack format is in [docs/pack-format.md](docs/pack-format.md); it is the only contract with
the firmware. muse-ascii doesn't use the SDK's source: an SDK update only touches the firmware
repo.

## Development

```sh
pip install -e ".[dev]"
pytest
```

The JS decoder test needs node.

## License

Apache-2.0.
