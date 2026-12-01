"""Where the grail lies: the tile every seat reaches on days as alike as the map allows."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.model import Identity, MapState, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.steps.grail.result import GrailSite

EDGE = 9


def ranked(days: NDArray[np.float64], size: int) -> list[int]:
    """The tiles every seat reaches, ``EDGE`` or more from each side of the map, the
    smallest gap between the first seat and the last first. Ties go to the tile farthest
    from its nearest seat, then to the lowest tile. ``days`` holds one row per seat and one
    column per tile, level by level in reading order, infinite where a seat does not reach.
    The game draws its own grail tile ``EDGE`` from each side, so the puzzle map has land
    to show around it."""
    if not days.shape[0]:
        return []
    tiles = np.arange(days.shape[1])
    x, y = tiles % size, (tiles // size) % size
    inner = (x >= EDGE) & (x < size - EDGE) & (y >= EDGE) & (y < size - EDGE)
    kept = tiles[inner & np.isfinite(days).all(axis=0)]
    first = cast(NDArray[np.float64], np.min(days[:, kept], axis=0))
    last = cast(NDArray[np.float64], np.max(days[:, kept], axis=0))
    return cast(list[int], kept[np.lexsort((kept, -first, last - first))].tolist())


def grail_site(
    identity: Identity, map_state: MapState, maps: Sequence[EffortMap]
) -> GrailSite | None:
    """The grail on the first ranked tile that is land under no object, with the days each
    seat of ``maps`` spends to stand on it. None when no seat plays or no such tile exists.
    A hero digs only on land that holds no object."""
    if not maps:
        return None
    days = np.stack([em.totals() for em in maps])
    for tile in ranked(days, map_state.size):
        spot = maps[0].flat.spot(tile)
        view = map_state.at(spot.level, spot.x, spot.y)
        if view.covers or view.blocking or view.terrain is None or not view.terrain.is_land:
            continue
        obj = PlacedObject.at(identity, (spot.x, spot.y), level=spot.level, purpose=Purpose.SPECIAL)
        if not map_state.conflicts(obj):
            return GrailSite(obj, tuple(int(d) for d in cast(list[float], days[:, tile].tolist())))
    return None
