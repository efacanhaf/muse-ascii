import zipfile

import pytest

from fake_serial import FakeGadget
from muse_ascii import device, firmware
from muse_ascii.boards import board_by_id

FLASH_ID = """esptool v5.7.0
Connected to ESP32-S3 on COM7:
Chip type:          ESP32-S3 (QFN56) (revision v0.2)
Features:           Wi-Fi, BT 5 (LE), Dual Core + LP Core, 240MHz, Embedded PSRAM 8MB (AP_3v3)
MAC:                aa:bb:cc:dd:ee:ff
Detected flash size: 16MB
"""


def test_parse_chip():
    c = firmware.parse_chip(FLASH_ID, "COM7")
    assert (c.chip, c.flash_mb, c.psram_mb, c.mac) == ("ESP32-S3", 16, 8, "aa:bb:cc:dd:ee:ff")
    assert c.problems() == []


def test_chip_problems():
    c = firmware.parse_chip(FLASH_ID.replace("16MB", "4MB").replace(", Embedded PSRAM 8MB (AP_3v3)", ""), "X")
    p = c.problems()
    assert any("4 MB" in x for x in p) and any("PSRAM" in x for x in p)
    c = firmware.parse_chip("Chip type:  ESP32-C6\nDetected flash size: 16MB\n", "X")
    assert any("ESP32-S3" in x for x in c.problems())


class TokenGadget(FakeGadget):
    def handle(self, cmd):
        if cmd.startswith("sdk_token="):
            self.got = cmd.split("=", 1)[1]
            self.say("@sdk_token ok")
        else:
            super().handle(cmd)


def test_set_token(monkeypatch):
    g = TokenGadget({}, 0)
    monkeypatch.setattr(device, "open_serial", lambda port, timeout=0.1: g)
    firmware.set_token("COM9", "  mgst_abc-DEF_123 ")
    assert g.got == "mgst_abc-DEF_123"
    with pytest.raises(ValueError):
        firmware.set_token("COM9", "not a token")


def test_firmware_dir_downloads_and_unzips_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_ASCII_HOME", str(tmp_path / "home"))
    src = tmp_path / "muse-ascii-firmware-s3-18.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("muse-ascii-firmware-s3-18/flash_args", "--flash-mode dio\n0x0 bootloader/bootloader.bin\n")
        z.writestr("muse-ascii-firmware-s3-18/bootloader/bootloader.bin", b"\0" * 16)
    calls = []
    monkeypatch.setattr(firmware, "latest_release", lambda: {"tag": "v9", "assets": {src.name: src.as_uri()}})
    monkeypatch.setattr(firmware.urllib.request, "urlretrieve",
                        lambda url, dest: (calls.append(url), __import__("shutil").copy(src, dest)))
    d = firmware.firmware_dir(board_by_id("s3-18"))
    assert (d / "flash_args").exists() and d.parent.name == "v9"
    firmware.firmware_dir(board_by_id("s3-18"))
    assert len(calls) == 1


def test_firmware_dir_missing_board(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_ASCII_HOME", str(tmp_path))
    monkeypatch.setattr(firmware, "latest_release", lambda: {"tag": "v9", "assets": {}})
    with pytest.raises(firmware.FlashError):
        firmware.firmware_dir(board_by_id("s3-18"))


def test_install_puts_back_the_last_pack(tmp_path, monkeypatch):
    from muse_ascii import partitions as T
    from muse_ascii import service, store
    monkeypatch.setenv("MUSE_ASCII_HOME", str(tmp_path / "home"))
    fw = tmp_path / "fw"
    (fw / "partition_table").mkdir(parents=True)
    (fw / "partition_table" / "partition-table.bin").write_bytes(T.build_table([
        T.Partition("ota_0", 0, 0x10, 0x20000, 0x400000), T.Partition("ota_1", 0, 0x11, 0x420000, 0x400000)]))
    (store.packs_root() / "k1.bin").write_bytes(b"ASCP" + bytes(60))
    store.remember_pack("AA:BB:CC:DD:EE:FF", "k1")
    calls = []
    monkeypatch.setattr(firmware, "identify", lambda port: firmware.parse_chip(FLASH_ID, port))
    monkeypatch.setattr(firmware, "firmware_dir", lambda board, progress=None: fw)
    monkeypatch.setattr(firmware, "wait_for_firmware", lambda port: device.DeviceInfo(port, None))

    def fake_esptool(args, *a, **k):
        calls.append(args)
        return "Hash of data verified.\n" * 5
    monkeypatch.setattr(firmware, "esptool", fake_esptool)
    out = service.do_install("COM7", "s3-18", erase=True)
    write = calls[-1]
    assert out["pack"] and "0x420000" in write and write.index("@flash_args") < write.index("0x420000")
