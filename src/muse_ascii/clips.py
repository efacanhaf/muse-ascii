"""Reading the avatar's clips (MP4, H.264) into frames."""
from __future__ import annotations

from pathlib import Path

import imageio.v3 as iio
from PIL import Image

CLIP_KINDS = ("idle", "waking", "working", "making_something", "waiting_for_subagents", "milestone_level_up")


def load_clip(path: Path, fps: int, limit: int = 0) -> tuple[list[Image.Image], float]:
    """The clip's frames at about `fps` (whole-frame steps of the source), at most `limit`."""
    src_fps = float(iio.immeta(path).get("fps") or 24)
    step = max(1, round(src_fps / max(1, fps)))
    frames = []
    for i, f in enumerate(iio.imiter(path)):
        if i % step:
            continue
        frames.append(Image.fromarray(f[..., :3]))
        if limit and len(frames) >= limit:
            break
    if not frames:
        raise ValueError(f"{path}: no frames")
    return frames, src_fps / step
