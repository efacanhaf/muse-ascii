"""Clip frames -> ASCII cells, in the style of PASSTHRU ASCII's compositor:

1. the frame is divided into square cells;
2. each cell takes the colour of the avatar around its centre (a blur over the avatar's own
   pixels only, so the white studio backdrop never bleeds into the edge cells);
3. the cell's brightness, cut into N steps, picks a glyph (darkest glyph for dark cells);
4. the glyph is tinted with the cell's colour, saturation x1.64 (the Colorize node).

Cells over the backdrop, or outside the board's avatar mask, stay empty (black on an AMOLED).
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

SAT_BOOST = 1.6408839
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
MATTE_SIZE = 368          # the backdrop is found at this size


STYLES = {
    "passthru": "PASSTHRU ASCII's shapes: dot, bar, plus, hollow square, filled square",
    "classic": "real ASCII characters, lightest to densest: . : - = + * # % @",
    "blocks": "shade blocks, as ░ ▒ ▓ █: ordered-dither quarters to a full block",
    "halftone": "printed halftone: dots growing from a speck to a full disc",
    "binary": "0 and 1 at increasing weight, a terminal look",
}
PALETTES = {
    "original": None,
    "matrix": (0.20, 1.00, 0.40),
    "amber": (1.00, 0.69, 0.20),
    "ice": (0.55, 0.85, 1.00),
    "mono": (1.00, 1.00, 1.00),
}
CLASSIC_RAMP = ".:-=+*#%@"


def _big(cell: int):
    s = cell * 8
    return s, Image.new("L", (s, s), 0)


def _down(im: Image.Image, cell: int) -> np.ndarray:
    return np.asarray(im.resize((cell, cell), Image.LANCZOS), np.uint8)


def _chars(cell: int, chars: str, weights=None) -> np.ndarray:
    """Characters from Pillow's built-in font, each centred and scaled to fill its cell."""
    """Characters from Pillow's built-in font, all at one size (the largest at which every one
    fits the cell) on one baseline, so '.' sits low and '-' stays thin as in text; then
    ordered by how much of the cell they cover, which is what the brightness picks."""
    from PIL import ImageFont
    s = cell * 8
    bold = max(1, s // 14)     # thin strokes read too dark on a small cell
    weights = [bold + w for w in (weights or [0] * len(chars))]
    size = int(s * 1.4)
    while size > 4:
        font = ImageFont.load_default(size=size)
        boxes = [ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), ch, font=font, anchor="mm",
                                                                 stroke_width=w) for ch, w in zip(chars, weights)]
        if max(max(b[2] - b[0], b[3] - b[1]) for b in boxes) <= 0.9 * s:
            break
        size = int(size * 0.92)
    out = []
    for ch, w in zip(chars, weights):
        im = Image.new("L", (s, s), 0)
        ImageDraw.Draw(im).text((s / 2, s / 2), ch, fill=255, font=font, anchor="mm", stroke_width=w, stroke_fill=255)
        out.append(_down(im, cell))
    g = np.stack(out)
    return g[np.argsort(g.reshape(len(g), -1).mean(1), kind="stable")]


