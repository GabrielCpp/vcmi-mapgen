"""Tests for the corner joins the roads step lays along a side."""

from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.objects import Footprint, Role
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.steps.roads.straight import corner_joins, liftable, straighten

ROAD = {(3, 2): Road.DIRT, (4, 3): Road.DIRT}


def _tree(x: int, y: int) -> PlacedObject:
    return PlacedObject(x, y, 0, Purpose.DECORATION, "tree", Footprint.one(Role.BLOCKING))


def _blocked(objs: list[PlacedObject]) -> set[Tile]:
    return {t for o in objs for t, role in o.footprint.at(o.x, o.y) if role.blocks}


def test_a_road_step_by_a_corner_lifts_one_tree_beside_it() -> None:
    """Defect caught: a road steps diagonally between two trees and shows as dots."""
    land = {(x, y) for x in range(10) for y in range(10)}
    objs = [_tree(4, 2), _tree(3, 3)]
    got = straighten(ROAD, land - _blocked(objs), frozenset(), land, objs)
    assert corner_joins(got.roads.keys()) == []
    assert len(got.lifted) == 1
    assert set(got.roads) - set(ROAD) == {(got.lifted[0].x, got.lifted[0].y)}


def test_a_lift_that_would_open_a_wall_between_two_regions_is_refused() -> None:
    """Defect caught: lifting the decoration beside a road opens a way around a wall."""
    wall = tuple((0, -k, Role.BLOCKING) for k in range(10))
    cells = (*wall, (-1, -7, Role.BLOCKING), (-2, -6, Role.BLOCKING))
    big = PlacedObject(5, 9, 0, Purpose.DECORATION, "rocks", Footprint(3, 10, cells))
    for beyond, lifts in ((10, False), (6, True)):
        land = {(x, y) for x in range(beyond) for y in range(10)}
        got = straighten(ROAD, land - _blocked([big]), frozenset(), land, [big])
        assert bool(got.lifted) == lifts
        assert (corner_joins(got.roads.keys()) == []) == lifts


def test_a_road_never_lifts_a_gameplay_object() -> None:
    """Defect caught: the road clears a mine or a guard off the map to straighten a step."""
    land = {(x, y) for x in range(10) for y in range(10)}
    mine = Footprint.one(Role.BLOCKING)
    objs = [
        PlacedObject(4, 2, 0, Purpose.MINE, "mine", mine),
        PlacedObject(3, 3, 0, Purpose.GUARD, "guard", mine),
    ]
    got = straighten(ROAD, land - _blocked(objs), frozenset(), land, objs)
    assert got.lifted == () and got.roads == ROAD


def test_a_road_laid_over_a_lone_tree_lifts_it() -> None:
    """Defect caught: a road crosses a tree it was told it could lift, and the tree stays."""
    land = {(x, y) for x in range(10) for y in range(10)}
    objs = [_tree(4, 2)]
    roads = {(3, 2): Road.DIRT, (4, 2): Road.DIRT, (5, 2): Road.DIRT}
    got = straighten(roads, land - _blocked(objs), frozenset(), land, objs)
    assert got.lifted == tuple(objs)
    assert (4, 2) in got.walk and got.roads == roads


def test_liftable_holds_a_lone_tree_and_no_gameplay_object() -> None:
    land = {(x, y) for x in range(10) for y in range(10)}
    objs = [_tree(4, 2), PlacedObject(6, 2, 0, Purpose.MINE, "mine", Footprint.one(Role.BLOCKING))]
    assert liftable(land - _blocked(objs), frozenset(), land, objs) == {(4, 2)}


def test_straighten_does_not_bridge_two_already_connected_road_tiles() -> None:
    land = {(x, y) for x in range(10) for y in range(10)}
    roads = {
        (2, 2): Road.DIRT,
        (3, 2): Road.DIRT,
        (2, 3): Road.DIRT,
        (4, 3): Road.DIRT,
        (2, 4): Road.DIRT,
        (3, 4): Road.DIRT,
        (4, 4): Road.DIRT,
    }
    got = straighten(roads, land, frozenset(), land, [])
    assert got.roads == roads
