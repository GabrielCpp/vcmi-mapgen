"""Where the body of one obelisk may stand, with the real catalog."""

from __future__ import annotations

from dataclasses import replace

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.site import LevelField, SiteZone
from vcmi_mapgen.core.planning.finished import FinishedLevel
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.core.steps.obelisk.stand import Stander

SIZE = 12
AREA = frozenset((x, y) for x in range(SIZE) for y in range(SIZE))


def _level(catalog: Catalog, priors: Priors, kept: frozenset[Tile]) -> FinishedLevel:
    grid = [[int(Terrain.GRASS)] * SIZE for _ in range(SIZE)]
    name = catalog.terrain_name(Terrain.GRASS)
    web = frozenset((x, SIZE - 1) for x in range(SIZE))
    zone = SiteZone(name, priors.gameplay[0][name], AREA, frozenset(), web, AREA - web, AREA)
    lf = LevelField.build(0, grid, [])
    return FinishedLevel(0, grid, [], dict.fromkeys(AREA, 1), {1: zone}, lf, kept)


def _door(catalog: Catalog, level: FinishedLevel, tiles: list[Tile]) -> Spot | None:
    return Stander(catalog, {0: level}, {0: AREA}, 3).stand([Spot(0, x, y) for x, y in tiles])


def test_an_obelisk_overhangs_a_way_but_shuts_none(catalog: Catalog, priors: Priors) -> None:
    level = _level(catalog, priors, AREA - {(6, 5)})
    assert _door(catalog, level, [(5, 5), (6, 5)]) == Spot(0, 6, 5)


def test_a_crowded_level_keeps_the_last_ways_alone(catalog: Catalog, priors: Priors) -> None:
    crowded = replace(_level(catalog, priors, AREA), last=AREA - {(6, 5)})
    assert _door(catalog, crowded, [(5, 5), (6, 5)]) == Spot(0, 6, 5)
