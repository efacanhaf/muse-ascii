"""muse-ascii command line."""
from __future__ import annotations

import argparse
import json
import sys

from . import device, firmware, service, store
from .boards import board_by_id, load_boards
from .build import BuildSpec
from .convert import PALETTES, STYLES
from .flash import FlashError


def bar(msg: str, frac: float) -> None:
    sys.stderr.write(f"\r[{int(frac * 100):3d}%] {msg[:70]:<70}")
    sys.stderr.flush()
    if frac >= 1:
        sys.stderr.write("\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="muse-ascii", description="Your Muse avatar as colour ASCII art on a Muse Gadget.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("devices", help="list Muse gadgets on USB")
    sub.add_parser("boards", help="list the boards in the catalog")
    sub.add_parser("avatars", help="list exported avatars")
    p = sub.add_parser("export", help="export the avatar's clips from the gadget")
    p.add_argument("--port")
    p.add_argument("--all", action="store_true", help="every clip the avatar has, not only idle and working")
    for name in ("build", "sync"):
        p = sub.add_parser(name, help="build a pack" if name == "build" else "export, build and flash in one go")
        p.add_argument("--port")
        p.add_argument("--board", help="board id (default: the connected gadget's)")
        p.add_argument("--avatar", help="avatar revision (default: the newest export)")
        p.add_argument("--levels", default="3:24", help="cell[:fps][:idle][:pp][:N], comma separated (default 3:24)")
        p.add_argument("--style", default="passthru", choices=list(STYLES))
        p.add_argument("--palette", default="original", choices=list(PALETTES))
        if name == "build":
            p.add_argument("--out", help="also copy the pack here")
    p = sub.add_parser("status", help="how far the gadget is: firmware, pairing, Muse")
    p.add_argument("--port")
    p = sub.add_parser("identify", help="ask an ESP32 board's chip what it is (resets it)")
    p.add_argument("--port", required=True)
    p = sub.add_parser("install", help="write the muse-ascii firmware to a board")
    p.add_argument("--port", required=True)
    p.add_argument("--board", required=True, help="board id (muse-ascii boards)")
    p.add_argument("--erase", action="store_true",
                   help="wipe the whole flash first: needed when the board ran other firmware; forgets pairing and Wi-Fi")
    p.add_argument("--yes", action="store_true", help="don't ask before erasing")
    p.add_argument("--pack", help="avatar pack to write with it (default: the one this gadget last had)")
    p = sub.add_parser("token", help="store your SDK token (gadgets.muse.ai > Account > SDK tokens) on the gadget")
    p.add_argument("--port")
    p = sub.add_parser("flash", help="write a built pack to the gadget")
    p.add_argument("key", help="pack id printed by build")
    p.add_argument("--port")
    p = sub.add_parser("serve", help="open the dashboard")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8642)
    p.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "devices":
            for d in device.find_devices():
                print(json.dumps(d.to_json()))
        elif a.cmd == "boards":
            for b in load_boards():
                print(f"{b.id:<8} {b.canvas:>4}px {'verified' if b.verified else '        '} {b.name}")
        elif a.cmd == "avatars":
            for av in store.avatars():
                print(av["revision"][:16], ",".join(av["kinds"]))
        elif a.cmd == "export":
            from .clips import CLIP_KINDS
            print(service.do_export(a.port, bar, CLIP_KINDS if a.all else None))
        elif a.cmd in ("build", "sync"):
            if a.cmd == "sync":
                rev = service.do_export(a.port, bar)
            else:
                rev = a.avatar or store.latest_avatar()
                if not rev:
                    raise SystemExit("no exported avatar yet: run `muse-ascii export` first")
            board = a.board or service.board_for(a.port).id
            spec = BuildSpec(board, service.parse_levels(a.levels), style=a.style, palette=a.palette)
            key = service.do_build(rev, spec, bar)
            print(key)
            if a.cmd == "build" and a.out:
                import shutil
                shutil.copy(store.packs_root() / f"{key}.bin", a.out)
            if a.cmd == "sync":
                print(json.dumps(service.do_flash(key, a.port, bar)))
        elif a.cmd == "status":
            print(json.dumps(service.setup_status(a.port), indent=2))
        elif a.cmd == "identify":
            print(json.dumps(firmware.identify(a.port).to_json()))
        elif a.cmd == "install":
            board = board_by_id(a.board)
            if a.erase and not a.yes and input(
                    f"Erase ALL of {a.port}'s flash (other firmware, pairing, Wi-Fi)? [y/N] ").strip().lstrip("\ufeff").lower() != "y":
                return 1
            print(json.dumps(service.do_install(a.port, board.id, a.erase, bar, a.pack)))
        elif a.cmd == "token":
            import getpass
            import os
            tok = os.environ.get("MUSE_SDK_TOKEN") or getpass.getpass("SDK token (mgst_..., not shown): ")
            port = a.port or device.pick_device().port
            firmware.set_token(port, tok)
            print("token stored; the gadget restarts with it")
        elif a.cmd == "flash":
            print(json.dumps(service.do_flash(a.key, a.port, bar)))
        elif a.cmd == "serve":
            from .server import run
            run(a.host, a.port, open_browser=not a.no_browser)
    except (device.DeviceError, FlashError, KeyError, ValueError, TimeoutError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
