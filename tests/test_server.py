import json
import shutil
import subprocess

import numpy as np
import pytest
from fastapi.testclient import TestClient

from muse_ascii import pack
from test_build import write_clip


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_ASCII_HOME", str(tmp_path))
    from muse_ascii import server, store
    rev = store.clips_root() / "rev1"
    rev.mkdir(parents=True)
    write_clip(rev / "idle.mp4")
    write_clip(rev / "working.mp4", colour=(40, 200, 60))
    (rev / "manifest.json").write_text(json.dumps({"source": "rev1", "files": {"idle": {}, "working": {}}}))
    return TestClient(server.app)


def wait(client, job):
    import time
    while job["state"] == "running":
        time.sleep(0.1)
        job = client.get(f"/api/jobs/{job['id']}").json()
    return job


def test_boards_avatars_build_and_fetch(client):
    assert any(b["id"] == "s3-18" and b["canvas"] == 348 for b in client.get("/api/boards").json())
    assert client.get("/api/avatars").json()[0]["revision"] == "rev1"
    body = {"avatar": "rev1", "board": "s3-18", "levels": [{"cell": 6, "fps": 12}]}
    job = wait(client, client.post("/api/packs", json=body).json())
    assert job["state"] == "done", job
    data = client.get(f"/api/packs/{job['result']}").content
    assert pack.parse_pack(data).levels[0].cell == 6
    again = client.post("/api/packs", json=body).json()
    assert again["state"] == "done" and again["result"] == job["result"]     # cached
    assert client.get("/api/avatars/rev1/idle.mp4").status_code == 200
    assert client.get("/api/avatars/rev1/idle.png").headers["content-type"] == "image/png"
    assert client.get("/api/avatars/..%2F..%2Fx/idle.mp4").status_code == 404
    assert client.get("/").status_code == 200


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_pack_js_decodes_like_python(tmp_path):
    rng = np.random.default_rng(3)
    def frames(n):
        g = rng.integers(0, 6, (n, 7, 9))
        return np.where(g > 0, (g << 12) | rng.integers(0, 4096, (n, 7, 9)), 0).astype(np.uint16)
    lv = pack.Level(3, rng.integers(0, 256, (5, 3, 3)).astype(np.uint8),
                    [pack.Clip(frames(3), 12), pack.Clip(frames(2), 24, pingpong=True)])
    data = pack.build_pack(30, [lv])
    pk = pack.parse_pack(data)
    expected = {"canvas": 30, "levels": [{"cell": 3, "cols": 9, "rows": 7, "clips": [
        {"count": c.count, "fps": c.fps, "pingpong": c.pingpong,
         "frames": [pack.decode_frame(pk, 0, ci, f).ravel().tolist() for f in range(c.count)]}
        for ci, c in enumerate(pk.levels[0].clips)]}]}
    (tmp_path / "p.bin").write_bytes(data)
    (tmp_path / "e.json").write_text(json.dumps(expected))
    r = subprocess.run(["node", "tests/js/pack.test.mjs", str(tmp_path / "p.bin"), str(tmp_path / "e.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_setup_with_a_blank_board(client, monkeypatch):
    from muse_ascii import device

    class P:
        device = "COM7"
    def none(port=None):
        raise device.DeviceError("no Muse gadget found")
    monkeypatch.setattr(device, "pick_device", none)
    monkeypatch.setattr(device, "candidate_ports", lambda: [P()])
    s = client.get("/api/setup").json()
    assert s["next"] == "install" and s["port"] == "COM7" and s["steps"]["firmware"] is False
    monkeypatch.setattr(device, "candidate_ports", lambda: [])
    assert client.get("/api/setup").json()["next"] == "plug"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_hud_layout_matches_the_gadget():
    r = subprocess.run(["node", "tests/js/hud.test.mjs"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_demo_avatar_is_listed_and_builds(client):
    avs = client.get("/api/avatars").json()
    assert avs[-1]["revision"] == "demo" and avs[-1]["demo"]
    assert client.get("/api/avatars/demo/idle.png").status_code == 200
    job = wait(client, client.post("/api/packs", json={"avatar": "demo", "board": "s3-18",
                                                        "levels": [{"cell": 6, "fps": 2, "working": False}]}).json())
    assert job["state"] == "done", job
    assert client.get("/api/avatars/../../etc/idle.mp4").status_code == 404
