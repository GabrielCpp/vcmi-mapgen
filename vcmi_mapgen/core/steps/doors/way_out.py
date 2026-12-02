"""The way out of a short land: a door from a seat's land to neutral land takes a weaker
guard when the seat's own land is smaller than the mean seat's."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.steps.doors.guards import PLAYER_DOOR_TRAVEL, reached
from vcmi_mapgen.core.steps.terrain_gen.result import PlannedDoor, TerritoryPlan

MAX_EASE = 2


def seat_lands(plan: TerritoryPlan, opened: AbstractSet[int]) -> dict[int, frozenset[int]]:
    """The territories each seat walks in: its own and those it reaches from them through
    the ``opened`` doors."""
    seats = sorted({o for o in plan.owners if o is not None})
    return {
        seat: reached(plan, opened, {t for t, o in enumerate(plan.owners) if o == seat})
        for seat in seats
    }


@dataclass(frozen=True, slots=True)
class WayOut:
    """What one level needs to ease its ways out: the seat each territory of a seat's land
    belongs to, each seat's land over the mean seat's, the guard tolls and the days."""

    seat_of: Mapping[int, int]
    ratio: Mapping[int, float]
    toll: Sequence[int]
    days: int

    @classmethod
    def of(
        cls,
        plan: TerritoryPlan,
        areas: Mapping[int, int],
        opened: AbstractSet[int],
        toll: Sequence[int],
        days: int,
    ) -> WayOut:
        lands = seat_lands(plan, opened)
        tiles = {s: sum(areas.get(t, 0) for t in land) for s, land in lands.items()}
        mean = sum(tiles.values()) / max(1, len(tiles))
        ratio = {s: n / mean if mean else 1.0 for s, n in tiles.items()}
        seat_of = {t: s for s, land in sorted(lands.items(), reverse=True) for t in land}
        return cls(seat_of, ratio, tuple(toll), days)

    def seat(self, door: PlannedDoor) -> int | None:
        """The seat whose land the door leads out of to neutral land, None for any other
        door."""
        sides = [self.seat_of.get(t) for t in door.territories]
        held = [s for s in sides if s is not None]
        return held[0] if len(held) == 1 else None

    def level(self, door: PlannedDoor, drawn: int) -> int:
        """The guard level of ``door`` given the ``drawn`` one: the drawn level, or for a
        way out of a short land the strongest level up to it whose toll fits the days the
        land's share of the mean leaves, never more than ``MAX_EASE`` levels down."""
        seat = self.seat(door)
        if seat is None or self.ratio[seat] >= 1:
            return drawn
        budget = (self.days - PLAYER_DOOR_TRAVEL) * self.ratio[seat]
        top = min(drawn, len(self.toll) - 1)
        fits = [lv for lv in range(1, top + 1) if self.toll[lv] <= budget]
        return min(drawn, max(max(fits, default=1), drawn - MAX_EASE, 1))
