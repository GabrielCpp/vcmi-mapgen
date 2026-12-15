"""Tests for the room a home keeps for its own buildings before any tree grows."""

from __future__ import annotations

from dataclasses import replace

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.components import components
from vcmi_mapgen.core.grid.reach import HERO_STEPS
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.planning.rooms import HomeLand, home_pools, home_rooms
from vcmi_mapgen.core.reading.supply import SUPPLY

SIDE = 20
NONE: frozenset[Tile] = frozenset()


def _land(web_row: int = 10) -> HomeLand:
    ts = frozenset((x, y) for x in range(SIDE) for y in range(SIDE))
    rim = frozenset((x, y) for x, y in ts if x in (0, SIDE - 1) or y in (0, SIDE - 1))
    web = frozenset((x, web_row) for x in range(1, SIDE - 1))
    ground = [[int(Terrain.GRASS)] * SIDE for _ in range(SIDE)]
    return HomeLand(ts, web, NONE, NONE, rim, NONE, (10, web_row), ground)


def test_a_home_keeps_room_for_its_mines_and_its_obelisk(catalog: Catalog) -> None:
    """Defect caught: a player of a small map has no sawmill a hero can walk to."""
    land = _land()
    rooms, web = home_rooms(catalog, land, home_pools(catalog, "grass"))
    assert {r.role for r in rooms} == {*SUPPLY, Purpose.OBELISK}
    walls = frozenset[Tile]().union(*(r.room.blk for r in rooms))
    assert sum(len(r.room.blk) for r in rooms) == len(walls)
    assert not walls & web
    assert len(set(components(web, HERO_STEPS).values())) == 1
    for room in rooms:
        assert room.room.cells <= land.ts
        assert room.room.path[-1] in web
        assert not (room.room.cells - room.room.blk) & land.border


def test_a_room_takes_the_front_of_a_door_only_when_nothing_else_is_left(catalog: Catalog) -> None:
    pools = home_pools(catalog, "grass")
    half = frozenset((x, y) for x in range(SIDE) for y in range(10))
    rooms, _web = home_rooms(catalog, replace(_land(), bands=half), pools)
    assert len(rooms) == len(pools)
    assert not any(r.room.cells & half for r in rooms)
    everywhere = replace(_land(), bands=_land().ts)
    assert len(home_rooms(catalog, everywhere, pools)[0]) == len(pools)


def test_a_home_with_no_open_land_keeps_no_room(catalog: Catalog) -> None:
    land = _land()
    rooms, web = home_rooms(catalog, replace(land, off=land.ts), home_pools(catalog, "grass"))
    assert rooms == ()
    assert web == land.prot
