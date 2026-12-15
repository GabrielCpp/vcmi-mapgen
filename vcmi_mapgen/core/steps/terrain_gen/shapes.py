"""The place shapes on the ground (map-math 4.2): a corpus place count and size mix for the
land, anchors spread over the largest land mass, and the regions grown from them. Nothing
here knows a role, an owner or a border the shapes should realise."""

import collections
import random
from collections.abc import Sequence
from typing import cast

import numpy as np

from vcmi_mapgen.core.grid.components import components
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.priors.places import PlaceStats
from vcmi_mapgen.core.steps.terrain_gen.homes import room_side, room_tiles
from vcmi_mapgen.core.steps.terrain_gen.layout import Land, Layout, grow, main_land
from vcmi_mapgen.core.steps.terrain_gen.macro import attach_leftovers, claim_regions
from vcmi_mapgen.core.steps.terrain_gen.place_draws import (
    MIN_PLACE_AREA,
    SIZE_FLOOR,
    draw_roles,
    draw_sizes,
    place_count,
)

CANDIDATES = 10
"""How many random land tiles each anchor after the first chooses among."""


def draw_caps(
    stats: PlaceStats, players: int, land: tuple[int, int], rng: random.Random
) -> tuple[list[int], list[int]]:
    """The target size of each player's home, then of every other place. ``land`` holds the
    land count the place count reads, then the land tiles the sizes share. The count comes from the
    corpus records nearest ``players`` and that land, and the sizes from the corpus size
    fractions of a role mix with one home per player."""
    planned, tiles = land
    n = place_count(stats.counts, players, planned, rng)
    sizes = draw_sizes(stats, draw_roles(stats, n, players, rng), tiles, rng)
    return sizes[:players], sizes[players:]


def shape_caps(
    stats: PlaceStats, players: int, land: tuple[int, int], rng: random.Random
) -> list[int]:
    """The target size of each place ``draw_caps`` draws, homes and others in random order."""
    homes, others = draw_caps(stats, players, land, rng)
    caps = [*homes, *others]
    rng.shuffle(caps)
    return caps


def spread_anchors(land: Land, n: int, rng: random.Random) -> list[Tile]:
    """``n`` distinct anchors on the largest land mass, fewer when it has fewer tiles. The
    first is a random tile. Each next one is the farthest from the anchors before it among
    ``CANDIDATES`` random tiles, or the farthest of all tiles when every candidate is
    taken."""
    mass = main_land(land)
    tiles = [(x, y) for y, row in enumerate(mass) for x, v in enumerate(row) if v]
    xs = np.array([x for x, _ in tiles], dtype=np.float64)
    ys = np.array([y for _, y in tiles], dtype=np.float64)
    near = np.full(len(tiles), np.inf)
    out: list[Tile] = []
    for _ in range(min(n, len(tiles))):
        far = cast("list[float]", near.tolist())
        picks = rng.sample(range(len(tiles)), min(CANDIDATES, len(tiles)))
        best = max(picks, key=lambda j: (far[j], -j))
        if far[best] <= 0:
            best = int(np.argmax(near))
        x, y = tiles[best]
        out.append((x, y))
        near = np.minimum(near, (xs - x) ** 2 + (ys - y) ** 2)
    return out


def grow_shapes(land: Land, caps: Sequence[int], rng: random.Random) -> Layout:
    """One place per cap grown from anchors spread over the largest land mass, each up to
    its cap, then one pocket per piece of land no anchor reached. It never retries."""
    anchors = spread_anchors(land, len(caps), rng)
    return grow(land, anchors, caps[: len(anchors)], rng)


def grow_around(
    land: Land, homes: Sequence[tuple[Tile, int]], caps: Sequence[int], rng: random.Random
) -> Layout:
    """The homes first, then the other places on the land they leave. Home ``i`` is place
    ``i``: it holds the whole room around its point and grows to its planned size. One place
    per cap then grows from anchors spread over the largest piece left, the caps scaled to
    the land there is. A piece under ``SIZE_FLOOR`` tiles joins the home beside it, and any
    other piece no anchor reached is a place of its own."""
    points = [p for p, _ in homes]
    rooms = [frozenset(room_tiles(p, room_side())) for p in points]
    sizes = [max(size, len(room)) for (_, size), room in zip(homes, rooms, strict=True)]
    label = claim_regions(land, rooms, sizes, rng)
    rest = [
        [v and z < 0 for v, z in zip(row, held, strict=True)]
        for row, held in zip(land, label, strict=True)
    ]
    pieces = components(frozenset((x, y) for y, r in enumerate(rest) for x, v in enumerate(r) if v))
    tiles = collections.Counter(pieces.values())
    for (x, y), piece in pieces.items():
        if tiles[piece] < SIZE_FLOOR:
            rest[y][x] = False
    if any(v for row in rest for v in row):
        left = sum(n for n in tiles.values() if n >= SIZE_FLOOR)
        share = left / max(1, sum(caps))
        room = caps[: max(1, left // MIN_PLACE_AREA)]
        others = grow_shapes(rest, [max(SIZE_FLOOR, round(c * share)) for c in room], rng)
        anchors = (*points, *others.anchors)
        for y, row in enumerate(others.label):
            for x, z in enumerate(row):
                if z >= 0:
                    label[y][x] = z + len(homes)
    else:
        anchors = tuple(points)
    attach_leftovers(land, label)
    places = 1 + max((z for row in label for z in row), default=-1)
    return Layout(label, anchors, places)
