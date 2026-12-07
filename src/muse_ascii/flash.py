"""Writing the pack to the gadget's ota_1 partition with esptool.

Only ota_1 is written: the firmware (ota_0), NVS (pairing, Wi-Fi) and the rest stay as they
are. A write counts only once esptool reports "Hash of data verified".

The partition table is read with the ROM loader (--no-stub): through the ESP32-S3's own USB
Serial/JTAG the stub's flash read can stall on some hosts, and the table is only 3 KB.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

from .partitions import Partition, find_ota1, parse_partitions

TABLE_OFFSETS = (0x10000, 0x8000)     # the Muse SDK's, then ESP-IDF's default
TABLE_SIZE = 0xC00
BAUD = "460800"

Progress = Callable[[str, float], None]


class FlashError(RuntimeError):
    pass


def esptool(args: list[str], progress: Progress | None = None, base: float = 0.0, span: float = 1.0,
            cwd: Path | None = None) -> str:
    cmd = [sys.executable, "-m", "esptool", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", bufsize=1, cwd=cwd)
    out = []
    buf = ""
    assert p.stdout
    while True:
        ch = p.stdout.read(1)
        if not ch:
            break
        if ch in "\r\n":
            if buf:
                out.append(buf)
                m = re.search(r"(\d+(?:\.\d+)?)\s*%", buf)
                if progress and m:
                    progress(buf.strip()[:80], base + span * float(m.group(1)) / 100)
            buf = ""
        else:
            buf += ch
    if buf:
        out.append(buf)
    p.wait()
    text = "\n".join(out)
    if p.returncode:
        tail = "\n".join(out[-4:])
        raise FlashError(f"esptool {' '.join(args[:6])} failed:\n{tail}")
    return text


def reset_to_app(port: str) -> None:
    """Back to the firmware: watchdog reset from the stub, else reset into the loader first."""
    try:
        esptool(["-p", port, "-b", BAUD, "--before", "no-reset", "--after", "watchdog-reset", "read-mac"])
    except FlashError:
        try:
            esptool(["-p", port, "--before", "default-reset", "--after", "watchdog-reset", "read-mac"])
        except FlashError:
            pass   # the USB port re-enumerates on reset; the board boots either way


def read_partitions(port: str) -> list[Partition]:
    with tempfile.TemporaryDirectory() as tmp:
        last = None
        for off in TABLE_OFFSETS:
            f = Path(tmp) / f"pt-{off:x}.bin"
            esptool(["-p", port, "--no-stub", "--before", "default-reset", "--after", "no-reset",
                     "read-flash", hex(off), hex(TABLE_SIZE), str(f)])
            try:
                return parse_partitions(f.read_bytes())
            except ValueError as e:
                last = e
        raise FlashError(f"no partition table found: {last}")


def flash_pack(port: str, pack: bytes, progress: Progress | None = None) -> Partition:
    """Writes `pack` to the gadget's ota_1 and resets it. Returns the partition written."""
    if progress:
        progress("reading the partition table", 0.02)
    slot = find_ota1(read_partitions(port))
    if len(pack) > slot.size:
        reset_to_app(port)
        raise FlashError(f"the pack is {len(pack)} bytes; this gadget's ota_1 holds {slot.size}")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "ascii_pack.bin"
        f.write_bytes(pack)
        log = esptool(["-p", port, "-b", BAUD, "--before", "default-reset", "--after", "no-reset",
                       "write-flash", hex(slot.offset), str(f)], progress, 0.1, 0.85)
    if "Hash of data verified" not in log:
        raise FlashError("esptool didn't verify the write")
    if progress:
        progress("restarting the gadget", 0.97)
    reset_to_app(port)
    if progress:
        progress("done", 1.0)
    return slot
