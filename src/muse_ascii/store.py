"""Where muse-ascii keeps exported clips and built packs (never inside the repo)."""
from __future__ import annotations

import json
import os
import sys
from importlib import resources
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


DEMO = "demo"


def demo_dir() -> Path:
    return Path(str(resources.files("muse_ascii").joinpath("demo")))


def avatar_dir(revision: str) -> Path:
    """Where an avatar's clips are: the demo shipped with the package, or an export."""
    if revision == DEMO:
        return demo_dir()
    d = (clips_root() / revision).resolve()
    if not d.is_relative_to(clips_root().resolve()):
        raise KeyError(revision)
    return d


def _gadgets_file() -> Path:
    return home() / "gadgets.json"


def _norm_mac(mac: str) -> str:
    return mac.lower().replace("-", ":").strip()


def remember_pack(mac: str | None, key: str) -> None:
    """Notes the pack last written to a gadget, so a reinstall can put it back."""
    if not mac:
        return
    f = _gadgets_file()
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data.setdefault(_norm_mac(mac), {})["pack"] = key
    f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def last_pack(mac: str | None) -> str | None:
    """The pack last written to this gadget, if it is still in the cache."""
    f = _gadgets_file()
    if not mac or not f.exists():
        return None
    key = json.loads(f.read_text(encoding="utf-8")).get(_norm_mac(mac), {}).get("pack")
    return key if key and (packs_root() / f"{key}.bin").exists() else None


def avatars() -> list[dict]:
    """Exported avatars, newest first (revision, clip kinds, export time), then the demo."""
    out = []
    for d in clips_root().iterdir():
        m = d / "manifest.json"
        if m.exists():
            man = json.loads(m.read_text(encoding="utf-8"))
            out.append({"revision": d.name, "kinds": sorted(man.get("files", {})), "exported": m.stat().st_mtime})
    out.sort(key=lambda a: -a["exported"])
    if (demo_dir() / "manifest.json").exists():
        out.append({"revision": DEMO, "kinds": ["idle", "working"], "exported": 0, "demo": True})
    return out


def latest_avatar() -> str | None:
    a = [x for x in avatars() if not x.get("demo")]
    return a[0]["revision"] if a else None
