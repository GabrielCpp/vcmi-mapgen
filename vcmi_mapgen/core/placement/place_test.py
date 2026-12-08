import random

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import CoverIndex
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.priors.gameplay import TerrainStats

_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
_REACH = frozenset((x, y) for x in range(8) for y in range(8))


def _target(catalog: Catalog, terrain: Terrain) -> PlaceTarget:
    ground = [[int(terrain)] * 8 for _ in range(8)]
    return PlaceTarget(catalog, [], CoverIndex([]), _REACH, random.Random(1), _ST, ground=ground)


def test_a_terrain_drawn_variant_stands_only_on_its_own_terrain(catalog: Catalog) -> None:
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=catalog.identity_of("avxcflv0"))
    assert not place_one(_target(catalog, Terrain.ROUGH), spec, 4, 4)
    assert place_one(_target(catalog, Terrain.LAVA), spec, 4, 4)
