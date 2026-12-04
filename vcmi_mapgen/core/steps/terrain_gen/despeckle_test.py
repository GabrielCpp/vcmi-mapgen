"""Reliability tests for terrain despeckle and sliver absorption."""

from collections.abc import Sequence

from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.steps.terrain_gen.despeckle import despeckle, keep_patch

GRASS, DIRT, WATER = 2, 0, 8
THIN_DRAWABLE = frozenset({Terrain.DIRT, Terrain.SAND, Terrain.SUBTERRANEAN})
W, H = 24, 14


def _speckled_ids() -> list[list[int]]:
    ids = [[GRASS] * W for _ in range(H)]
    for x in range(3, 7):  # 1x4 dirt line — narrow, must be absorbed
        ids[3][x] = DIRT
    for x, y in ((10, 5), (11, 5), (10, 6), (11, 6)):  # 2x2 dirt square — a fine zone, kept
        ids[y][x] = DIRT
    ids[9][3] = ids[9][4] = ids[10][3] = DIRT  # 3-tile L — absorbed
    # 4-tile dirt line hugging a water edge: water borders it on more sides than grass does,
    # but land preference must still repaint it GRASS, not water
    for x in range(16, 22):
        for y in range(2, 5):
            ids[y][x] = WATER
    for x in range(17, 21):
        ids[5][x] = DIRT
    # 2x2 grass island fully inside water — compact, must survive as its own zone
    for x in range(16, 22):
        for y in range(8, 13):
            ids[y][x] = WATER
    for x, y in ((18, 10), (19, 10), (18, 11), (19, 11)):
        ids[y][x] = GRASS
    return ids


def _land_patches(out: Sequence[Sequence[int]]) -> list[list[tuple[int, int]]]:
    patches: list[list[tuple[int, int]]] = []
    seen: set[tuple[int, int]] = set()
    for y in range(H):
        for x in range(W):
            if (x, y) in seen or out[y][x] >= WATER:
                continue
            t, stack, tiles = out[y][x], [(x, y)], [(x, y)]
            seen.add((x, y))
            while stack:
                a, b = stack.pop()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = a + dx, b + dy
                    if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and out[ny][nx] == t:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
                        tiles.append((nx, ny))
            patches.append(tiles)
    return patches


def test_despeckle_absorbs_tiny_zones() -> None:
    """Shape-aware sliver rule: a terrain patch (= future zone) survives despeckle only when
    it has >4 tiles or is a compact 2x2 square; narrow 4-tile shapes and anything smaller are
    absorbed into the dominant LAND neighbour (water/rock only when no land borders it)."""
    ids = _speckled_ids()
    out = despeckle(ids, THIN_DRAWABLE)
    assert out == despeckle(ids, THIN_DRAWABLE), "despeckle must be deterministic"

    assert all(out[3][x] == GRASS for x in range(3, 7)), "1x4 line absorbed into grass"
    assert all(out[y][x] == DIRT for x, y in ((10, 5), (11, 5), (10, 6), (11, 6))), (
        "2x2 square kept"
    )
    assert out[9][3] == out[9][4] == out[10][3] == GRASS, "3-tile patch absorbed"
    assert all(out[5][x] == GRASS for x in range(17, 21)), (
        "water-hugging sliver becomes LAND (grass), never water"
    )
    assert all(out[y][x] == GRASS for x, y in ((18, 10), (19, 10), (18, 11), (19, 11))), (
        "2x2 island in water survives"
    )

    # no surviving land patch violates the rule
    for tiles in _land_patches(out):
        assert keep_patch(tiles), f"sliver patch survived: {sorted(tiles)}"


