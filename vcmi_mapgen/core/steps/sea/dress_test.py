import random

from vcmi_mapgen.core.model import Footprint, Identity, PlacedObject, Role, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.steps.sea.dress import (
    SeaLevel,
    dress_level,
    held_cells,
    keeps_sea,
    sea_visits,
    shore_distance,
)

_ROCK = Identity("rock", "rock", "avlrk1w0", Footprint.one(Role.BLOCKING))
_REEF = Identity(
    "reef",
    "reef",
    "avlref10",
    Footprint(3, 3, tuple((dx, dy, Role.BLOCKING) for dy in (-2, -1, 0) for dx in (-2, -1, 0))),
)


def _sea(w: int, h: int) -> frozenset[Tile]:
    return frozenset((x, y) for x in range(w) for y in range(h))


_NONE: frozenset[Tile] = frozenset()


def _level(water: frozenset[Tile], rate: float, visits: frozenset[Tile] = _NONE) -> SeaLevel:
    return SeaLevel(0, water, frozenset(), frozenset(), visits, rate)


def test_keeps_sea_refuses_a_rock_that_cuts_a_strait() -> None:
    strait = {(x, 0) for x in range(3)}
    assert not keeps_sea(strait, {(1, 0)})


def test_keeps_sea_allows_a_rock_in_open_water() -> None:
    assert keeps_sea(set(_sea(3, 3)), {(1, 1)})


def test_dress_reaches_the_goal_on_open_water() -> None:
    water = _sea(20, 20)
    objs = dress_level(_level(water, 0.1), [(_ROCK, 1.0)], random.Random("t"))
    assert len(objs) == 40


def test_dress_never_blocks_beside_a_visit_cell() -> None:
    water = _sea(10, 10)
    visit = (5, 5)
    objs = dress_level(_level(water, 0.5, frozenset({visit})), [(_ROCK, 1.0)], random.Random("v"))
    assert objs
    assert all(max(abs(o.x - visit[0]), abs(o.y - visit[1])) > 1 for o in objs)


def test_dress_never_splits_a_narrow_sea() -> None:
    water = frozenset({(x, y) for x in range(12) for y in range(2)})
    objs = dress_level(_level(water, 0.5), [(_ROCK, 1.0)], random.Random("s"))
    left = set(water) - {(o.x, o.y) for o in objs}
    start = next(iter(left))
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for t in ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            if t in left and t not in seen:
                seen.add(t)
                stack.append(t)
    assert objs
    assert seen == left


def test_dress_keeps_the_open_share_of_the_sea_clear() -> None:
    water = _sea(40, 40)
    lv = SeaLevel(0, water, frozenset(), frozenset(), frozenset(), 0.2, 0.3, 0.002)
    objs = dress_level(lv, [(_ROCK, 1.0)], random.Random("o"))
    rocks = {(o.x, o.y) for o in objs}
    clear = {
        (x, y)
        for x, y in water
        if not any((x + dx, y + dy) in rocks for dx in range(-2, 3) for dy in range(-2, 3))
    }
    assert len(rocks) >= 0.15 * len(water)
    assert len(clear) >= 0.3 * len(water)


def test_dress_opens_the_deep_water_before_the_coast() -> None:
    water = _sea(60, 60)
    lv = SeaLevel(0, water, frozenset(), frozenset(), frozenset(), 0.2, 0.3, 0.005)
    objs = dress_level(lv, [(_ROCK, 1.0)], random.Random("d"))
    depth = shore_distance(water)
    rocks = {(o.x, o.y) for o in objs}
    deep = [t for t in water if depth[t] >= 15]
    coast = [t for t in water if depth[t] <= 3]
    assert sum(t in rocks for t in deep) / len(deep) < 0.4 * (
        sum(t in rocks for t in coast) / len(coast)
    )


def test_dress_places_each_kind_at_its_odds_however_hard_it_fits() -> None:
    water = _sea(40, 40)
    lv = SeaLevel(0, water, frozenset(), frozenset(), frozenset(), 0.2, 0.3, 0.002)
    objs = dress_level(lv, [(_ROCK, 1.0), (_REEF, 1.0)], random.Random("k"))
    reefs = sum(o.kind == "avlref10" for o in objs)
    assert reefs >= 0.4 * len(objs)


def test_sea_visits_let_rocks_hug_a_land_pickup_but_not_a_shipyard() -> None:
    water = frozenset((x, y) for x in range(6) for y in range(1, 4))
    pickup = Identity("chest", "chest", "avtchst0", Footprint.one(Role.VISIT))
    yard = Identity("yard", "yard", "avxshyd0", Footprint.one(Role.BLOCKING))
    flot = Identity("flot", "flot", "avaflot0", Footprint.one(Role.VISIT))
    objs = [
        PlacedObject.at(pickup, (1, 0), purpose=Purpose.REWARD_PICKUP),
        PlacedObject.at(yard, (4, 0), purpose=Purpose.WATER_TRANSPORT),
        PlacedObject.at(flot, (2, 2), purpose=Purpose.REWARD_PICKUP),
    ]
    assert sea_visits(objs, water) == {(4, 0), (2, 2)}


def test_held_cells_let_a_rock_stand_under_a_tree_but_not_on_a_door() -> None:
    tree = Identity(
        "tree", "tree", "avlsptr0", Footprint(2, 1, ((-1, 0, Role.OVERLAY), (0, 0, Role.BLOCKING)))
    )
    hut = Identity(
        "hut", "hut", "avxhut", Footprint(2, 1, ((-1, 0, Role.APPROACH), (0, 0, Role.VISIT)))
    )
    objs = [
        PlacedObject.at(tree, (1, 0), purpose=Purpose.DECORATION),
        PlacedObject.at(hut, (1, 2), purpose=Purpose.REWARD_PICKUP),
    ]
    assert held_cells(objs) == {(0, 2), (1, 2)}
