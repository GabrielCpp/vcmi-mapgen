"""Unit tests for MapConditions derivation from terrain and zone plans."""

from __future__ import annotations

from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.planning.conditions import navigable_sea_tiles, read_conditions
from vcmi_mapgen.core.planning.zone_plan import ZonePlan


def test_navigable_sea_ignores_small_ponds() -> None:
    """Water patches smaller than SEA_ZONE_MIN_AREA do not count as navigable sea."""
    grid = [[Terrain.GRASS for _ in range(12)] for _ in range(12)]
    for y in range(4):
        for x in range(4):
            grid[y][x] = Terrain.WATER
    assert navigable_sea_tiles(grid) == frozenset()
    state = MapState(size=12, terrain={0: grid})
    cond = read_conditions(state, ZonePlan({}, ()))
    assert not cond.has_navigable_sea
    assert cond.coastal_zids == frozenset()


def test_navigable_sea_detects_large_water_body() -> None:
    """A connected water body of at least 50 tiles activates has_navigable_sea."""
    grid = [[Terrain.GRASS for _ in range(12)] for _ in range(12)]
    for y in range(8):
        for x in range(8):
            grid[y][x] = Terrain.WATER
    sea = navigable_sea_tiles(grid)
    assert len(sea) == 64
    state = MapState(size=12, terrain={0: grid})
    cond = read_conditions(state, ZonePlan({}, ()))
    assert cond.has_navigable_sea