def glyph_sheet(cell: int, style: str = "passthru") -> np.ndarray:
    """The style's glyphs, darkest to brightest, as uint8 alpha [n, cell, cell] (n <= 15).
    Drawn 8x large and downsampled, so any cell size works."""
    if style == "classic":
        return _chars(cell, CLASSIC_RAMP)
    if style == "binary":
        return _chars(cell, "010101", weights=[0, 0, 2, 2, 5, 5])
    if style == "blocks":
        bayer = np.array([[0, 2], [3, 1]])
        out = []
        for level in (1, 2, 3, 4):
            s = cell * 8
            yy, xx = np.mgrid[0:s, 0:s]
            q = max(1, s // max(2, cell))           # pattern pitch: one dither step per pixel
            on = bayer[(yy // q) % 2, (xx // q) % 2] < level
            out.append(_down(Image.fromarray((on * 255).astype(np.uint8)), cell))
        return np.stack(out)
    if style == "halftone":
        out = []
        for r in (0.12, 0.2, 0.28, 0.36, 0.44, 0.52):
            s, im = _big(cell)
            d = ImageDraw.Draw(im)
            d.ellipse([s / 2 - r * s, s / 2 - r * s, s / 2 + r * s, s / 2 + r * s], fill=255)
            out.append(_down(im, cell))
        return np.stack(out)
    if style != "passthru":
        raise ValueError(f"unknown style {style!r}: {', '.join(STYLES)}")
    s = cell * 8
    w = max(1, s // 8)
    c = s // 2
    r = s * 0.36
    out = []
    for kind in range(5):
        im = Image.new("L", (s, s), 0)
        d = ImageDraw.Draw(im)
        if kind == 0:
            d.ellipse([c - w * 0.9, c - w * 0.9, c + w * 0.9, c + w * 0.9], fill=255)
        elif kind == 1:
            d.rounded_rectangle([c - w / 2, c - r, c + w / 2, c + r], radius=w / 2, fill=255)
        elif kind == 2:
            d.rounded_rectangle([c - w / 2, c - r, c + w / 2, c + r], radius=w / 2, fill=255)
            d.rounded_rectangle([c - r, c - w / 2, c + r, c + w / 2], radius=w / 2, fill=255)
        elif kind == 3:
            d.rounded_rectangle([c - r, c - r, c + r, c + r], radius=w, fill=255)
            d.rounded_rectangle([c - r + w, c - r + w, c + r - w, c + r - w], radius=w / 2, fill=0)
        else:
            d.rounded_rectangle([c - r, c - r, c + r, c + r], radius=w, fill=255)
        out.append(np.asarray(im.resize((cell, cell), Image.LANCZOS), np.uint8))
    return np.stack(out)


def backdrop(rgb: np.ndarray) -> np.ndarray:
    """True on the clip's white backdrop: near-white, near-grey regions touching the frame's
    edge (so white parts of the avatar itself stay), widened over the anti-aliased rim."""
    hi, lo = rgb.max(-1), rgb.min(-1)
    pale = (lo > 0.80) & (hi - lo < 0.09)
    lab, _ = ndimage.label(pale)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    bg = np.isin(lab, edge[edge > 0])
    return ndimage.binary_dilation(bg, iterations=3)


def head_top(frames: list[Image.Image]) -> int:
    """The highest row any frame's avatar reaches, in the frames' own pixels."""
    top = frames[0].height
    for im in frames:
        small = im.resize((MATTE_SIZE, MATTE_SIZE), Image.LANCZOS)
        fg = ~backdrop(np.asarray(small, np.float32) / 255)
        rows = np.where(fg.any(1))[0]
        if len(rows):
            top = min(top, int(rows[0] * im.height / MATTE_SIZE))
    return top


def crop_square(frames: list[Image.Image]) -> list[Image.Image]:
    """The square from the head's top to the clip's bottom edge, centred horizontally, so the
    head touches the canvas top and the clip's bottom the canvas bottom."""
    top = head_top(frames)
    w, h = frames[0].size
    side = min(h - top, w)
    x0 = (w - side) // 2
    return [im.crop((x0, h - side, x0 + side, h)) for im in frames]


def mask_cells(shape: str, canvas: int, cell: int) -> np.ndarray:
    """Which cells may be lit: all of them ('square'), or those inside the inscribed circle."""
    n = canvas // cell
    if shape != "circle":
        return np.ones((n, n), bool)
    off = (canvas - n * cell) / 2
    r = canvas / 2
    cy, cx = np.mgrid[0:n, 0:n]
    return np.hypot(off + (cx + 0.5) * cell - r, off + (cy + 0.5) * cell - r) <= r - cell * 0.5


def saturate(rgb: np.ndarray, k: float = SAT_BOOST) -> np.ndarray:
    grey = rgb @ LUMA
    return np.clip(grey[..., None] + (rgb - grey[..., None]) * k, 0, 1)


def prepare(frame: Image.Image, canvas: int) -> tuple[np.ndarray, np.ndarray]:
    """A square frame at the canvas size, as (rgb 0..1, foreground 0..1): the part every cell
    size shares, so a clip is matted once however many cell sizes are made from it."""
    im = frame.convert("RGB")
    big = im.resize((MATTE_SIZE, MATTE_SIZE), Image.LANCZOS)
    bg = backdrop(np.asarray(big, np.float32) / 255)
    fg = np.asarray(Image.fromarray((~bg).astype(np.uint8) * 255).resize((canvas, canvas), Image.BILINEAR),
                    np.float32) / 255
    rgb = np.asarray(im.resize((canvas, canvas), Image.LANCZOS), np.float32) / 255
    return rgb, fg


def frame_cells(frame: Image.Image | tuple, canvas: int, cell: int, n_glyphs: int = 5,
                mask: np.ndarray | None = None, gain: float = 1.15, palette: str = "original") -> np.ndarray:
    """One square frame (or its prepare()) -> [rows, cols] uint16 cell codes
    (glyph+1 << 12 | RGB444, 0 = empty)."""
    n = canvas // cell
    rgb, fg = frame if isinstance(frame, tuple) else prepare(frame, canvas)
    r = cell / 2
    num = np.asarray(Image.fromarray((rgb * fg[..., None] * 255).astype(np.uint8))
                     .filter(ImageFilter.GaussianBlur(r)), np.float32) / 255
    den = np.asarray(Image.fromarray((fg * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)),
                     np.float32) / 255
    centres = (np.arange(n) * cell + cell // 2).clip(0, canvas - 1)
    colour = np.clip(num[centres][:, centres] / np.maximum(den[centres][:, centres, None], 1e-3), 0, 1)
    cover = fg[: n * cell, : n * cell].reshape(n, cell, n, cell).mean((1, 3))
    luma = colour @ LUMA
    idx = np.clip(np.floor(luma * gain * n_glyphs), 0, n_glyphs - 1).astype(np.uint16)
    lit = (cover > 0.5) & (luma > 0.04)
    if mask is not None:
        lit &= mask
    tint = PALETTES.get(palette, "?")
    if tint == "?":
        raise ValueError(f"unknown palette {palette!r}: {', '.join(PALETTES)}")
    if tint is None:
        shade = saturate(colour)
    else:   # one hue, the cell's brightness lifted so dim cells still read
        shade = np.clip((0.25 + 0.95 * luma)[..., None] * np.asarray(tint, np.float32), 0, 1)
    q = np.clip(np.round(shade * 15), 0, 15).astype(np.uint16)
    code = (idx + 1) << 12 | q[..., 0] << 8 | q[..., 1] << 4 | q[..., 2]
    return np.where(lit, code, 0).astype(np.uint16)


def render_cells(cells: np.ndarray, glyphs: np.ndarray, canvas: int, brightness: float = 1.0) -> np.ndarray:
    """What the gadget draws for one frame, as an RGB uint8 image canvas x canvas."""
    rows, cols = cells.shape
    cell = glyphs.shape[1]
    out = np.zeros((canvas, canvas, 3), np.float32)
    off = (canvas - cols * cell) // 2
    g = cells >> 12
    rgb = np.stack([(cells >> 8) & 15, (cells >> 4) & 15, cells & 15], -1).astype(np.float32) / 15 * brightness
    alpha = glyphs.astype(np.float32) / 255
    tiles = np.where((g > 0)[..., None, None], alpha[np.maximum(g, 1) - 1], 0)       # rows, cols, cell, cell
    img = tiles[..., None] * rgb[:, :, None, None, :]
    img = img.transpose(0, 2, 1, 3, 4).reshape(rows * cell, cols * cell, 3)
    out[off:off + rows * cell, off:off + cols * cell] = img
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)
