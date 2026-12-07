"""The boards muse-ascii knows: screen, avatar size and shape, room for a pack."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from importlib import resources


@dataclass(frozen=True)
class Board:
    id: str
    name: str
    screen_w: int
    screen_h: int
    round: bool
    mask: str              # "circle" or "square": where avatar cells may be lit
    slot_bytes: int        # size of the ota_1 slot the pack goes to
    verified: bool
    talk: tuple | None = None    # mic icon: (LVGL align, x, y), from the SDK's board file
    aux: tuple | None = None     # power icon, or None when the board has no aux button

    @property
    def canvas(self) -> int:
        """The avatar's size on screen: the ring's inner circle, 2 * (min / 2 - 10)."""
        return 2 * (min(self.screen_w, self.screen_h) // 2 - 10)

    def to_json(self) -> dict:
        d = asdict(self)
        d["canvas"] = self.canvas
        return d


def load_boards() -> list[Board]:
    raw = json.loads(resources.files("muse_ascii").joinpath("boards.json").read_text(encoding="utf-8"))
    return [Board(b["id"], b["name"], b["screen"][0], b["screen"][1], b["round"], b["mask"],
                  b["slot_bytes"], b["verified"], tuple(b["talk"]) if b.get("talk") else None,
                  tuple(b["aux"]) if b.get("aux") else None) for b in raw["boards"]]


def board_by_id(board_id: str) -> Board:
    for b in load_boards():
        if b.id == board_id:
            return b
    raise KeyError(f"unknown board {board_id!r}")


def board_by_name(name: str) -> Board | None:
    """The catalog entry for the name a gadget reports in >status ('board')."""
    for b in load_boards():
        if b.name == name:
            return b
    for b in load_boards():   # the 1.75 and 1.75C share a driver and report one name
        if name and (b.name.startswith(name) or name.startswith(b.name)):
            return b
    return None
