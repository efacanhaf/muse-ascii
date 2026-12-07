import json

from fake_serial import FakeGadget
from muse_ascii.device import Console
from muse_ascii.export import export_clips


def test_export_syncs_still_downloads_and_restores_source(tmp_path):
    idle = bytes(range(256)) * 40          # 10240 bytes: three chunks
    work = b"w" * 5000
    g = FakeGadget({0: idle, 2: work}, coverage=0b101)
    c = Console(ser=g)
    dest = export_clips(c, tmp_path, kinds=("idle", "waking", "working"))
    assert (dest / "idle.mp4").read_bytes() == idle
    assert (dest / "working.mp4").read_bytes() == work
    assert not (dest / "waking.mp4").exists()
    man = json.loads((dest / "manifest.json").read_text())
    assert man["source"] == "rev123" and set(man["files"]) == {"idle", "working"}
    assert "avatar.source=personal" in g.commands
    assert g.source == "builtin"            # put back


def test_export_retries_a_corrupt_chunk(tmp_path):
    idle = b"x" * 9000
    g = FakeGadget({0: idle}, coverage=1, still_synced=True, corrupt_once_at=4096)
    dest = export_clips(Console(ser=g), tmp_path, kinds=("idle",))
    assert (dest / "idle.mp4").read_bytes() == idle


def test_export_reuses_a_known_revision(tmp_path):
    g = FakeGadget({0: b"a" * 10}, coverage=1, still_synced=True)
    export_clips(Console(ser=g), tmp_path, kinds=("idle",))
    g.commands.clear()
    export_clips(Console(ser=g), tmp_path, kinds=("idle",))
    assert not any(c.startswith("avatar.asset=") for c in g.commands)
