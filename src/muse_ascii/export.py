"""Exporting the avatar's clips from the gadget.

The gadget downloads them from the paired Muse and hands them over its console:
  >avatar.assets            -> @avatar_assets {"source": <revision>, "coverage": <bits>, ...}
  >avatar.asset=KIND,OFFSET -> @avatar_asset {"kind","offset","len","crc","status"},
                               @avatar_bytes <base64>..., @avatar_end
It refuses until the avatar's still has been synced ('refresh_still_first'): that is done by
selecting the personal avatar source and refreshing, then the source goes back as it was.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
import zlib
from pathlib import Path
from typing import Callable

from .clips import CLIP_KINDS

USED_KINDS = ("idle", "working")   # the clips a pack plays; the others are only exported on request
from .device import Console, DeviceError

ERRORS = ("@avatar_export_error ",)
RETRYABLE = ("busy", "request_failed", "unavailable", "online_0", "metadata_status_0")
CHUNK = 4096
MAX_CLIP = 2 * 1024 * 1024

Progress = Callable[[str, float], None]


def _quiet(_msg: str, _frac: float) -> None:
    pass


def wait_online(c: Console, timeout: float = 90.0) -> dict:
    end = time.monotonic() + timeout
    while True:
        st = c.status()
        link = st.get("device", {}).get("link", {})
        if not link.get("paired"):
            raise DeviceError("the gadget isn't paired with Muse: pair it in the Muse app first")
        if link.get("state") == "Online":
            return st
        if time.monotonic() > end:
            raise DeviceError("the gadget didn't get online with Muse (Wi-Fi?)")
        time.sleep(2)


def avatar_state(c: Console) -> dict:
    return c.json_command("avatar", "@avatar", 4)


def sync_still(c: Console, progress: Progress, timeout: float = 120.0) -> None:
    c.command("wake", "@wake", 3)
    c.write_line("avatar.source=personal")
    time.sleep(0.5)
    c.write_line("avatar.refresh")
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        st = avatar_state(c)
        progress(f"syncing the avatar: {st.get('status')}", 0.02)
        if st.get("completed_refreshes") or st.get("status") in ("Up to date", "Using saved avatar"):
            return
        c.write_line("wake")
        time.sleep(3)
    raise DeviceError("the gadget couldn't sync the avatar from Muse")


def request(c: Console, cmd: str, prefix: str, timeout: float = 20.0) -> dict:
    for attempt in range(4):
        try:
            return c.json_command(cmd, prefix, timeout, ERRORS)
        except (DeviceError, TimeoutError) as e:
            if attempt == 3 or (isinstance(e, DeviceError) and not any(r in str(e) for r in RETRYABLE)):
                raise
            time.sleep(min(4, 0.25 * 2 ** attempt))
    raise AssertionError


def read_chunk(c: Console, kind: int, offset: int) -> tuple[dict, bytes]:
    for attempt in range(4):
        meta = request(c, f"avatar.asset={kind},{offset}", "@avatar_asset")
        if meta.get("kind") != kind or meta.get("offset") != offset:
            raise DeviceError("out-of-order export answer")
        data = bytearray()
        ok = False
        end = time.monotonic() + 15
        while time.monotonic() < end:
            line = c.read_line(end)
            if line is None:
                break
            if line == "@avatar_end":
                ok = True
                break
            if line.startswith("@avatar_bytes "):
                try:
                    data.extend(base64.b64decode(line.split(" ", 1)[1], validate=True))
                except ValueError:
                    ok = False
                    break
        if ok and len(data) == meta.get("len") and zlib.crc32(data) == meta.get("crc"):
            return meta, bytes(data)
        time.sleep(0.1)
    raise DeviceError(f"export checksum kept failing at offset {offset}")


def manifest(c: Console, progress: Progress) -> dict:
    try:
        return request(c, "avatar.assets", "@avatar_assets")
    except DeviceError as e:
        if "refresh_still_first" not in str(e):
            if "unknown" in str(e):
                raise DeviceError("this firmware can't export the avatar: install the muse-ascii firmware") from e
            raise
    sync_still(c, progress)
    return request(c, "avatar.assets", "@avatar_assets")


def export_clips(c: Console, cache: Path, progress: Progress = _quiet, kinds=USED_KINDS) -> Path:
    """Exports the avatar's clips (`kinds`, those it has) into cache/<revision>/ and returns that
    directory. A revision already exported is reused. While it runs the gadget shows the
    avatar's still (the export needs it); the ASCII avatar comes back at the end."""
    progress("waiting for the gadget to be online", 0.0)
    wait_online(c)
    try:
        man = manifest(c, progress)
        rev = man["source"]
        dest = cache / rev
        done = dest / "manifest.json"
        if done.exists() and all((dest / f"{k}.mp4").exists() for k in kinds
                                 if man.get("coverage", 0) & (1 << CLIP_KINDS.index(k))):
            progress("this avatar is already exported", 1.0)
            return dest
        dest.mkdir(parents=True, exist_ok=True)
        files = {}
        wanted = [k for k in kinds if man.get("coverage", 0) & (1 << CLIP_KINDS.index(k))]
        for n, kind in enumerate(wanted):
            index = CLIP_KINDS.index(kind)
            data = bytearray()
            while len(data) < MAX_CLIP:
                meta, chunk = read_chunk(c, index, len(data))
                data.extend(chunk)
                progress(f"downloading {kind}: {len(data) // 1024} KB", (n + 0.5) / len(wanted))
                if meta.get("status") == 416 or len(chunk) < CHUNK:
                    break
            if not data:
                raise DeviceError(f"the {kind} clip came back empty")
            (dest / f"{kind}.mp4").write_bytes(data)
            files[kind] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        latest = request(c, "avatar.assets", "@avatar_assets")
        if latest.get("source") != rev:
            raise DeviceError("the avatar changed during the export: run it again")
        man["files"] = files
        done.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
        progress("exported", 1.0)
        return dest
    finally:
        # The ASCII renderer is the gadget's built-in avatar: the still ("personal") would cover
        # it, so the source always ends up built-in, whatever it was before the export.
        try:
            c.write_line("avatar.source=builtin")
        except Exception:
            pass