def test_despeckle_erodes_rock_diagonal_and_step_pinches() -> None:
    """Rock tiles that form a 1-tile diagonal pinch or a 2-wide step notch have no seamless
    H3 rock border sprite, so despeckle erodes them into land without oscillating until every
    remaining rock tile has an unobstructed border."""
    R, S, D = int(Terrain.ROCK), int(Terrain.SUBTERRANEAN), int(Terrain.DIRT)
    grids = (
        [
            [R, R, R, S, S, S, S],
            [R, R, R, R, R, S, S],
            [S, S, R, R, R, R, S],
            [S, S, S, S, R, R, S],
            [S, S, S, S, S, S, S],
        ],
        [
            [D, D, R, R, R, R],
            [D, D, R, R, R, R],
            [R, R, R, R, R, R],
            [R, R, R, S, S, S],
            [R, R, R, S, S, S],
        ],
    )
    for ids in grids:
        out = despeckle(ids, THIN_DRAWABLE)
        assert out == despeckle([[int(t) for t in row] for row in out], THIN_DRAWABLE)
        h, w = len(out), len(out[0])
        for y in range(h):
            for x in range(w):
                if out[y][x] is not Terrain.ROCK:
                    continue
                r = [
                    out[y + dy][x + dx] is Terrain.ROCK
                    if 0 <= x + dx < w and 0 <= y + dy < h
                    else True
                    for dx, dy in (
                        (-1, -1),
                        (0, -1),
                        (1, -1),
                        (-1, 0),
                        (1, 0),
                        (-1, 1),
                        (0, 1),
                        (1, 1),
                    )
                ]
                nw, n, ne, w_, e, sw, s, se = r
                if n and w_ and e and s:
                    assert (not nw) + (not ne) + (not sw) + (not se) <= 1, (x, y, r)
                if not n and w_ and e and s:
                    assert sw and se, (x, y, r)
                if not s and w_ and e and n:
                    assert nw and ne, (x, y, r)
                if not w_ and n and s and e:
                    assert ne and se, (x, y, r)
                if not e and n and s and w_:
                    assert nw and sw, (x, y, r)


def test_despeckle_erodes_thin_dirt_against_water_sand_or_rock_but_keeps_backed_dirt() -> None:
    """Dirt draws its own sand border against water, sand, and rock and has no 1-wide
    peninsula sprite, so a 1-wide dirt nose into water/sand/rock is eroded while a 1-wide
    dirt strip backed by normal land (which draws the dirt transition itself) stays."""
    D, G, W_, S, R = (
        int(Terrain.DIRT),
        int(Terrain.GRASS),
        int(Terrain.WATER),
        int(Terrain.SAND),
        int(Terrain.ROCK),
    )
    nose_water = [
        [D, D, D, W_, W_, W_],
        [D, D, D, W_, W_, W_],
        [D, D, D, D, W_, W_],
        [D, D, D, W_, W_, W_],
        [D, D, D, W_, W_, W_],
    ]
    out_w = despeckle(nose_water, THIN_DRAWABLE)
    assert out_w[2][3] is Terrain.WATER

    nose_rock = [
        [D, D, D, R, R, R],
        [D, D, D, R, R, R],
        [D, D, D, D, R, R],
        [D, D, D, R, R, R],
        [D, D, D, R, R, R],
    ]
    out_r = despeckle(nose_rock, THIN_DRAWABLE)
    assert out_r[2][3] is Terrain.ROCK

    nose_sand = [
        [D, D, D, S, S, S],
        [D, D, D, S, S, S],
        [D, D, D, D, S, S],
        [D, D, D, S, S, S],
        [D, D, D, S, S, S],
    ]
    out_s = despeckle(nose_sand, THIN_DRAWABLE)
    assert out_s[2][3] is Terrain.SAND

    backed_coast = [
        [G, G, D, W_, W_],
        [G, G, D, W_, W_],
        [G, G, D, W_, W_],
        [G, G, D, W_, W_],
        [G, G, D, W_, W_],
    ]
    out_b = despeckle(backed_coast, THIN_DRAWABLE)
    assert all(out_b[y][2] is Terrain.DIRT for y in range(5))


def test_despeckle_keep_barriers_holds_water_and_land_fixed_and_avoids_strait_oscillation() -> None:
    """``keep_barriers=True`` never turns water into land or land into water, and a narrow
    dirt-water-swamp strait converges cleanly instead of oscillating."""
    D, W_, SW = int(Terrain.DIRT), int(Terrain.WATER), int(Terrain.SWAMP)
    strait = [
        [D, D, W_, W_, SW, SW],
        [D, D, W_, W_, SW, SW],
        [D, D, W_, SW, SW, SW],
        [D, D, W_, W_, SW, SW],
        [D, D, W_, W_, SW, SW],
    ]
    settled = despeckle(strait, THIN_DRAWABLE)
    assert settled == despeckle([[int(t) for t in row] for row in settled], THIN_DRAWABLE)
    kept = despeckle(strait, THIN_DRAWABLE, min_patch=0, keep_barriers=True)
    for y in range(len(strait)):
        for x in range(len(strait[0])):
            assert kept[y][x].is_barrier == Terrain(strait[y][x]).is_barrier
