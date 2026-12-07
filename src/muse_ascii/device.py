"""Finding a Muse Gadget on USB and talking to its console.

The console takes lines that start with '>' and answers with lines that start with '@'
(for example '>status' -> '@status {json}'). Opening the port keeps DTR and RTS low, so the
board is not reset.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import serial
from serial.tools import list_ports

ESPRESSIF_VID = 0x303A


class DeviceError(RuntimeError):
    pass


class PortBusy(DeviceError):
    pass


@dataclass
class DeviceInfo:
    port: str
    serial_number: str | None
    busy: bool = False
    board: str | None = None
    name: str | None = None
    firmware: str | None = None
    paired: bool | None = None
    link: str | None = None
    wifi: str | None = None
    error: str | None = None

    def to_json(self) -> dict:
        return dict(self.__dict__)


def open_serial(port: str, timeout: float = 0.1) -> serial.Serial:
    s = serial.Serial()
    s.port = port
    s.baudrate = 115200
    s.timeout = timeout
    s.dtr = False
    s.rts = False
    try:
        s.open()
    except serial.SerialException as e:
        text = str(e)
        if "Access" in text or "denied" in text or "Acesso" in text or "busy" in text or "PermissionError" in text:
            raise PortBusy(f"{port} is in use by another program (a serial monitor, or a daemon holding it). "
                           "Close it and try again.") from e
        raise DeviceError(f"can't open {port}: {e}") from e
    return s


class Console:
    """Line-oriented access to the gadget's USB console."""

    def __init__(self, port: str | None = None, ser=None):
        self.port = port
        self.ser = ser if ser is not None else open_serial(port)
        self.buf = b""
        self.log: list[str] = []

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def write_line(self, cmd: str) -> None:
        if "\r" in cmd or "\n" in cmd:
            raise ValueError("a console command can't contain a line break")
        self.ser.write(b"\n>" + cmd.encode() + b"\n")
        self.ser.flush()

    def read_line(self, deadline: float) -> str | None:
        while True:
            i = self.buf.find(b"\n")
            if i >= 0:
                line, self.buf = self.buf[:i], self.buf[i + 1:]
                text = line.decode("utf-8", "replace").rstrip("\r")
                self.log.append(text)
                del self.log[:-200]
                return text
            if time.monotonic() >= deadline:
                return None
            chunk = self.ser.read(4096)
            if chunk:
                self.buf += chunk

    def wait_for(self, prefix: str, timeout: float = 5.0, errors: tuple[str, ...] = ()) -> str:
        """The rest of the next line containing `prefix`; DeviceError on a line with an error tag."""
        deadline = time.monotonic() + timeout
        while True:
            line = self.read_line(deadline)
            if line is None:
                raise TimeoutError(f"no {prefix!r} within {timeout:g} s")
            for tag in errors:
                at = line.find(tag)
                if at >= 0:
                    raise DeviceError(line[at:])
            at = line.find(prefix)
            if at >= 0:
                return line[at + len(prefix):]

    def command(self, cmd: str, prefix: str, timeout: float = 5.0, errors: tuple[str, ...] = ()) -> str:
        self.write_line(cmd)
        return self.wait_for(prefix, timeout, errors)

    def json_command(self, cmd: str, prefix: str, timeout: float = 5.0, errors: tuple[str, ...] = ()) -> dict:
        return json.loads(self.command(cmd, prefix + " ", timeout, errors))

    def status(self, timeout: float = 4.0) -> dict:
        for _ in range(2):
            try:
                return self.json_command("status", "@status", timeout)
            except (TimeoutError, ValueError):
                continue
        raise DeviceError("the board didn't answer >status: is it running Muse Gadget firmware?")


def candidate_ports() -> list:
    return [p for p in list_ports.comports() if p.vid == ESPRESSIF_VID]


def describe(port: str, serial_number: str | None = None) -> DeviceInfo:
    info = DeviceInfo(port, serial_number)
    try:
        with Console(port) as c:
            st = c.status()
    except PortBusy as e:
        info.busy, info.error = True, str(e)
        return info
    except (DeviceError, OSError) as e:
        info.error = str(e)
        return info
    dev = st.get("device", {})
    info.board = st.get("board")
    info.name = dev.get("name")
    info.firmware = dev.get("fw")
    info.paired = dev.get("link", {}).get("paired")
    info.link = dev.get("link", {}).get("state")
    info.wifi = dev.get("wifi", {}).get("state")
    return info


def port_mac(port: str) -> str | None:
    """The USB serial number behind a port: on the ESP32-S3's own USB, its MAC."""
    for p in candidate_ports():
        if p.device == port:
            return p.serial_number
    return None


def find_devices() -> list[DeviceInfo]:
    return [describe(p.device, p.serial_number) for p in candidate_ports()]


def pick_device(port: str | None = None) -> DeviceInfo:
    """The one gadget to work with: the given port, or the only Muse gadget on USB."""
    if port:
        info = describe(port)
        if info.busy:
            raise PortBusy(info.error)
        if info.error:
            raise DeviceError(info.error)
        return info
    found = [d for d in find_devices() if d.board or d.busy]
    ready = [d for d in found if d.board]
    if len(ready) == 1:
        return ready[0]
    if not ready and any(d.busy for d in found):
        raise PortBusy(next(d.error for d in found if d.busy))
    if not ready:
        raise DeviceError("no Muse gadget found on USB (Espressif USB port answering >status)")
    raise DeviceError("several gadgets found: pass --port (" + ", ".join(d.port for d in ready) + ")")
