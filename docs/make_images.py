"""Makes the README's pictures from the demo avatar (src/muse_ascii/demo):

  docs/images/hero.webp    the clip and its ASCII version, side by side, animated
  docs/images/styles.png   the styles and colours
  docs/images/sizes.png    cell sizes, 6 to 2 px

  python docs/make_images.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from muse_ascii import convert as C
from muse_ascii.clips import load_clip
from muse_ascii.store import demo_dir

OUT = Path(__file__).parent / "images"
BG = (10, 10, 14)
CANVAS = 348


def label(im: Image.Image, text: str) -> Image.Image:
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(size=15)
    d.rounded_rectangle([8, 8, 16 + d.textlength(text, font=font), 32], 6, fill=(20, 18, 30))
    d.text((12, 11), text, fill=(220, 215, 240), font=font)
    return im


def ascii_frame(prep, cell: int, style: str = "passthru", palette: str = "original") -> Image.Image:
    g = C.glyph_sheet(cell, style)
    cells = C.frame_cells(prep, CANVAS, cell, n_glyphs=len(g), mask=C.mask_cells("circle", CANVAS, cell), palette=palette)
    return Image.fromarray(C.render_cells(cells, g, CANVAS))


def grid(tiles: list[Image.Image], cols: int, pad: int = 10) -> Image.Image:
    rows = -(-len(tiles) // cols)
    w, h = tiles[0].size
    out = Image.new("RGB", (cols * (w + pad) + pad, rows * (h + pad) + pad), BG)
    for i, t in enumerate(tiles):
        out.paste(t, (pad + (i % cols) * (w + pad), pad + (i // cols) * (h + pad)))
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    frames, fps = load_clip(demo_dir() / "idle.mp4", 10)
    square = C.crop_square(frames)
    prepared = [C.prepare(f, CANVAS) for f in square]

    gif = []
    for f, prep in zip(square, prepared):
        orig = label(f.convert("RGB").resize((CANVAS, CANVAS), Image.LANCZOS), "the avatar")
        asc = label(ascii_frame(prep, 3), "on the gadget, 3 px cells")
        pair = grid([orig, asc], 2)
        pair = pair.resize((pair.width * 3 // 4, pair.height * 3 // 4), Image.LANCZOS)
        gif.append(pair)
    gif[0].save(OUT / "hero.webp", save_all=True, append_images=gif[1:], duration=round(1000 / fps), loop=0,
                quality=80, method=6)

    mid = prepared[len(prepared) // 2]
    looks = [("passthru", "original", 4), ("classic", "original", 6), ("blocks", "original", 4),
             ("halftone", "original", 4), ("binary", "matrix", 6), ("classic", "amber", 6)]
    grid([label(ascii_frame(mid, c, s, p), f"{s} · {p}") for s, p, c in looks], 3).save(OUT / "styles.png", optimize=True)
    grid([label(ascii_frame(mid, c), f"{c} px cells") for c in (6, 5, 4, 3, 2)], 5).save(OUT / "sizes.png", optimize=True)
    for f in sorted(OUT.iterdir()):
        print(f.name, f.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
