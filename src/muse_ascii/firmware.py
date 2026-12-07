"""Setting up a blank (or foreign) board: identify the chip, download the muse-ascii firmware
for the board from its GitHub Releases, write it, and hand over the SDK token.

The firmware comes from FIRMWARE_REPO's latest release (MUSE_ASCII_FIRMWARE_REPO overrides it):
one zip per board, muse-ascii-firmware-<board id>.zip, holding flash_args and its files.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import device, store
from .boards import Board
from .flash import BAUD, FlashError, esptool
from .partitions import find_ota1, parse_partitions

FIRMWARE_REPO = os.environ.get("MUSE_ASCII_FIRMWARE_REPO", "efacanhaf/muse-ascii-firmware")
MIN_FLASH_MB = 16

Progress = Callable[[str, float], None]


def _quiet(_m: str, _f: float) -> None:
    pass


@dataclass
class ChipInfo:
    port: str
    chip: str | None = None
    flash_mb: int | None = None
    psram_mb: int | None = None
    mac: str | None = None

    def to_json(self) -> dict:
        return dict(self.__dict__)

    def problems(self) -> list[str]:
        out = []
        if self.chip and not self.chip.upper().startswith("ESP32-S3"):
            out.append(f"{self.chip}: muse-ascii's firmware is built for ESP32-S3 boards")
        if self.flash_mb is not None and self.flash_mb < MIN_FLASH_MB:
            out.append(f"{self.flash_mb} MB of flash: Muse with the avatar pack needs {MIN_FLASH_MB} MB")
        if self.psram_mb == 0:
            out.append("no PSRAM: Muse's screen UI needs it")
        return out


def parse_chip(text: str, port: str) -> ChipInfo:
    info = ChipInfo(port)
    m = re.search(r"Chip type:\s*(\S+)", text) or re.search(r"Chip is (\S+)", text)
    if m:
        info.chip = m.group(1)
    m = re.search(r"Detected flash size:\s*(\d+)MB", text)
    if m:
        info.flash_mb = int(m.group(1))
    m = re.search(r"Embedded PSRAM (\d+)MB", text)
    info.psram_mb = int(m.group(1)) if m else (0 if "Features:" in text else None)
    m = re.search(r"MAC:\s*([0-9a-f:]{17})", text, re.I)
    if m:
        info.mac = m.group(1).lower()
    return info


def identify(port: str) -> ChipInfo:
    """Asks the chip itself (this resets the board; whatever it runs restarts)."""
    return parse_chip(esptool(["-p", port, "flash-id"]), port)


# ---- releases ---------------------------------------------------------------------------

def _gh() -> str | None:
    return shutil.which("gh")


def latest_release() -> dict:
    """{'tag', 'assets': {name: url}} of the firmware's newest release."""
    url = f"https://api.github.com/repos/{FIRMWARE_REPO}/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "muse-ascii"})
        with urllib.request.urlopen(req, timeout=20) as r:
            rel = json.load(r)
        return {"tag": rel["tag_name"], "assets": {a["name"]: a["browser_download_url"] for a in rel["assets"]}}
    except urllib.error.HTTPError as e:
        if e.code != 404 or not _gh():
            raise FlashError(f"can't read {FIRMWARE_REPO}'s releases: HTTP {e.code}") from e
    # A private repository: the GitHub CLI's login can still read it.
    out = subprocess.run([_gh(), "release", "view", "-R", FIRMWARE_REPO, "--json", "tagName,assets"],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise FlashError(f"can't read {FIRMWARE_REPO}'s releases: {out.stderr.strip()[:200]}")
    rel = json.loads(out.stdout)
    return {"tag": rel["tagName"], "assets": {a["name"]: a["url"] for a in rel["assets"]}, "gh": True}


def firmware_dir(board: Board, progress: Progress = _quiet) -> Path:
    """The unzipped firmware for the board (downloaded once per release)."""
    progress("looking up the firmware release", 0.02)
    rel = latest_release()
    name = f"muse-ascii-firmware-{board.id}.zip"
    if name not in rel["assets"]:
        raise FlashError(f"release {rel['tag']} has no firmware for {board.name} ({name})")
    root = store.home() / "firmware" / rel["tag"]
    dest = root / f"muse-ascii-firmware-{board.id}"
    if (dest / "flash_args").exists():
        return dest
    root.mkdir(parents=True, exist_ok=True)
    zpath = root / name
    progress(f"downloading {rel['tag']} for {board.id}", 0.05)
    if rel.get("gh"):
        r = subprocess.run([_gh(), "release", "download", rel["tag"], "-R", FIRMWARE_REPO, "-p", name,
                            "-D", str(root), "--clobber"], capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise FlashError(f"download failed: {r.stderr.strip()[:200]}")
    else:
        urllib.request.urlretrieve(rel["assets"][name], zpath)
    with zipfile.ZipFile(zpath) as z:
        for member in z.namelist():
            if member.startswith("/") or ".." in Path(member).parts:
                raise FlashError("bad path in the firmware zip")
        z.extractall(root)
    if not (dest / "flash_args").exists():
        raise FlashError("the firmware zip has no flash_args")
    return dest


# ---- install ------------------------------------------------------------------------------

def wait_for_firmware(port: str, timeout: float = 45.0) -> device.DeviceInfo:
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        time.sleep(3)
        try:
            info = device.describe(port)
        except Exception as e:   # the port comes and goes while the board restarts
            last = str(e)
            continue
        if info.board:
            return info
        last = info.error
    raise FlashError(f"the board didn't come up with the firmware: {last}")


def install(port: str, board: Board, erase: bool, progress: Progress = _quiet,
            pack_for: Callable[[str | None], bytes | None] | None = None) -> dict:
    """Writes the board's muse-ascii firmware. erase=True wipes the whole flash first (needed
    when the board ran other firmware; also forgets any pairing, Wi-Fi and token).

    pack_for(mac) may return an avatar pack: it is written to ota_1 in the same pass, so the
    avatar is there at the first boot (an erase would otherwise leave the gadget without one)."""
    progress("checking the chip", 0.01)
    chip = identify(port)
    bad = chip.problems()
    if bad:
        raise FlashError("; ".join(bad))
    fw = firmware_dir(board, progress)
    pack = pack_for(chip.mac) if pack_for else None
    extra: list[str] = []
    tmp = None
    if pack:
        slot = find_ota1(parse_partitions((fw / "partition_table" / "partition-table.bin").read_bytes()))
        if len(pack) > slot.size:
            raise FlashError(f"the saved pack is {len(pack)} bytes; this firmware's ota_1 holds {slot.size}")
        tmp = tempfile.NamedTemporaryFile(suffix=".bin", delete=False)
        tmp.write(pack)
        tmp.close()
        extra = [hex(slot.offset), tmp.name]
    if erase:
        progress("erasing the flash", 0.15)
        esptool(["-p", port, "-b", BAUD, "--before", "default-reset", "--after", "no-reset", "erase-flash"])
    progress("writing the firmware", 0.25)
    try:
        log = esptool(["-p", port, "-b", BAUD, "--before", "default-reset", "--after", "hard-reset",
                       "write-flash", "@flash_args", *extra], progress, 0.25, 0.65, cwd=fw)
    finally:
        if tmp:
            os.unlink(tmp.name)
    if log.count("Hash of data verified") < 3 + (1 if pack else 0):
        raise FlashError("esptool didn't verify every region")
    progress("waiting for the board to start", 0.92)
    info = wait_for_firmware(port)
    progress("firmware installed", 1.0)
    return {"chip": chip.to_json(), "firmware": fw.parent.name, "device": info.to_json(), "pack": bool(pack)}


def set_token(port: str, token: str) -> None:
    """Stores the SDK token (gadgets.muse.ai > Account > SDK tokens) in the board's NVS; the
    board restarts with it. The token is never written anywhere else."""
    token = token.strip()
    if not re.fullmatch(r"mgst_[A-Za-z0-9_\-]+", token):
        raise ValueError("an SDK token looks like mgst_... (gadgets.muse.ai > Account > SDK tokens)")
    with device.Console(port) as c:
        answer = c.command(f"sdk_token={token}", "@sdk_token", 15)
    if answer.strip() != "ok":
        raise device.DeviceError(f"the board refused the token ({answer.strip()})")
