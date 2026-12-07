"""Exported clips -> a pack for one board."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import convert, pack
from .boards import Board
from .clips import load_clip

Progress = Callable[[str, float], None]


@dataclass(frozen=True)
class LevelSpec:
    cell: int
    fps: int = 24
    working: bool = True      # include the working clip (else the idle clip plays in its place)
    pingpong: bool = False
    limit: int = 0            # at most this many frames per clip (0 = all)


@dataclass
class BuildSpec:
    board: str
    levels: list[LevelSpec] = field(default_factory=lambda: [LevelSpec(3)])
    gain: float = 1.15
    style: str = "passthru"      # convert.STYLES
    palette: str = "original"    # convert.PALETTES

    def key(self, revision: str) -> str:
        blob = json.dumps({"rev": revision, "spec": asdict(self), "v": pack.VERSION, "conv": 2}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _quiet(_m: str, _f: float) -> None:
    pass


def build(clips_dir: Path, board: Board, spec: BuildSpec, progress: Progress = _quiet, check: bool = True) -> bytes:
    """The pack. With check=False a pack too big for the board is still made (to preview it)."""
    canvas = board.canvas
    prepared: dict[tuple[str, int, int], tuple[list, float]] = {}

    def frames(kind: str, fps: int, limit: int):
        k = (kind, fps, limit)
        if k not in prepared:
            raw, real = load_clip(clips_dir / f"{kind}.mp4", fps, limit)
            sq = convert.crop_square(raw)
            prepared[k] = ([convert.prepare(f, canvas) for f in sq], real)
        return prepared[k]

    levels = []
    steps = sum(1 + lv.working for lv in spec.levels)
    done = 0
    for lv in spec.levels:
        mask = convert.mask_cells(board.mask, canvas, lv.cell)
        glyphs = convert.glyph_sheet(lv.cell, spec.style)
        clips = []
        kinds = ["idle"] + (["working"] if lv.working and (clips_dir / "working.mp4").exists() else [])
        for kind in kinds:
            progress(f"{kind} at {lv.cell} px", done / steps)
            fr, real = frames(kind, lv.fps, lv.limit)
            cells = np.stack([convert.frame_cells(f, canvas, lv.cell, mask=mask, gain=spec.gain,
                                                    n_glyphs=len(glyphs), palette=spec.palette) for f in fr])
            clips.append(pack.Clip(cells, round(real), lv.pingpong))
            done += 1
        levels.append(pack.Level(lv.cell, glyphs, clips))
    progress("packing", 0.99)
    return pack.build_pack(canvas, levels, capacity=board.slot_bytes if check else None)
