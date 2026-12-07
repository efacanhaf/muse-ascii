import numpy as np
from PIL import Image, ImageDraw

from muse_ascii import convert as C


def synthetic(size=240, colour=(200, 60, 40), top=40):
    """White studio backdrop with a coloured 'avatar': a head disc and a body reaching the bottom."""
    im = Image.new("RGB", (size, size), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse([80, top, 160, top + 80], fill=colour)
    d.rectangle([60, top + 70, 180, size], fill=(30, 40, 120))
    return im


def test_glyph_sheet_brightens():
    g = C.glyph_sheet(6)
    assert g.shape == (5, 6, 6) and g.dtype == np.uint8
    sums = g.reshape(5, -1).sum(1)
    assert sums[0] < sums[3] < sums[4]


def test_crop_square_head_to_top():
    frames = [synthetic(top=60)]
    sq = C.crop_square(frames)[0]
    w, h = sq.size
    assert w == h
    arr = np.asarray(sq)
    first = np.where((arr.min(-1) < 200).any(1))[0][0]
    assert first <= 4


def test_frame_cells_backdrop_empty_avatar_lit():
    sq = C.crop_square([synthetic()])[0]
    cells = C.frame_cells(sq, canvas=120, cell=4)
    assert cells.shape == (30, 30)
    assert cells[0, 0] == 0 and cells[0, -1] == 0           # backdrop corners
    assert cells[-1, 15] >> 12 > 0                          # body at the bottom
    head = cells[5, 15]
    assert head >> 12 > 0
    r, g, b = (head >> 8) & 15, (head >> 4) & 15, head & 15
    assert r > g and r > b                                  # the head's red survives


def test_circle_mask_clears_corners():
    sq = C.crop_square([synthetic()])[0]
    m = C.mask_cells("circle", 120, 4)
    cells = C.frame_cells(sq, canvas=120, cell=4, mask=m)
    assert cells[-1, 0] == 0 and cells[-1, -1] == 0         # bottom corners outside the circle
    assert m.sum() < m.size


def test_render_cells_matches_shape():
    sq = C.crop_square([synthetic()])[0]
    cells = C.frame_cells(sq, canvas=120, cell=4)
    img = C.render_cells(cells, C.glyph_sheet(4), 120)
    assert img.shape == (120, 120, 3) and img.max() > 0 and img[0, 0].sum() == 0


def test_every_style_brightens_and_fits_the_pack():
    for style in C.STYLES:
        for cell in (2, 3, 5):
            g = C.glyph_sheet(cell, style)
            assert 2 <= len(g) <= 15 and g.shape[1:] == (cell, cell), style
        cover = C.glyph_sheet(8, style).reshape(len(g := C.glyph_sheet(8, style)), -1).mean(1)
        assert cover[-1] > cover[0], style


def test_palette_tints_cells():
    sq = C.crop_square([synthetic()])[0]
    cells = C.frame_cells(sq, canvas=120, cell=4, palette="matrix")
    lit = cells[cells >> 12 > 0]
    assert (((lit >> 4) & 15) >= ((lit >> 8) & 15)).all()       # green dominates red
