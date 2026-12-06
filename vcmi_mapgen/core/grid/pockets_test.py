"""Reliability tests for core.grid.pockets (pocket detection and depth)."""

from vcmi_mapgen.core.grid import pockets as PK
from vcmi_mapgen.core.grid.pocket_masks import parse_masks
from vcmi_mapgen.core.model import Tile


def test_pocket_depths_increase_from_mouth_to_deepest_tile() -> None:
    """A straight 4-tile corridor pocket: depth must increase monotonically away from
    the mouth, and every pocket tile must get a depth (none left unreached)."""
    pocket = frozenset({(1, 0), (2, 0), (3, 0), (4, 0)})
    mouth = frozenset({(0, 0)})  # just outside the pocket, 8-adjacent to (1, 0)
    depths = PK.pocket_depths(pocket, mouth)
    assert set(depths) == pocket
    assert depths[(1, 0)] == 0
    assert depths[(2, 0)] == 1
    assert depths[(3, 0)] == 2
    assert depths[(4, 0)] == 3


def test_pocket_depths_takes_the_shortest_path_when_the_pocket_branches() -> None:
    """(2, 0) is reachable from the mouth via BOTH (1, 0) and (1, 1) at the same
    distance, and (3, 0) is one step deeper than either -- every tile gets its
    shortest 8-connected distance from the mouth, regardless of how many
    predecessors it has."""
    pocket = frozenset({(1, 0), (1, 1), (2, 0), (3, 0)})
    mouth = frozenset({(0, 0)})
    depths = PK.pocket_depths(pocket, mouth)
    assert depths[(1, 0)] == 0  # 8-adjacent to mouth
    assert depths[(1, 1)] == 0  # also 8-adjacent to mouth
    assert depths[(2, 0)] == 1  # one step from either (1,0) or (1,1)
    assert depths[(3, 0)] == 2  # one step deeper still


NO_ACCESS: frozenset[Tile] = frozenset()
NO_SEA: frozenset[Tile] = frozenset()


MASKS = parse_masks(
    """
nook 1
XXX
X X
XGX

corridor 2
XXX
X X
X X
XGX
"""
)


def _reach(rows: list[str]) -> set[Tile]:
    return {(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "."}


CORRIDOR = [
    ".......",
    "..#.#..",
    "..#.#..",
    "..#.#..",
    "..###..",
]


def test_find_pockets_keeps_the_largest_mask_behind_one_guard() -> None:
    reach = _reach(CORRIDOR)
    raw = PK.find_pockets(reach, MASKS, NO_ACCESS)
    assert raw == {
        (3, 1): (frozenset({(3, 2), (3, 3)}), frozenset({(3, 1)})),
        (3, 2): (frozenset({(3, 3)}), frozenset({(3, 2)})),
    }
    (blob,) = PK.dedupe_pockets(raw, frozenset(reach))
    assert blob[0] == ((3, 1), frozenset({(3, 2), (3, 3)}), frozenset({(3, 1)}))


def test_find_pockets_finds_a_pocket_holding_a_door_tile() -> None:
    door = (3, 3)
    reach = _reach(CORRIDOR)
    assert door in reach
    assert PK.find_pockets(reach, MASKS, NO_ACCESS) == {
        (3, 1): (frozenset({(3, 2), door}), frozenset({(3, 1)})),
        (3, 2): (frozenset({door}), frozenset({(3, 2)})),
    }


def test_find_pockets_keeps_the_guard_off_an_occupied_tile() -> None:
    assert PK.find_pockets(_reach(CORRIDOR), MASKS, frozenset({(3, 1)})) == {
        (3, 2): (frozenset({(3, 3)}), frozenset({(3, 2)}))
    }


def test_find_pockets_reads_the_map_edge_as_wall() -> None:
    reach = _reach(["#.#", "#.#", "..."])
    assert PK.find_pockets(reach, MASKS, NO_ACCESS) == {
        (1, 1): (frozenset({(1, 0)}), frozenset({(1, 1)}))
    }


def test_find_pockets_finds_nothing_along_a_straight_wall() -> None:
    reach = _reach([".......", ".......", "#######", ".......", "......."])
    assert PK.find_pockets(reach, MASKS, NO_ACCESS) == {}


ROOM = [
    "........",
    "........",
    "........",
    "###.####",
    "#.....##",
    "#.#...##",
    "########",
]


def test_find_rooms_finds_a_dead_end_behind_a_one_tile_mouth() -> None:
    reach = _reach(ROOM)
    rooms = PK.find_rooms(frozenset(reach), NO_ACCESS)
    room, mouth = rooms[(3, 3)]
    assert mouth == frozenset({(3, 3)})
    assert room == {t for t in reach if t[1] > 3}


def test_find_rooms_skips_a_room_larger_than_the_cap() -> None:
    assert (3, 3) not in PK.find_rooms(frozenset(_reach(ROOM)), NO_ACCESS, cap=4)


def test_find_rooms_rejects_a_room_holding_a_barred_tile() -> None:
    assert (3, 3) not in PK.find_rooms(frozenset(_reach(ROOM)), frozenset({(1, 5)}))


CORNER = [
    "######..#",
    "#####...#",
    "##....###",
    "##...####",
    "#...#####",
    ".........",
    ".........",
]


def test_find_rooms_finds_a_corner_behind_a_two_tile_neck_one_guard_seals() -> None:
    rooms = PK.find_rooms(frozenset(_reach(CORNER)), NO_ACCESS)
    room, mouth = rooms[(5, 2)]
    assert mouth == frozenset({(5, 2)})
    assert room == {(5, 1), (6, 0), (7, 0), (6, 1), (7, 1)}
    assert (4, 2) not in rooms


def test_find_rooms_finds_nothing_in_open_ground() -> None:
    reach = {(x, y) for x in range(6) for y in range(6)}
    assert PK.find_rooms(frozenset(reach), NO_ACCESS) == {}


COVE = [
    "........",
    "###.####",
    "#.....~~",
    "#.#...##",
    "########",
]


def _sea(rows: list[str]) -> frozenset[Tile]:
    return frozenset((x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "~")


def test_a_room_behind_its_guard_is_sealed() -> None:
    assert PK.sealed_by(frozenset(_reach(ROOM)), NO_SEA, (3, 3), (1, 5))


def test_a_room_with_sea_beside_an_inner_tile_is_not_sealed() -> None:
    assert not PK.sealed_by(frozenset(_reach(COVE)), _sea(COVE), (3, 1), (5, 3))


def test_sea_beside_tiles_the_guard_cuts_off_from_the_prize_leaves_it_sealed() -> None:
    assert PK.sealed_by(frozenset(_reach(ROOM)), frozenset({(4, 6)}), (3, 3), (1, 5))


def test_a_room_with_a_second_way_in_by_land_is_not_sealed() -> None:
    land = frozenset(_reach(ROOM) | {(1, 3), (1, 2)})
    assert not PK.sealed_by(land, NO_SEA, (3, 3), (1, 5), cap=12)
