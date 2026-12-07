import imageio.v3 as iio
import numpy as np

from muse_ascii import pack
from muse_ascii.boards import board_by_id
from muse_ascii.build import BuildSpec, LevelSpec, build
from test_convert import synthetic


def write_clip(path, n=6, colour=(200, 60, 40)):
    frames = [np.asarray(synthetic(240, colour, top=40 + i)) for i in range(n)]
    iio.imwrite(path, np.stack(frames), fps=24, codec="libx264", macro_block_size=8)


def test_build_pack_for_board(tmp_path):
    write_clip(tmp_path / "idle.mp4")
    write_clip(tmp_path / "working.mp4", colour=(40, 200, 60))
    board = board_by_id("s3-18")
    spec = BuildSpec("s3-18", [LevelSpec(cell=6, fps=12), LevelSpec(cell=4, fps=6, working=False)])
    data = build(tmp_path, board, spec)
    pk = pack.parse_pack(data)
    assert pk.canvas == board.canvas == 348
    assert [lv.cell for lv in pk.levels] == [6, 4]
    lv = pk.levels[0]
    assert lv.cols == 348 // 6 and lv.clips[0].count == 3 and lv.clips[0].fps == 12
    f = pack.decode_frame(pk, 0, 1, 0)
    lit = f[f >> 12 > 0]
    assert len(lit) and ((lit >> 4) & 15).mean() > 0      # working clip is the green one
    # level 2 has no working clip: it plays idle
    assert np.array_equal(pack.decode_frame(pk, 1, 1, 0), pack.decode_frame(pk, 1, 0, 0))


def test_spec_key_changes_with_params():
    a = BuildSpec("s3-18", [LevelSpec(3)]).key("rev")
    b = BuildSpec("s3-18", [LevelSpec(4)]).key("rev")
    assert a != b and a == BuildSpec("s3-18", [LevelSpec(3)]).key("rev")


def test_preview_build_keeps_a_pack_too_big(tmp_path):
    import dataclasses
    import pytest
    write_clip(tmp_path / "idle.mp4")
    board = dataclasses.replace(board_by_id("s3-18"), slot_bytes=1000)
    spec = BuildSpec("s3-18", [LevelSpec(cell=6, fps=12)])
    with pytest.raises(pack.PackTooLarge):
        build(tmp_path, board, spec)
    assert len(build(tmp_path, board, spec, check=False)) > 1000
