"""Tests for the road network."""

from dataclasses import replace

from vcmi_mapgen.core.grid.reach import reach
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.planning.entrances import plan_passages
from vcmi_mapgen.core.priors.places import RoadCount, RoadStats
from vcmi_mapgen.core.reading.borders import AdjacencyKind
from vcmi_mapgen.core.reading.places import PlaceRole
from vcmi_mapgen.core.reading.roads import crossed_pairs
from vcmi_mapgen.core.steps.roads.layer import RoadLevel, RoadPlace
from vcmi_mapgen.core.steps.roads.network import (
    RoadRules,
    apart,
    door_fits,
    lay_network,
    rules_of,
    soft_apart,
    step_cost,
)
from vcmi_mapgen.core.steps.roads.route import route

W, H = 12, 6
HOME: Tile = (1, 3)
SITE: Tile = (9, 2)


def _level(kind: AdjacencyKind, walk: frozenset[Tile] | None = None) -> RoadLevel:
    label = [[0 if x < W // 2 else 1 for x in range(W)] for _ in range(H)]
    kinds = {(0, 1): kind}
    return RoadLevel(
        walk=walk if walk is not None else frozenset((x, y) for x in range(W) for y in range(H)),
        terrain=[[Terrain.GRASS] * W for _ in range(H)],
        label=label,
        places={
            0: RoadPlace(PlaceRole.HOME, Terrain.GRASS),
            1: RoadPlace(PlaceRole.MIDDLE, Terrain.GRASS),
        },
        kinds=kinds,
        passages=plan_passages(label, kinds),
        homes=((0, HOME),),
        sites={1: (SITE,)},
    )


def _rules() -> RoadRules:
    return RoadRules(share=0.5)


def test_a_home_road_crosses_a_gated_border_to_the_site_beyond() -> None:
    level = _level(AdjacencyKind.GATED)
    roads = lay_network(level, _rules())
    assert HOME in roads
    assert SITE in roads
    assert crossed_pairs(level.label, roads) == {(0, 1)}


def test_a_road_crosses_a_gated_border_only_through_its_passage() -> None:
    level = _level(AdjacencyKind.GATED)
    roads = lay_network(level, _rules())
    band = {t for es in level.passages.entrances.values() for e in es for t in e.band}
    steps = [((x, y), (x + 1, y)) for x, y in roads if x == W // 2 - 1 and (x + 1, y) in roads]
    assert steps
    assert all(u in band or v in band for u, v in steps)


def test_no_road_enters_a_place_behind_a_closed_border() -> None:
    level = _level(AdjacencyKind.CLOSED)
    roads = lay_network(level, _rules())
    assert roads
    assert all(x < W // 2 for x, _ in roads)


def test_every_road_tile_of_a_level_with_no_door_is_walkable() -> None:
    blocked = {(x, y) for x in range(3, 5) for y in range(1, 6)}
    walk = frozenset((x, y) for x in range(W) for y in range(H) if (x, y) not in blocked)
    roads = lay_network(_level(AdjacencyKind.GATED, walk), _rules())
    assert SITE in roads
    assert set(roads) <= walk


def test_every_road_tile_takes_the_level_surface() -> None:
    level = replace(_level(AdjacencyKind.GATED), surface=Road.GRAVEL)
    roads = lay_network(level, _rules())
    assert {HOME, SITE} <= set(roads)
    assert set(roads.values()) == {Road.GRAVEL}


def test_the_same_seed_lays_the_same_roads() -> None:
    level = _level(AdjacencyKind.OPEN)
    assert lay_network(level, _rules()) == lay_network(level, _rules())


def test_rules_read_the_penalty_share_and_passable_rates() -> None:
    stats = RoadStats(
        counts=(
            RoadCount(10, 100, 2, 2, 0, 2, 2),
            RoadCount(30, 100, 2, 2, 2, 2, 2),
            RoadCount(20, 100, 2, 2, 1, 2, 2),
            RoadCount(0, 100, 0, 0, 0, 0, 0),
        ),
        crossed={
            "home|middle|gated": (1, 4),
            "home|middle|closed": (2, 4),
            "home|home|open": (3, 4),
        },
        surface={0: {1: 5, 3: 1}},
        on_dominant=(80, 100),
        land_dominant=(50, 100),
    )
    rules = rules_of(stats)
    assert rules.penalty == 4.0
    assert rules.share == 0.2
    assert rules.rates == {"home|middle|gated": 0.25, "home|home|open": 0.75}
    assert rules.rate == 0.5


def test_a_road_walks_around_an_object_it_does_not_serve() -> None:
    shy = frozenset((3, y) for y in range(H - 1))
    level = replace(_level(AdjacencyKind.OPEN), shy=shy)
    roads = lay_network(level, _rules())
    assert SITE in roads
    assert not set(roads) & shy


def test_a_road_crosses_an_unserved_object_when_no_other_way_exists() -> None:
    shy = frozenset((3, y) for y in range(H))
    level = replace(_level(AdjacencyKind.OPEN), shy=shy)
    roads = lay_network(level, _rules())
    assert SITE in roads
    assert set(roads) & shy


def test_a_road_runs_onto_the_door_of_each_site_it_reaches() -> None:
    doors = ((HOME, (1, 2)), (SITE, (9, 1)))
    walk = frozenset((x, y) for x in range(W) for y in range(H)) - {(1, 2), (9, 1)}
    level = replace(_level(AdjacencyKind.OPEN, walk), doors=doors)
    roads = lay_network(level, _rules())
    assert set(roads) - walk == {(1, 2), (9, 1)}
    assert roads[9, 1] == level.surface


def test_no_road_runs_onto_the_door_of_a_site_no_road_reaches() -> None:
    walk = frozenset((x, y) for x in range(W) for y in range(H)) - {(11, 4)}
    level = replace(_level(AdjacencyKind.OPEN, walk), doors=(((11, 5), (11, 4)),))
    roads = lay_network(level, _rules())
    assert (11, 5) not in roads
    assert (11, 4) not in roads


def _ends(roads: dict[Tile, Road]) -> set[Tile]:
    return {
        (x, y)
        for x, y in roads
        if sum((x + dx, y + dy) in roads for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) <= 1
    }


def _thirds(sites: dict[int, tuple[Tile, ...]]) -> RoadLevel:
    label = [[x // 4 for x in range(W)] for _ in range(H)]
    kinds = {(0, 1): AdjacencyKind.OPEN, (1, 2): AdjacencyKind.OPEN}
    return RoadLevel(
        walk=frozenset((x, y) for x in range(W) for y in range(H)),
        terrain=[[Terrain.GRASS] * W for _ in range(H)],
        label=label,
        places={
            0: RoadPlace(PlaceRole.HOME, Terrain.GRASS),
            1: RoadPlace(PlaceRole.MIDDLE, Terrain.GRASS),
            2: RoadPlace(PlaceRole.MIDDLE, Terrain.GRASS),
        },
        kinds=kinds,
        passages=plan_passages(label, kinds),
        homes=((0, HOME),),
        sites=sites,
    )


def test_a_road_refuses_an_unliftable_corner_squeeze() -> None:
    wall = {(3, y) for y in range(H) if y != 3} | {(2, 3)}
    walk = frozenset((x, y) for x in range(W) for y in range(H) if (x, y) not in wall)
    roads = lay_network(_level(AdjacencyKind.OPEN, walk), _rules())
    assert SITE not in roads
    assert HOME in roads
    assert reach(set(roads), [HOME]) == set(roads)


def test_a_road_passes_a_corner_squeeze_by_lifting_a_side_tree() -> None:
    wall = {(3, y) for y in range(H) if y != 3} | {(2, 3)}
    walk = frozenset((x, y) for x in range(W) for y in range(H) if (x, y) not in wall)
    level = replace(_level(AdjacencyKind.OPEN, walk), lift=frozenset({(2, 3)}))
    roads = lay_network(level, _rules())
    assert SITE in roads
    assert (2, 3) in roads
    assert HOME in roads
    assert reach(set(roads), [HOME]) == set(roads)


def test_a_road_goes_around_a_squeeze_when_a_straight_way_exists() -> None:
    wall = {(3, y) for y in range(1, H) if y != 3} | {(2, 3)}
    walk = frozenset((x, y) for x in range(W) for y in range(H) if (x, y) not in wall)
    roads = lay_network(_level(AdjacencyKind.OPEN, walk), _rules())
    assert SITE in roads
    assert (3, 0) in roads
    assert (3, 3) not in roads


def test_no_road_cuts_a_corner_it_can_walk_around() -> None:
    roads = lay_network(_level(AdjacencyKind.OPEN), _rules())
    assert SITE in roads
    for x, y in roads:
        for dx in (-1, 1):
            if (x + dx, y + 1) in roads:
                assert (x + dx, y) in roads or (x, y + 1) in roads


def test_no_road_leaves_a_home_with_no_site_to_reach() -> None:
    level = replace(_level(AdjacencyKind.OPEN), sites={})
    assert set(lay_network(level, _rules())) == {HOME}


def test_a_road_passes_a_place_with_no_site_to_the_site_beyond() -> None:
    roads = lay_network(_thirds({2: ((10, 2),)}), _rules())
    assert (10, 2) in roads
    assert _ends(roads) == {HOME, (10, 2)}


def test_every_road_end_is_a_town_or_a_site() -> None:
    sites: dict[int, tuple[Tile, ...]] = {1: ((5, 0), (6, 5)), 2: ((10, 2), (9, 5))}
    roads = lay_network(_thirds(sites), _rules())
    assert _ends(roads) <= {HOME, (5, 0), (6, 5), (10, 2), (9, 5)}
    assert len(_ends(roads)) > 1


def _grid(rows: tuple[str, ...]) -> tuple[RoadLevel, dict[str, Tile]]:
    tiles = {(x, y): c for y, row in enumerate(rows) for x, c in enumerate(row)}
    marks = {c: t for t, c in tiles.items() if c.isalpha()}
    label = [[0] * len(rows[0]) for _ in rows]
    level = RoadLevel(
        walk=frozenset(t for t, c in tiles.items() if c not in "#t"),
        terrain=[[Terrain.GRASS] * len(rows[0]) for _ in rows],
        label=label,
        places={0: RoadPlace(PlaceRole.HOME, Terrain.GRASS)},
        kinds={},
        passages=plan_passages(label, {}),
        homes=((0, marks["T"]),),
        sites={0: (marks["a"], marks["b"])},
        lift=frozenset(t for t, c in tiles.items() if c == "t"),
    )
    return level, marks


def _enclosed(roads: set[Tile], w: int, h: int) -> set[Tile]:
    outside = {(-1, -1)}
    todo = [(-1, -1)]
    while todo:
        x, y = todo.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            t = (x + dx, y + dy)
            if -1 <= t[0] <= w and -1 <= t[1] <= h and t not in roads and t not in outside:
                outside.add(t)
                todo.append(t)
    return {(x, y) for x in range(w) for y in range(h)} - roads - outside


def test_no_road_rings_a_block_to_dodge_a_corner_step() -> None:
    rows = (
        "##a.#....",
        "#.#b.....",
        ".#.#.####",
        ".###t..#.",
        "##..T#.##",
        "###....##",
        ".###.####",
    )
    level, marks = _grid(rows)
    roads = lay_network(level, _rules())
    assert {marks["a"], marks["b"]} <= set(roads)
    assert not _enclosed(set(roads), len(rows[0]), len(rows))


def test_an_entrance_between_two_roads_would_join_them() -> None:
    roads = {(4, 2), (5, 4)}
    assert not door_fits(roads, (5, 3))


def test_an_entrance_at_the_end_of_one_road_joins_nothing_new() -> None:
    roads = {(5, 4), (4, 4), (6, 4)}
    assert door_fits(roads, (5, 3))


def test_an_entrance_in_the_crook_of_a_road_bend_would_square_it() -> None:
    roads = {(4, 2), (4, 3), (4, 4), (5, 4), (5, 5)}
    assert not door_fits(roads, (5, 3))


def test_a_leg_lifts_a_tree_rather_than_wrap_round_it_back_beside_itself() -> None:
    """Defect caught: a site open only on its far side draws the road down past a tree and
    back up beside itself, a loop around the tree."""
    rows = (
        "#######",
        "T.b.#a#",
        "###.t.#",
        "###.#.#",
        "###...#",
        "#######",
    )
    level, marks = _grid(rows)
    roads = lay_network(level, RoadRules(share=1.0))
    assert {marks["a"], marks["t"]} <= set(roads)
    assert (4, 4) not in roads


def test_a_leg_never_lifts_two_trees_in_a_row() -> None:
    rows = (
        "########",
        "T.b.tta#",
        "########",
    )
    level, marks = _grid(rows)
    roads = lay_network(level, RoadRules(share=1.0))
    assert marks["a"] not in roads
    assert not level.lift & set(roads)


def _squares2x2(roads: set[Tile]) -> list[Tile]:
    return [
        (x, y)
        for x, y in sorted(roads)
        if {(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)} <= roads
    ]


def test_a_leg_does_not_step_into_the_crook_of_a_road_bend() -> None:
    w, h = 6, 4
    label = [[0] * w for _ in range(h)]
    terrain = [[Terrain.GRASS] * w for _ in range(h)]
    walk = frozenset((x, y) for x in range(w) for y in range(h))
    existing = {
        (1, 0): Road.DIRT,
        (2, 0): Road.DIRT,
        (2, 1): Road.DIRT,
        (3, 1): Road.DIRT,
    }
    level = RoadLevel(
        walk=walk,
        terrain=terrain,
        label=label,
        places={0: RoadPlace(PlaceRole.HOME, Terrain.GRASS)},
        kinds={},
        passages=plan_passages(label, {}),
        homes=((0, (1, 0)),),
    )
    cost = step_cost(level, RoadRules(share=1.0), {}, {0})
    path = route(list(existing), {(0, 1)}, apart(cost, existing.keys(), {(0, 1)}), 0.5)
    assert path is not None
    assert (1, 1) not in path
    assert _squares2x2(set(existing) | set(path)) == []


def test_a_fallback_leg_walks_on_an_existing_road_rather_than_parallel_beside_it() -> None:
    w, h = 7, 7
    label = [[1 if x >= 4 else 0 for x in range(w)] for _ in range(h)]
    terrain = [[Terrain.GRASS] * w for _ in range(h)]
    walk = frozenset((x, y) for x in range(w) for y in range(h) if not (x == 1 and 0 < y < 5))
    existing = (
        {(4, y): Road.DIRT for y in range(h)}
        | {(x, 5): Road.DIRT for x in range(4)}
        | {(2, 0): Road.DIRT}
    )
    level = RoadLevel(
        walk=walk,
        terrain=terrain,
        label=label,
        places={
            0: RoadPlace(PlaceRole.HOME, Terrain.GRASS),
            1: RoadPlace(PlaceRole.MIDDLE, Terrain.GRASS),
        },
        kinds={},
        passages=plan_passages(label, {}),
        homes=((0, (0, 5)),),
    )
    cost = step_cost(level, RoadRules(share=1.0), {}, {0})
    sources = [(x, 5) for x in range(4)]
    assert route(sources, {(3, 0)}, apart(cost, existing.keys(), {(3, 0)}), 0.5) is None
    path = route(sources, {(3, 0)}, soft_apart(cost, existing.keys(), {(3, 0)}), 0.5)
    assert path is not None
    assert _squares2x2(set(existing) | set(path)) == []
