"""The dashboard: a local web server with a JSON API and one page."""
from __future__ import annotations

import threading
import webbrowser
from importlib import resources
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, device, firmware, jobs, service, store
from .boards import board_by_id, load_boards
from .build import BuildSpec, LevelSpec
from .convert import PALETTES, STYLES

app = FastAPI(title="muse-ascii", version=__version__)
WEB = Path(str(resources.files("muse_ascii").joinpath("web")))


class LevelIn(BaseModel):
    cell: int
    fps: int = 24
    working: bool = True
    pingpong: bool = False
    limit: int = 0


class BuildIn(BaseModel):
    avatar: str
    board: str
    levels: list[LevelIn]
    style: str = "passthru"
    palette: str = "original"


class ExportIn(BaseModel):
    port: str | None = None


class FlashIn(BaseModel):
    key: str
    port: str | None = None


@app.get("/api/info")
def info() -> dict:
    return {"version": __version__, "home": str(store.home())}


@app.get("/api/looks")
def looks() -> dict:
    return {"styles": STYLES, "palettes": list(PALETTES)}


@app.get("/api/boards")
def boards() -> list[dict]:
    return [b.to_json() for b in load_boards()]


@app.get("/api/devices")
def devices() -> list[dict]:
    if not jobs.serial_lock.acquire(timeout=0.2):
        raise HTTPException(409, "the USB port is busy with another job")
    try:
        return [d.to_json() for d in device.find_devices()]
    finally:
        jobs.serial_lock.release()


@app.get("/api/avatars")
def avatars() -> list[dict]:
    return store.avatars()


@app.get("/api/avatars/{revision}/{kind}.mp4")
def avatar_clip(revision: str, kind: str):
    try:
        f = store.avatar_dir(revision) / f"{kind}.mp4"
    except KeyError:
        raise HTTPException(404) from None
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="video/mp4")


@app.get("/api/avatars/{revision}/{kind}.png")
def avatar_still(revision: str, kind: str):
    """The clip's middle frame (the gadget's MP4s are raw H.264 streams browsers won't play)."""
    try:
        f = store.avatar_dir(revision) / f"{kind}.mp4"
    except KeyError:
        raise HTTPException(404) from None
    if not f.exists():
        raise HTTPException(404)
    stills = store.home() / "stills"
    stills.mkdir(exist_ok=True)
    png = stills / f"{revision}-{kind}.png"
    if not png.exists():
        from .clips import load_clip
        frames, _ = load_clip(f, 4)
        frames[len(frames) // 2].save(png, "PNG")
    return FileResponse(png, media_type="image/png")


@app.post("/api/export")
def start_export(body: ExportIn) -> dict:
    return jobs.start("export", lambda p: service.do_export(body.port, p), serial=True).to_json()


@app.post("/api/packs")
def start_build(body: BuildIn) -> dict:
    try:
        known = (store.avatar_dir(body.avatar) / "manifest.json").exists()
    except KeyError:
        known = False
    if not known:
        raise HTTPException(404, "no such avatar export")
    if body.style not in STYLES or body.palette not in PALETTES:
        raise HTTPException(400, "unknown style or palette")
    spec = BuildSpec(body.board, [LevelSpec(**lv.model_dump()) for lv in body.levels],
                     style=body.style, palette=body.palette)
    key = spec.key(body.avatar)
    if service.pack_path(body.avatar, spec).exists():
        return {"id": None, "state": "done", "result": key, "progress": 1.0, "kind": "build",
                "message": "cached", "error": None}
    return jobs.start("build", lambda p: service.do_build(body.avatar, spec, p, check=False)).to_json()


@app.get("/api/packs/{key}")
def get_pack(key: str):
    if not key.isalnum():
        raise HTTPException(400)
    f = store.packs_root() / f"{key}.bin"
    if not f.exists():
        raise HTTPException(404)
    return Response(f.read_bytes(), media_type="application/octet-stream")


@app.post("/api/flash")
def start_flash(body: FlashIn) -> dict:
    if not (store.packs_root() / f"{body.key}.bin").exists():
        raise HTTPException(404, "build the pack first")
    return jobs.start("flash", lambda p: service.do_flash(body.key, body.port, p), serial=True).to_json()


class InstallIn(BaseModel):
    port: str
    board: str
    erase: bool = False


class TokenIn(BaseModel):
    port: str
    token: str


class PortIn(BaseModel):
    port: str


@app.get("/api/setup")
def setup(port: str | None = None) -> dict:
    if not jobs.serial_lock.acquire(timeout=0.2):
        raise HTTPException(409, "the USB port is busy with another job")
    try:
        return service.setup_status(port)
    finally:
        jobs.serial_lock.release()


@app.post("/api/identify")
def start_identify(body: PortIn) -> dict:
    return jobs.start("identify", lambda p: firmware.identify(body.port).to_json(), serial=True).to_json()


@app.post("/api/install")
def start_install(body: InstallIn) -> dict:
    board = board_by_id(body.board)
    return jobs.start("install", lambda p: firmware.install(body.port, board, body.erase, p), serial=True).to_json()


@app.post("/api/token")
def token(body: TokenIn) -> dict:
    with jobs.serial_lock:
        try:
            firmware.set_token(body.port, body.token)
        except (ValueError, device.DeviceError, TimeoutError) as e:
            raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/api/jobs/{job_id}")
def job(job_id: str) -> dict:
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404)
    return j.to_json()


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")


def run(host: str = "127.0.0.1", port: int = 8642, open_browser: bool = True) -> None:
    import uvicorn
    url = f"http://{host}:{port}/"
    print(f"muse-ascii dashboard: {url}")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")
