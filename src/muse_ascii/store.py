"""Where muse-ascii keeps exported clips and built packs (never inside the repo)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def home() -> Path:
    env = os.environ.get("MUSE_ASCII_HOME")
    if env:
        p = Path(env)
    elif sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "muse-ascii"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Caches" / "muse-ascii"
    else:
        p = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "muse-ascii"
    p.mkdir(parents=True, exist_ok=True)
    return p


def clips_root() -> Path:
    p = home() / "clips"
    p.mkdir(exist_ok=True)
    return p


def packs_root() -> Path:
    p = home() / "packs"
    p.mkdir(exist_ok=True)
    return p


def avatars() -> list[dict]:
    """Exported avatars, newest first: revision, clip kinds, export time."""
    out = []
    for d in clips_root().iterdir():
        m = d / "manifest.json"
        if m.exists():
            man = json.loads(m.read_text(encoding="utf-8"))
            out.append({"revision": d.name, "kinds": sorted(man.get("files", {})), "exported": m.stat().st_mtime})
    return sorted(out, key=lambda a: -a["exported"])


def latest_avatar() -> str | None:
    a = avatars()
    return a[0]["revision"] if a else None
