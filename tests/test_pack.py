import numpy as np
import pytest

from muse_ascii import pack as P


def test_rle_round_trip_with_long_runs():
    cells = np.zeros(10000, np.uint16)
    cells[5] = 0x1abc
    cells[9000] = 0x5fff
    words = P.rle_encode(cells)
    assert all(w <= 0xfff or w >> 12 for w in words)
    assert np.array_equal(P.rle_decode(words, cells.size), cells)


def test_rle_all_lit():
    cells = (np.arange(1, 50, dtype=np.uint16) % 5 + 1) << 12 | 0x123
    assert P.rle_encode(cells) == [int(v) for v in cells]


def _frames(n, rows, cols, seed=0):
    rng = np.random.default_rng(seed)
    g = rng.integers(0, 6, (n, rows, cols))
    rgb = rng.integers(0, 4096, (n, rows, cols))
    return np.where(g > 0, (g << 12) | rgb, 0).astype(np.uint16)


def test_pack_round_trip():
    glyphs = np.random.default_rng(1).integers(0, 256, (5, 3, 3)).astype(np.uint8)
    idle = _frames(4, 10, 10)
    work = _frames(3, 10, 10, seed=2)
    lv = P.Level(cell=3, glyphs=glyphs, clips=[P.Clip(idle, fps=12), P.Clip(work, fps=24, pingpong=True)])
    data = P.build_pack(canvas=30, levels=[lv])
    assert data[:4] == b"ASCP" and len(data) % 4 == 0
    pk = P.parse_pack(data)
    assert pk.canvas == 30 and len(pk.levels) == 1
    L = pk.levels[0]
    assert (L.cell, L.cols, L.rows) == (3, 10, 10)
    assert np.array_equal(L.glyphs, glyphs)
    assert L.clips[0].fps == 12 and not L.clips[0].pingpong
    assert L.clips[1].fps == 24 and L.clips[1].pingpong
    for i in range(4):
        assert np.array_equal(P.decode_frame(pk, 0, 0, i), idle[i])
    for i in range(3):
        assert np.array_equal(P.decode_frame(pk, 0, 1, i), work[i])


def test_level_without_working_clip_reuses_idle():
    glyphs = np.zeros((5, 2, 2), np.uint8)
    idle = _frames(2, 4, 4)
    data = P.build_pack(canvas=8, levels=[P.Level(cell=2, glyphs=glyphs, clips=[P.Clip(idle, fps=6)])])
    pk = P.parse_pack(data)
    assert np.array_equal(P.decode_frame(pk, 0, 1, 1), idle[1])


def test_capacity_check():
    glyphs = np.zeros((5, 1, 1), np.uint8)
    idle = _frames(50, 64, 64)
    with pytest.raises(P.PackTooLarge):
        P.build_pack(canvas=64, levels=[P.Level(cell=1, glyphs=glyphs, clips=[P.Clip(idle, fps=24)])], capacity=4096)


def test_parse_rejects_garbage():
    with pytest.raises(P.BadPack):
        P.parse_pack(b"NOPE" + bytes(100))
