"""Tests for reading one level as the ground a hero walks."""

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model import Garrison, MapState, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.reading.ground import read_ground


def test_the_tile_a_hero_crosses_a_garrison_on_is_a_passage(catalog: Catalog) -> None:
    """Defect caught: a road lifts the tree beside a gate and opens a way round it."""
    ident = catalog.by_context(PlacementContext.CHOKEPOINT_HORIZONTAL, "grass")[0]
    gate = PlacedObject.at(ident, (6, 6), purpose=Purpose.GUARD, payload=Garrison(()))
    state = MapState(size=12, terrain={0: [[Terrain.GRASS] * 12 for _ in range(12)]}, objs=[gate])
    ground = read_ground(catalog, state, 0)
    assert ground is not None
    crossed = {t for t, role in gate.footprint.at(6, 6) if role.interactive}
    assert crossed
    assert ground.passages == crossed
    assert crossed <= ground.walk
