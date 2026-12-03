"""Derive `MapConditions` from the generated terrain grid and zone plan."""

from __future__ import annotations

from vcmi_mapgen.core.grid.components import components
from vcmi_mapgen.core.grid.reach import STEPS4
from vcmi_mapgen.core.model import MapState, Tile
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.context import MapConditions
from vcmi_mapgen.core.placement.water import SEA_ZONE_MIN_AREA
from vcmi_mapgen.core.planning.zone_plan import ZonePlan

_RING8: tuple[tuple[int, int], ...] = (
    (-1, -1),
    (0, -1),
    (1, -1),
    (-1, 0),
    (1, 0),
    (-1, 1),
    (0, 1),
    (1, 1),
)


def navigable_sea_tiles(grid: list[list[Terrain]]) -> frozenset[Tile]:
    """Surface water tiles belonging to a 4-connected sea component of at least
    `SEA_ZONE_MIN_AREA` tiles."""
    water = {
        (x, y)
        for y, row in enumerate(grid)
        for x, terrain in enumerate(row)
        if terrain == Terrain.WATER
    }
    if len(water) < SEA_ZONE_MIN_AREA:
        return frozenset()
    labels = components(water, STEPS4)
    sizes: dict[int, int] = {}
    for cid in labels.values():
        sizes[cid] = sizes.get(cid, 0) + 1
    return frozenset(t for t, cid in labels.items() if sizes[cid] >= SEA_ZONE_MIN_AREA)


def read_conditions(map_state: MapState, plan: ZonePlan) -> MapConditions:
    """Inspect ``map_state`` and ``plan`` to compute the map's topological feature predicates."""
    has_subterrain = 1 in map_state.terrain
    grid0 = map_state.terrain.get(0)
    sea = navigable_sea_tiles(grid0) if grid0 is not None else frozenset[Tile]()
    coastal: set[tuple[int, int]] = set()
    if sea and 0 in plan.levels:
        for zid, zone in plan.levels[0].zones.items():
            if any((x + dx, y + dy) in sea for x, y in zone.ts for dx, dy in _RING8):
                coastal.add((0, zid))
    return MapConditions(
        has_navigable_sea=bool(sea),
        coastal_zids=frozenset(coastal),
        has_subterrain=has_subterrain,
        has_rivers=False,
    )
