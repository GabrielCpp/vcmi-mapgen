"""Where the obelisks stand: one near each home on the side of the other seats, then one per
seat on the way between those, so a hero who tours them all uncovers the puzzle in time."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.reading.effort import EffortMap, effort_map
from vcmi_mapgen.core.reading.routes import RouteMap, Spot, there_and_back
from vcmi_mapgen.core.reading.tour import Tour, cheapest_tour

PER_SEAT = 2
PUZZLE_DAYS = 100
HOME_DAYS = (3, 7)
APART = 3

type Days = NDArray[np.float64]
type Mask = NDArray[np.bool_]
type Stand = Callable[[Sequence[int]], int | None]


def _least(days: Days) -> Days:
    return cast(Days, np.min(days, axis=0))


def open_tiles(days: Days, free: Mask) -> Mask:
    """The ``free`` tiles every seat reaches, or those a seat reaches when no tile is reached
    by all. ``days`` holds one row per seat and one column per tile."""
    reached = np.isfinite(days)
    shared = cast(Mask, free & np.all(reached, axis=0))
    return shared if np.any(shared) else free & np.any(reached, axis=0)


def _crowded(near: Days) -> Days:
    return cast(Days, np.maximum(APART - near, 0))


def home_order(days: Days, seat: int, legs: Sequence[Days], tiles: NDArray[np.int64]) -> list[int]:
    """``tiles`` for the obelisk of ``seat``, the best first: those no other seat reaches
    sooner, ``HOME_DAYS`` from its home and ``APART`` days from the obelisks of ``legs``, the
    cheapest one for the other seats ahead. A tile that misses a condition comes after."""
    here = days[:, tiles]
    own = cast(Days, here[seat])
    lost = own > _least(here)
    low, high = HOME_DAYS
    off = cast(Days, np.maximum(low - own, 0) + np.maximum(own - high, 0))
    others = cast(Days, np.sum(here, axis=0) - own)
    return _sorted(tiles, (others, off, _crowded(_nearest(legs, tiles)), lost))


def shared_order(
    days: Days, legs: Sequence[Days], added: Days, spare: float, tiles: NDArray[np.int64]
) -> list[int]:
    """``tiles`` for an obelisk no seat owns, the best first: those which add at most ``spare``
    days to the slowest tour, then those ``APART`` days from every home and from each obelisk
    of ``legs``, the farthest from any obelisk ahead. ``added`` holds the days each tile
    adds."""
    near = _nearest(legs, tiles)
    over = cast(Days, np.maximum(added[tiles] - spare, 0))
    crowded = _crowded(np.minimum(near, _least(days[:, tiles])))
    return _sorted(tiles, (-near, crowded, over))


def added_days(walk: Sequence[Days], stops: Sequence[int]) -> Days:
    """The days each tile adds to a tour it joins where it costs the least. ``walk`` holds the
    days out of the home, then out of each of ``stops``, the tiles in the order of the tour."""
    ways: list[Days] = [walk[-1]]
    for before, after, stop in zip(walk, walk[1:], stops, strict=False):
        ways.append(before + after - cast(float, before[stop]))
    return _least(np.stack(ways))


def _nearest(legs: Sequence[Days], tiles: NDArray[np.int64]) -> Days:
    if not legs:
        return np.full(len(tiles), np.inf)
    return _least(np.stack([leg[tiles] for leg in legs]))


def _sorted(tiles: NDArray[np.int64], keys: Sequence[NDArray[np.generic]]) -> list[int]:
    return cast(list[int], tiles[np.lexsort((tiles, *keys))].tolist())


def tours(
    seats: Sequence[EffortMap], maps: Sequence[EffortMap], stops: Sequence[int]
) -> list[Tour | None]:
    """The tour each of ``seats`` makes over ``stops``, None for a seat that cannot visit them
    all. ``maps`` holds the effort map out of each stop."""
    at = list(stops)
    levels = sorted(seats[0].days)
    walk = np.array([[em.days[c][at] for em in maps] for c in levels])
    toll = [seats[0].toll[c] for c in levels]
    return [cheapest_tour(np.array([em.days[c][at] for c in levels]), walk, toll) for em in seats]


def _slowest_added(
    seats: Sequence[EffortMap],
    maps: Sequence[EffortMap],
    stops: Sequence[int],
    found: Sequence[Tour | None],
) -> Days:
    done = [(tour.days, seat, tour) for seat, tour in enumerate(found) if tour is not None]
    if not done:
        return _least(np.stack([em.totals() for em in maps]))
    _days, seat, tour = max(done, key=lambda d: d[:2])
    level = sorted(seats[seat].days)[tour.row]
    walk = [seats[seat].days[level], *(maps[i].days[level] for i in tour.stops)]
    return added_days(walk, [stops[i] for i in tour.stops])


def spare_days(found: Sequence[Tour | None], left: int) -> float:
    """The days the next of the ``left`` obelisks still to stand may add to a tour: its share of
    half the days the slowest of ``found`` leaves of ``PUZZLE_DAYS``, the other half kept for
    the fog."""
    slowest = max((t.days for t in found if t is not None), default=PUZZLE_DAYS)
    return max(PUZZLE_DAYS - slowest, 0) / 2 / left


def walked(
    route: RouteMap, homes: Sequence[Sequence[Spot]], toll: Sequence[int]
) -> tuple[RouteMap, list[EffortMap]]:
    """The route the tours follow and the effort map of each of ``homes`` on it: the ways a
    hero also walks back, or all of ``route`` when those leave the seats no shared tile. A
    hero must leave each obelisk for the next, so a place with no way back ends the tour."""
    back = there_and_back(route)
    seats = [effort_map(back, spots, toll) for spots in homes]
    farthest = cast(Days, np.stack([em.totals() for em in seats]).max(axis=0))
    if math.isfinite(cast(float, farthest.min())):
        return back, seats
    return route, [effort_map(route, spots, toll) for spots in homes]


def stand_obelisks(
    seats: Sequence[EffortMap],
    free: Mask,
    stand: Stand,
    leg: Callable[[int], EffortMap],
) -> list[int | None]:
    """Stand ``PER_SEAT`` obelisks per seat with ``stand``, which takes the tiles in order and
    returns the tile of the door, None when none has room. ``leg`` is the effort map out of a
    tile. Returns the days each seat spends to visit them all."""
    days = np.stack([em.totals() for em in seats])
    tiles = np.flatnonzero(open_tiles(days, free))
    maps: list[EffortMap] = []
    legs: list[Days] = []
    stops: list[int] = []

    def add(order: list[int]) -> None:
        door = stand(order)
        if door is not None:
            maps.append(leg(door))
            legs.append(maps[-1].totals())
            stops.append(door)

    for seat in range(len(seats)):
        add(home_order(days, seat, legs, tiles))
    for left in range((PER_SEAT - 1) * len(seats) if maps else 0, 0, -1):
        found = tours(seats, maps, stops)
        added = _slowest_added(seats, maps, stops, found)
        add(shared_order(days, legs, added, spare_days(found, left), tiles))
    return [None if t is None else t.days for t in tours(seats, maps, stops)]
