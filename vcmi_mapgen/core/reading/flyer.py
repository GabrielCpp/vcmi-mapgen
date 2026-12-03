"""A seat whose hero flies from a set day. In the air the hero crosses rock, water and gates and
passes every guard on its way. It still fights the guard that covers the door it visits, and
the keeper on the prize. `lone_flyers` reads a map once per seat, with that seat alone flying."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.placement.keeper import keeper_strength
from vcmi_mapgen.core.placement.late import is_late
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.claimed import seat_days
from vcmi_mapgen.core.reading.development import Accounts, development
from vcmi_mapgen.core.reading.effort import Effort, EffortMap, Reach
from vcmi_mapgen.core.reading.effort_search import SLACK, search
from vcmi_mapgen.core.reading.homes import town_homes
from vcmi_mapgen.core.reading.routes import Spot

FLIGHT_DAY = 28
NO_GATE = -2


@dataclass(frozen=True, slots=True)
class Flight:
    """The day a hero first flies and the day share one straight step costs it in the air."""

    since: int
    step: float


@dataclass(frozen=True, slots=True)
class Flyer:
    """A seat that walks as ``walker`` and flies from day ``since``. ``air`` holds the days of
    flight from its homes to every tile."""

    walker: EffortMap
    air: NDArray[np.float64]
    since: int

    def ways(self, door: Spot) -> Sequence[Effort]:
        """The walker's way in, and the flown one: the flight to a tile beside ``door``, begun
        on the later of the flight day and the day the guard covering ``door`` falls."""
        walked = self.walker.ways(door)
        days = min((self.air.item(t) for t in self.walker.sides(door)), default=math.inf)
        if days == math.inf:
            return walked
        flat = self.walker.flat
        guard = flat.grid.guard.item(flat.index(door))
        whole = math.ceil(days - SLACK)
        wait = max(self.walker.toll[guard], self.since)
        return [*walked, Effort(days=whole, guard=guard, total=wait + whole)]


def flyer(walker: EffortMap, homes: Sequence[Spot], flight: Flight) -> Flyer:
    """``walker`` as a seat that also flies from ``homes`` by ``flight``."""
    grid = walker.flat.grid
    tiles = grid.cost.shape[0]
    sky = grid._replace(
        cost=np.full(tiles, flight.step),
        open=np.ones(tiles, dtype=np.bool_),
        water=np.zeros(tiles, dtype=np.bool_),
        guard=np.zeros(tiles, dtype=np.int64),
        gate=np.full(tiles, -1, dtype=np.int64),
        tent=np.full(tiles, -1, dtype=np.int64),
        dock=np.zeros(tiles, dtype=np.bool_),
    )
    sources = np.array([walker.flat.index(h) for h in homes], dtype=np.int64)
    best = search(sky, sources, 0, NO_GATE)
    return Flyer(walker, cast(NDArray[np.float64], best.reshape(-1, 4).min(axis=1)), flight.since)


@dataclass(frozen=True, slots=True)
class LoneFlyer:
    """One seat flying alone: every seat's development then, and the first day the flyer holds a
    late prize, None when it holds none."""

    accounts: Accounts
    late: int | None


def flight_of(catalog: Catalog) -> Flight:
    """Flight from FLIGHT_DAY, a flown step priced as the cheapest step the slowest hero walks."""
    pace = catalog.pace()
    return Flight(FLIGHT_DAY, min(pace.cost.values()) / pace.land)


def lone_flyers(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder, flight: Flight
) -> list[LoneFlyer]:
    """The map read once per seat of ``maps``, with that seat alone flying by ``flight``."""
    late = [o for o in state.objs if is_late(catalog, o.kind, o.payload)]
    out: list[LoneFlyer] = []
    for seat, homes in enumerate(town_homes(state)):
        seats: list[Reach] = [*maps]
        seats[seat] = flyer(maps[seat], homes, flight)
        days = [seat_days(seats, o, ladder, keeper_strength(catalog, o))[seat] for o in late]
        first = min((d for d in days if d is not None), default=None)
        out.append(LoneFlyer(development(catalog, state, seats, ladder), first))
    return out
