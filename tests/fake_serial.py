"""A stand-in for the gadget's serial console: answers commands like the firmware does."""
from __future__ import annotations

import base64
import json
import zlib


class FakeGadget:
    def __init__(self, clips: dict[int, bytes], coverage: int, still_synced: bool = False,
                 corrupt_once_at: int | None = None):
        self.clips = clips
        self.coverage = coverage
        self.still_synced = still_synced
        self.source = "builtin"
        self.out = b""
        self.inbuf = b""
        self.corrupt_once_at = corrupt_once_at
        self.commands: list[str] = []

    # pyserial-ish surface
    def write(self, data: bytes) -> None:
        self.inbuf += data
        while b"\n" in self.inbuf:
            line, self.inbuf = self.inbuf.split(b"\n", 1)
            line = line.strip()
            if line.startswith(b">"):
                self.handle(line[1:].decode())

    def flush(self) -> None:
        pass

    def read(self, n: int) -> bytes:
        chunk, self.out = self.out[:n], self.out[n:]
        return chunk

    def close(self) -> None:
        pass

    def say(self, line: str) -> None:
        self.out += line.encode() + b"\n"

    def handle(self, cmd: str) -> None:
        self.commands.append(cmd)
        if cmd == "status":
            self.say('@status ' + json.dumps({"board": "Waveshare ESP32-S3-Touch-AMOLED-1.8", "device": {
                "name": "MuseGadget-ABCDEF", "fw": "1.0.0", "link": {"paired": True, "state": "Online"},
                "wifi": {"state": "connected"}}}))
        elif cmd == "wake":
            self.say("@wake")
        elif cmd.startswith("avatar.source="):
            self.source = cmd.split("=", 1)[1]
        elif cmd == "avatar.refresh":
            if self.source == "personal":
                self.still_synced = True
        elif cmd == "avatar":
            self.say("@avatar " + json.dumps({"source": self.source,
                                              "status": "Up to date" if self.still_synced else "Updating",
                                              "completed_refreshes": int(self.still_synced)}))
        elif cmd == "avatar.assets":
            if not self.still_synced:
                self.say("@avatar_export_error refresh_still_first mode_1")
            else:
                self.say("@avatar_assets " + json.dumps({"source": "rev123", "coverage": self.coverage}))
        elif cmd.startswith("avatar.asset="):
            kind, off = (int(x) for x in cmd.split("=", 1)[1].split(","))
            data = self.clips[kind][off:off + 4096]
            sent = data
            if self.corrupt_once_at == off:
                self.corrupt_once_at = None
                sent = data[:-1] + bytes([data[-1] ^ 0xFF]) if data else data
            status = 206 if len(data) == 4096 else 416
            self.say("@avatar_asset " + json.dumps({"kind": kind, "offset": off, "len": len(data),
                                                    "crc": zlib.crc32(data), "status": status}))
            for i in range(0, len(sent), 600):
                self.say("@avatar_bytes " + base64.b64encode(sent[i:i + 600]).decode())
            self.say("@avatar_end")
