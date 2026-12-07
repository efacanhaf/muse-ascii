"""ESP-IDF partition tables: 32-byte entries (magic 0xAA50), an optional MD5 row, 0xFF after."""
from __future__ import annotations

import struct
from dataclasses import dataclass

ENTRY = struct.Struct("<2sBBII16sI")
MAGIC = b"\xaa\x50"
MD5_MAGIC = b"\xeb\xeb"
APP, DATA = 0, 1
SUBTYPE_OTA_1 = 0x11


@dataclass(frozen=True)
class Partition:
    label: str
    type: int
    subtype: int
    offset: int
    size: int


def parse_partitions(blob: bytes) -> list[Partition]:
    parts = []
    for i in range(0, len(blob) - ENTRY.size + 1, ENTRY.size):
        magic, ptype, sub, off, size, label, _flags = ENTRY.unpack_from(blob, i)
        if magic == MD5_MAGIC or magic == b"\xff\xff":
            break
        if magic != MAGIC:
            raise ValueError(f"not a partition table (entry {i // ENTRY.size})")
        parts.append(Partition(label.split(b"\0")[0].decode("ascii", "replace"), ptype, sub, off, size))
    if not parts:
        raise ValueError("empty partition table")
    return parts


def find_ota1(parts: list[Partition]) -> Partition:
    for p in parts:
        if p.type == APP and p.subtype == SUBTYPE_OTA_1:
            return p
    raise LookupError("this firmware has no ota_1 partition for the pack")


def build_table(parts: list[Partition]) -> bytes:
    """A table as the IDF writes it (for tests and fixtures)."""
    out = b"".join(ENTRY.pack(MAGIC, p.type, p.subtype, p.offset, p.size,
                              p.label.encode().ljust(16, b"\0"), 0) for p in parts)
    return out + b"\xff" * 32
