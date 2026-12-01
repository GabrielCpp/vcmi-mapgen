"""SetsStep's result."""

from __future__ import annotations

from dataclasses import dataclass, field

from vcmi_mapgen.core.model import PlacedObject


@dataclass(frozen=True, slots=True)
class PlacedSet:
    """One complete set on the map: its name, the pickup of each part and the effort band of
    the slot each part stands on."""

    name: str
    parts: tuple[PlacedObject, ...]
    bands: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class SeatDecider:
    """The decider one seat's slot holds: the player, the pickup, the days of walking from
    its home and the strength of the guard in front of it."""

    seat: int
    prize: PlacedObject
    days: int
    front: float


@dataclass(frozen=True, slots=True)
class PlacedDecider:
    """The decider the map carries: its name and one prize per seat. A map with none has no
    name, and ``why`` says what stopped the deal."""

    name: str = ""
    seats: tuple[SeatDecider, ...] = ()
    why: str = ""


@dataclass
class SetsResult:
    """The sets the map carries, how many held slots took a fallback prize or stayed empty,
    and the decider deal."""

    sets: list[PlacedSet] = field(default_factory=list)
    filled: int = 0
    empty: int = 0
    decider: PlacedDecider = field(default_factory=PlacedDecider)
