"""Tests for standing the buildings a home kept room for."""

from __future__ import annotations

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.site import LevelField, SiteZone, ZoneSite
from vcmi_mapgen.core.planning.rooms import HomeLand, HomeRoom, home_pools, home_rooms
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.reading.supply import SUPPLY
from vcmi_mapgen.core.steps.gameplay.home_rooms import stand_home_rooms

SIDE = 24
NONE: frozenset[Tile] = frozenset()


def _home(catalog: Catalog) -> tuple[ZoneSite, tuple[HomeRoom, ...]]:
    ts = frozenset((x, y) for x in range(SIDE) for y in range(SIDE))
    rim = frozenset((x, y) for x, y in ts if x in (0, SIDE - 1) or y in (0, SIDE - 1))
    web = frozenset((x, 12) for x in range(1, SIDE - 1))
    ground = [[int(Terrain.GRASS)] * SIDE for _ in range(SIDE)]
    land = HomeLand(ts, web, NONE, NONE, rim, NONE, (12, 12), ground)
    rooms, prot = home_rooms(catalog, land, home_pools(catalog, "grass"))
    stats = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
    zone = SiteZone("grass", stats, ts, NONE, prot, ts, ts)
    site = ZoneSite(catalog, 1, zone, LevelField.build(0, ground, []), 3)
    site.lf.avoid = frozenset[Tile]().union(*(r.room.cells for r in rooms))
    return site, rooms


def test_every_kept_building_stands_at_its_room(catalog: Catalog) -> None:
    """Defect caught: the plan keeps a room that placement then refuses."""
    site, rooms = _home(catalog)
    key = (0, (12, 12))
    stood = stand_home_rooms({key: (site, rooms)}, lambda _role: 1)
    assert stood == {(key, r.role) for r in rooms}
    built = {(o.x, o.y) for o in site.objs if o.purpose in (Purpose.MINE, Purpose.OBELISK)}
    assert built == {r.room.anchor for r in rooms}


def test_no_home_gets_an_obelisk_another_home_has_no_room_for(catalog: Catalog) -> None:
    """Defect caught: the only obelisk near a home stands beside one player's town."""
    site, rooms = _home(catalog)
    other, theirs = _home(catalog)
    short = tuple(r for r in theirs if r.role != Purpose.OBELISK)
    homes = {(0, (12, 12)): (site, rooms), (1, (12, 12)): (other, short)}
    stood = stand_home_rooms(homes, lambda _role: 1)
    assert {role for _key, role in stood} == set(SUPPLY)
