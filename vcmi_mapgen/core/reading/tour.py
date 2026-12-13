"""The tour one hero makes to visit every object of a set, one after the other."""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.reading.effort_search import SLACK

type Days = NDArray[np.float64]

LONGEST_MOVED = 3


@dataclass(frozen=True, slots=True)
class Tour:
    """The whole ``days`` of a tour with its guards beaten, the row of its guard ceiling and
    the objects in the order the hero visits them."""

    days: int
    row: int
    stops: tuple[int, ...]


def cheapest_tour(first: Days, legs: Days, toll: Sequence[float]) -> Tour | None:
    """The cheapest tour, None when no hero completes one. A hero beats each guard level once,
    so each row of ``first`` and ``legs`` is one guard ceiling, ``toll`` its price.
    ``first[c, i]`` is the walk from home to object ``i`` and ``legs[c, i, j]`` the walk from
    object ``i`` to ``j``. The hero plans the whole tour: the walk to the nearest object left,
    then shortened while turning a stretch of it round or moving one helps."""
    tours: list[Tour] = []
    for row, price in enumerate(toll):
        days, stops = _nearest_next(cast(Days, first[row]), cast(Days, legs[row]))
        if math.isfinite(days):
            tours.append(Tour(round(price + days), row, stops))
    if not tours:
        return None
    best = min(tours, key=lambda t: t.days)
    days, stops = _shortened(cast(Days, first[best.row]), cast(Days, legs[best.row]), best.stops)
    return Tour(round(toll[best.row] + days), best.row, stops)


def _nearest_next(start: Days, walk: Days) -> tuple[float, tuple[int, ...]]:
    ahead = cast(Days, np.ceil(start - SLACK))
    left = np.ones(len(start), dtype=np.bool_)
    total = 0.0
    stops: list[int] = []
    for _ in range(len(start)):
        ahead = np.where(left, ahead, np.inf)
        stop = int(np.argmin(ahead))
        total += cast(float, ahead[stop])
        if not math.isfinite(total):
            return math.inf, ()
        stops.append(stop)
        left[stop] = False
        ahead = cast(Days, np.ceil(walk[stop] - SLACK))
    return total, tuple(stops)


def _shortened(start: Days, walk: Days, stops: tuple[int, ...]) -> tuple[float, tuple[int, ...]]:
    ahead = cast(list[float], np.ceil(start - SLACK).tolist())
    legs = cast(list[list[float]], np.ceil(walk - SLACK).tolist())

    def days(order: tuple[int, ...]) -> float:
        return ahead[order[0]] + sum(legs[a][b] for a, b in itertools.pairwise(order))

    best = (days(stops), stops) if stops else (0.0, stops)
    while True:
        shorter = min(((days(o), o) for o in _changed(best[1])), default=best)
        if shorter[0] >= best[0]:
            return best
        best = shorter


def _changed(stops: tuple[int, ...]) -> Iterator[tuple[int, ...]]:
    for a, b in itertools.combinations(range(len(stops) + 1), 2):
        stretch, rest = stops[a:b], stops[:a] + stops[b:]
        yield stops[:a] + stretch[::-1] + stops[b:]
        for k in range(len(rest) + 1 if b - a <= LONGEST_MOVED else 0):
            yield rest[:k] + stretch + rest[k:]
