from vcmi_mapgen.core.model import Footprint, Identity, PlacedObject, Role, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.planning.finished import approaches, door_ways, landings, last_approaches

_ONE = Identity("t", "s", "X", Footprint.one(Role.VISIT))
_TREE = Identity("pine", "pine", "pine", Footprint.one(Role.BLOCKING))
GRASS, WATER, ROCK = int(Terrain.GRASS), int(Terrain.WATER), int(Terrain.ROCK)


def _obj(xy: Tile, purpose: str, ident: Identity = _ONE) -> PlacedObject:
    return PlacedObject.at(ident, xy, purpose=purpose)


def test_landings_mark_the_shore_of_a_part_the_web_never_reaches() -> None:
    """Columns 0-2 hold the web, column 3 is water, columns 4-6 are an island part of the
    same zone, column 7 is rock: the island's landings are its shore column."""
    grid = [[GRASS] * 3 + [WATER] + [GRASS] * 3 + [ROCK] for _ in range(5)]
    passable = {(x, y) for x in (0, 1, 2, 4, 5, 6) for y in range(5)}
    unwalkable = {(x, y) for x in (3, 7) for y in range(5)}
    found = landings(passable, {(0, 2)}, grid, unwalkable)
    assert found == {(4, y) for y in range(5)}


def test_a_part_beside_another_zone_lands_on_its_border() -> None:
    grid = [[GRASS] * 6 for _ in range(3)]
    passable = {(x, y) for x in (0, 1, 4, 5) for y in range(3)}
    unwalkable = {(2, y) for y in range(3)}
    assert landings(passable, {(0, 0)}, grid, unwalkable) == set()
    found = landings(passable - {(0, 0), (1, 0)}, {(4, 1)}, grid, unwalkable)
    assert found == {(0, 1), (1, 1)}


def test_approaches_keep_doors_but_not_guards_or_scenery() -> None:
    objs = [
        _obj((2, 2), Purpose.RESOURCE_PILE),
        _obj((6, 6), Purpose.GUARD),
        _obj((8, 0), Purpose.DECORATION),
        _obj((0, 8), "", _TREE),
    ]
    kept = approaches(door_ways(objs, {(1, 1)}, 10))
    assert kept == {(x, y) for x in (1, 2, 3) for y in (1, 2, 3)} - {(1, 1)}


def test_the_last_ways_are_those_of_a_door_hemmed_in() -> None:
    hemmed, open_door = _obj((0, 0), Purpose.RESOURCE_PILE), _obj((6, 6), Purpose.RESOURCE_PILE)
    ways = door_ways([hemmed, open_door], {(0, 0), (1, 1), (6, 6)}, 10)
    assert last_approaches(ways) == {(1, 0), (0, 1)}
