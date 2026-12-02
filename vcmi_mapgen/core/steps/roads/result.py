"""RoadsStep's result."""

from __future__ import annotations

from dataclasses import dataclass

from vcmi_mapgen.core.model import Tile


@dataclass(frozen=True, slots=True)
class SeatGift:
    """One map event on a road: the ``seat`` it pays, the ``level`` and ``tile`` it stands on and
    the hero power it pays."""

    seat: int
    level: int
    tile: Tile
    pay: int


@dataclass(frozen=True, slots=True)
class RoadsResult:
    """The seat gifts the roads step placed, and in ``none`` the seats owed a gift that found
    no road tile."""

    gifts: tuple[SeatGift, ...] = ()
    none: tuple[int, ...] = ()
