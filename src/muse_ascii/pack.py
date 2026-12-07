"""The ASCII avatar pack: the binary the gadget's renderer maps from its ota_1 partition.

Format v1 (docs/pack-format.md). Little endian; offsets from the pack start, 4-byte aligned.

  header  12 B : "ASCP", u16 version=1, u16 canvas, u16 level count, u16 0
  level   36 B : u16 cell, cols, rows, glyph count, u32 glyph offset,
                 2 x { u16 frames, u16 fps (bit 15 = ping-pong), u32 offsets offset, u32 data offset }
  glyphs       : u8 alpha [glyphs][cell*cell], darkest first
  offsets      : u32 [frames + 1], in u16 units from the data offset
  data         : u16 cells, run-length coded: 0x0NNN = NNN empty cells, else glyph+1 << 12 | RGB444
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

MAGIC = b"ASCP"
VERSION = 1
HEADER = struct.Struct("<4sHHHH")
LEVEL = struct.Struct("<HHHHI")
CLIP = struct.Struct("<HHII")
LEVEL_SIZE = LEVEL.size + 2 * CLIP.size   # 36
PINGPONG = 0x8000
MAX_RUN = 0xFFF
IDLE, WORKING = 0, 1


class BadPack(ValueError):
    pass


class PackTooLarge(ValueError):
    pass


def rle_encode(cells: np.ndarray) -> list[int]:
    out: list[int] = []
    run = 0
    for v in np.asarray(cells, np.uint16).ravel().tolist():
        if v >> 12 == 0:
            run += 1
            if run == MAX_RUN:
                out.append(run)
                run = 0
        else:
            if run:
                out.append(run)
                run = 0
            out.append(v)
    if run:
        out.append(run)
    return out


def rle_decode(words, n: int) -> np.ndarray:
    out = np.zeros(n, np.uint16)
    i = 0
    for w in words:
        w = int(w)
        if w >> 12 == 0:
            i += w
        else:
            if i < n:
                out[i] = w
            i += 1
        if i >= n:
            break
    return out


@dataclass
class Clip:
    frames: np.ndarray            # [n, rows, cols] uint16 cell codes
    fps: int
    pingpong: bool = False


@dataclass
class Level:
    cell: int
    glyphs: np.ndarray            # [count, cell, cell] uint8 alpha
    clips: list[Clip]             # idle, then optionally working

    @property
    def rows(self) -> int:
        return int(self.clips[0].frames.shape[1])

    @property
    def cols(self) -> int:
        return int(self.clips[0].frames.shape[2])


@dataclass
class ParsedClip:
    count: int
    fps: int
    pingpong: bool
    offsets: np.ndarray
    data: np.ndarray


@dataclass
class ParsedLevel:
    cell: int
    cols: int
    rows: int
    glyphs: np.ndarray
    clips: list[ParsedClip] = field(default_factory=list)


@dataclass
class Pack:
    canvas: int
    levels: list[ParsedLevel]
    size: int


def build_pack(canvas: int, levels: list[Level], capacity: int | None = None) -> bytes:
    if not levels:
        raise ValueError("a pack needs at least one level")
    blobs: list[bytes] = []
    pos = HEADER.size + LEVEL_SIZE * len(levels)

    def put(b: bytes) -> int:
        nonlocal pos
        pad = (-pos) % 4
        if pad:
            blobs.append(b"\0" * pad)
            pos += pad
        off = pos
        blobs.append(b)
        pos += len(b)
        return off

    tables = []
    for lv in levels:
        g = np.asarray(lv.glyphs, np.uint8)
        if g.shape[1:] != (lv.cell, lv.cell):
            raise ValueError("glyph masks must be cell x cell")
        goff = put(g.tobytes())
        entries = []
        for clip in lv.clips[:2]:
            f = np.asarray(clip.frames, np.uint16)
            if f.shape[1:] != (lv.rows, lv.cols):
                raise ValueError("every clip of a level has the same grid")
            stream: list[int] = []
            offs = []
            for frame in f:
                offs.append(len(stream))
                stream += rle_encode(frame)
            offs.append(len(stream))
            oo = put(np.asarray(offs, "<u4").tobytes())
            dd = put(np.asarray(stream, "<u2").tobytes())
            fps = (int(clip.fps) & 0x7FFF) | (PINGPONG if clip.pingpong else 0)
            entries.append(CLIP.pack(len(f), fps, oo, dd))
        if len(entries) == 1:
            entries.append(entries[0])       # no working clip: it plays the idle one
        tables.append(LEVEL.pack(lv.cell, lv.cols, lv.rows, len(g), goff) + b"".join(entries))
    pad = (-pos) % 4
    if pad:
        blobs.append(b"\0" * pad)
        pos += pad
    data = HEADER.pack(MAGIC, VERSION, canvas, len(levels), 0) + b"".join(tables) + b"".join(blobs)
    if capacity is not None and len(data) > capacity:
        raise PackTooLarge(f"pack is {len(data)} bytes, the slot holds {capacity}")
    return data


def parse_pack(data: bytes) -> Pack:
    if len(data) < HEADER.size:
        raise BadPack("too short")
    magic, version, canvas, n, _ = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise BadPack("not an ASCII avatar pack")
    if version != VERSION:
        raise BadPack(f"pack version {version}, this reads {VERSION}")
    levels = []
    for i in range(n):
        base = HEADER.size + LEVEL_SIZE * i
        cell, cols, rows, ng, goff = LEVEL.unpack_from(data, base)
        glyphs = np.frombuffer(data, np.uint8, ng * cell * cell, goff).reshape(ng, cell, cell)
        lv = ParsedLevel(cell, cols, rows, glyphs)
        for c in range(2):
            count, fps, oo, dd = CLIP.unpack_from(data, base + LEVEL.size + CLIP.size * c)
            offs = np.frombuffer(data, "<u4", count + 1, oo)
            words = np.frombuffer(data, "<u2", int(offs[-1]), dd)
            lv.clips.append(ParsedClip(count, fps & 0x7FFF, bool(fps & PINGPONG), offs, words))
        levels.append(lv)
    return Pack(canvas, levels, len(data))


def decode_frame(pk: Pack, level: int, clip: int, frame: int) -> np.ndarray:
    lv = pk.levels[level]
    c = lv.clips[clip]
    words = c.data[c.offsets[frame]:c.offsets[frame + 1]]
    return rle_decode(words, lv.rows * lv.cols).reshape(lv.rows, lv.cols)
