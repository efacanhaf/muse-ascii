"""The operations the CLI and the dashboard share."""
from __future__ import annotations

import time
from pathlib import Path

from . import device, export, flash, store
from .boards import Board, board_by_id, board_by_name
from .build import BuildSpec, LevelSpec, build


def _quiet(_m: str, _f: float) -> None:
    pass


def do_export(port: str | None = None, progress=_quiet, kinds=None) -> str:
    info = device.pick_device(port)
    with device.Console(info.port) as c:
        dest = export.export_clips(c, store.clips_root(), progress, kinds or export.USED_KINDS)
    return dest.name


def board_for(port: str | None) -> Board:
    info = device.pick_device(port)
    b = board_by_name(info.board or "")
    if not b:
        raise device.DeviceError(f"{info.board!r} isn't in the board catalog yet")
    return b


def pack_path(revision: str, spec: BuildSpec) -> Path:
    return store.packs_root() / f"{spec.key(revision)}.bin"


def do_build(revision: str, spec: BuildSpec, progress=_quiet, check: bool = True) -> str:
    """Builds (or reuses) the pack and returns its id. check=False keeps a pack too big for the
    board, for the dashboard's preview; flashing refuses it."""
    out = pack_path(revision, spec)
    if not out.exists():
        data = build(store.avatar_dir(revision), board_by_id(spec.board), spec, progress, check)
        tmp = out.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(out)
    return out.stem


def do_flash(key: str, port: str | None = None, progress=_quiet) -> dict:
    data = (store.packs_root() / f"{key}.bin").read_bytes()
    info = device.pick_device(port)
    slot = flash.flash_pack(info.port, data, progress)
    store.remember_pack(device.port_mac(info.port), key)
    return {"port": info.port, "offset": slot.offset, "bytes": len(data)}


def do_install(port: str, board_id: str, erase: bool, progress=_quiet, pack_key: str | None = None) -> dict:
    """Installs the firmware and puts back the avatar this gadget had (or `pack_key`)."""
    from . import firmware

    def pack_for(mac):
        key = pack_key or store.last_pack(mac)
        if not key:
            return None
        store.remember_pack(mac, key)
        return (store.packs_root() / f"{key}.bin").read_bytes()

    return firmware.install(port, board_by_id(board_id), erase, progress, pack_for)


def can_export(port: str) -> bool | None:
    """Whether the firmware answers the clip export (the muse-ascii firmware does; the SDK's
    stock builds don't). None when the port can't be asked."""
    try:
        with device.Console(port) as c:
            c.write_line("avatar.assets")
            end = time.monotonic() + 2.5
            while True:
                line = c.read_line(end)
                if line is None:
                    return False
                if "@avatar_assets" in line or "@avatar_export_error" in line:
                    return True
    except device.DeviceError:
        return None


def heal_source(port: str) -> None:
    """An export cut short leaves the gadget on the avatar's still: put the ASCII avatar back."""
    from . import jobs
    if any(j.kind == "export" and j.state == "running" for j in jobs._jobs.values()):
        return
    try:
        with device.Console(port) as c:
            if c.json_command("avatar", "@avatar", 3).get("source") == "personal":
                c.write_line("avatar.source=builtin")
    except (device.DeviceError, TimeoutError, ValueError):
        pass


def setup_status(port: str | None = None) -> dict:
    """Where a board is on the way to showing the ASCII avatar, step by step."""
    try:
        info = device.pick_device(port)
    except device.PortBusy as e:
        return {"port": port, "busy": True, "error": str(e), "next": "free"}
    except device.DeviceError as e:
        ports = [p.device for p in device.candidate_ports()]
        return {"port": port or (ports[0] if len(ports) == 1 else None), "ports": ports, "error": str(e),
                "steps": {"firmware": False}, "next": "install" if ports else "plug"}
    heal_source(info.port)
    steps = {
        "firmware": True,
        "export": bool(can_export(info.port)),
        "paired": bool(info.paired),
        "online": info.link == "Online",
    }
    nxt = ("install" if not steps["export"] else "pair" if not steps["paired"]
           else "wait" if not steps["online"] else "ready")
    b = board_by_name(info.board or "")
    return {"port": info.port, "device": info.to_json(), "board": b.id if b else None, "steps": steps, "next": nxt}


def parse_levels(text: str) -> list[LevelSpec]:
    """'3:24,2:12:idle' -> levels. Per level: cell[:fps][:idle][:pp][:N frames]."""
    levels = []
    for item in text.split(","):
        parts = item.strip().split(":")
        cell = int(parts[0])
        fps = int(parts[1]) if len(parts) > 1 and parts[1] else 24
        flags = parts[2:]
        limit = next((int(f) for f in flags if f.isdigit()), 0)
        levels.append(LevelSpec(cell, fps, working="idle" not in flags, pingpong="pp" in flags, limit=limit))
    return levels
