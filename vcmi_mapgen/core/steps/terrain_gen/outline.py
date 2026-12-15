"""The outline of a place. A home grows round and uneven around its point, and no place keeps
the shape of a box: one that is nearly all one rectangle, or runs straight against its
neighbours for most of its width, trades its corners for tiles along its sides."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Collection, Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import replace
from typing import cast

import numpy as np

from vcmi_mapgen.core.grid.noise import value_noise
from vcmi_mapgen.core.grid.quota import NEIGHBOURS, REACH, Field, cuts, flood
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.steps.terrain_gen.place_map import (
    label_adjacency,
    label_borders,
    place_tiles,
    reconcile_places,
)
from vcmi_mapgen.core.steps.terrain_gen.result import LevelPlaces

SWAY = 0.22
"""How far noise moves an outline, over the radius of its place."""

BOX_SHARE = 0.72
"""A place whose largest rectangle holds more than this share of its tiles is a box. A disc
holds 0.64."""

BOX_RUN = 0.65
"""A place with a straight border longer than this, over the root of its tiles, is a box."""

MIN_BOX = 30
"""Under this many tiles a place has no shape to read."""

LAND_ROUNDS = 20
"""How many times every box of a level trades tiles with its neighbours alone."""

ROUNDS = 40
"""How many times every box of a level is bent before the rest are left. Past ``LAND_ROUNDS``
a box also trades with the water or the rock around it."""

PAINT_ROUNDS = 16
"""How many times a painted level is bent and painted again before its last boxes are left."""

BENT_ROUNDS = 4
"""How many painted rounds a neutral box gets before it joins its neighbour."""

type Labels = list[list[int]]


def outline_sway(shape: tuple[int, int], size: float, rng: random.Random) -> Field:
    """The noise that bends the outline of one place of ``size`` tiles on a map of ``shape``
    rows and columns, in tiles: waves about as long as its radius, with shorter ones over
    them, scaled to ``SWAY`` of that radius."""
    radius = math.sqrt(size / math.pi)
    total = np.zeros(shape, dtype=np.float64)
    for wave, amp in ((radius, 1.0), (radius / 2, 0.5)):
        octave = value_noise(shape[1], shape[0], max(2, round(wave)), rng)
        total += amp * np.asarray(octave, dtype=np.float64)
    return total * (SWAY * radius)


def grow_homes(
    land: Sequence[Sequence[bool]], homes: Sequence[tuple[Tile, int]], rng: random.Random
) -> Labels:
    """The home of each ``(point, size)`` as a label grid, -1 on land no home holds. Each home
    takes the land nearest its point in a straight line, swayed by its own noise."""
    shape = len(land), len(land[0])
    label = [[-1] * shape[1] for _ in land]
    sways = [outline_sway(shape, size, rng) / REACH for _, size in homes]
    flood([list(row) for row in land], label, [p for p, _ in homes], [s for _, s in homes], sways)
    return label


def rectangle_share(tiles: AbstractSet[Tile]) -> float:
    """The share of ``tiles`` the largest rectangle inside them holds."""
    xs, ys = [x for x, _ in tiles], [y for _, y in tiles]
    x0, width = min(xs), max(xs) - min(xs) + 1
    heights = [0] * (width + 1)
    best = 0
    for y in range(min(ys), max(ys) + 1):
        stack: list[tuple[int, int]] = []
        for i in range(width + 1):
            heights[i] = heights[i] + 1 if (x0 + i, y) in tiles else 0
            start = i
            while stack and stack[-1][1] >= heights[i]:
                start, tall = stack.pop()
                best = max(best, tall * (i - start))
            stack.append((start, heights[i]))
    return best / len(tiles)


def straight_run(label: Sequence[Sequence[int]], tiles: AbstractSet[Tile]) -> int:
    """The longest straight border of ``tiles`` against other places of ``label``, in tiles.
    The edge of the map and the shore are no border."""
    side_h, side_w = len(label), len(label[0])
    best = 0
    for dx, dy in NEIGHBOURS:
        edge = {
            (x, y)
            for x, y in tiles
            if (x + dx, y + dy) not in tiles
            and 0 <= x + dx < side_w
            and 0 <= y + dy < side_h
            and label[y + dy][x + dx] >= 0
        }
        sx, sy = abs(dy), abs(dx)
        for x, y in edge:
            if (x - sx, y - sy) not in edge:
                n = 1
                while (x + n * sx, y + n * sy) in edge:
                    n += 1
                best = max(best, n)
    return best


def boxy(label: Sequence[Sequence[int]], tiles: AbstractSet[Tile]) -> bool:
    """Whether the place of ``tiles`` reads as a square or a rectangle on ``label``."""
    if len(tiles) < MIN_BOX:
        return False
    run = straight_run(label, tiles) / math.sqrt(len(tiles))
    return run > BOX_RUN or rectangle_share(tiles) > BOX_SHARE


def unbox(
    label: Sequence[Sequence[int]], rng: random.Random, pinned: Collection[Tile] = ()
) -> Labels:
    """``label`` with every box bent out of shape. A box gives a neighbour its tiles farthest
    from its middle and takes the nearest ones of its neighbours, so it keeps its size and
    every place keeps one piece. A box its neighbours cannot bend, such as an island, trades
    with the water or the rock instead, where that neither joins nor parts two places. A
    ``pinned`` tile never changes place."""
    bender = _Bender(label, frozenset(pinned))
    for n in range(ROUNDS):
        boxes = bender.boxes()
        if not boxes:
            break
        for z in boxes:
            bender.bend(z, n >= LAND_ROUNDS, rng)
    return bender.label


def count_boxes(label: Sequence[Sequence[int]]) -> int:
    """How many places of ``label`` read as a box."""
    return sum(boxy(label, tiles) for tiles in place_tiles(label).values())


def absorb_boxes(plan: LevelPlaces) -> Labels:
    """The labels of ``plan`` with every box no player owns joined to the neutral place it
    borders on the most tiles. A box with no neutral neighbour stays."""
    label = [list(row) for row in plan.label]
    neutral = {z for z, place in plan.places.items() if place.owner is None}
    for z in sorted(z for z, tiles in place_tiles(label).items() if boxy(label, tiles)):
        borders = {
            (b if a == z else a): n for (a, b), n in label_borders(label).items() if z in (a, b)
        }
        near = [q for q in borders if q in neutral]
        if z in neutral and near:
            host = max(near, key=lambda q: (borders[q], -q))
            label = [[host if v == z else v for v in row] for row in label]
    return label


def unbox_painted(
    grid: list[list[Terrain]],
    plan: LevelPlaces,
    mend: Callable[[list[list[int]]], list[list[Terrain]]],
    rng: random.Random,
    pinned: Collection[Tile] = (),
) -> tuple[list[list[Terrain]], LevelPlaces]:
    """The painted ``grid`` and its places ``plan`` with no box left. ``mend`` makes a grid
    of terrain ids drawable, and can square a place off again, so each round bends the
    boxes, paints the land they traded and mends it. A neutral box the paint keeps squaring
    off joins its neighbour after ``BENT_ROUNDS``. The round with the fewest boxes wins."""
    barrier = next((t for row in grid for t in row if not t.is_land), Terrain.WATER)
    best = grid, plan
    fewest = count_boxes(plan.label)
    for n in range(PAINT_ROUNDS):
        if not fewest:
            break
        start = plan.label if n < BENT_ROUNDS else absorb_boxes(plan)
        label = unbox(start, rng, pinned)
        ids = [
            [
                t.value if z == old else plan.places[z].dominant.value if z >= 0 else barrier.value
                for t, old, z in zip(*rows, strict=True)
            ]
            for rows in zip(grid, plan.label, label, strict=True)
        ]
        grid = mend(ids)
        plan = reconcile_places(grid, replace(plan, label=label, adjacency=label_adjacency(label)))
        left = count_boxes(plan.label)
        if left < fewest:
            best, fewest = (grid, plan), left
    return best


class _Bender:
    """A label grid whose places trade tiles one for one."""

    def __init__(self, label: Sequence[Sequence[int]], pinned: AbstractSet[Tile]) -> None:
        self.label: Labels = [list(row) for row in label]
        self.places: dict[int, set[Tile]] = place_tiles(self.label)
        self.pinned: AbstractSet[Tile] = pinned
        self._boxes: set[int] = set()
        self._changed: set[int] = set(self.places)

    def boxes(self) -> list[int]:
        """The places that read as a box. Only a place whose outline changed since the last
        call is judged again."""
        for z in self._changed:
            if z >= 0 and boxy(self.label, self.places[z]):
                self._boxes.add(z)
            else:
                self._boxes.discard(z)
        self._changed.clear()
        return sorted(self._boxes)

    def bend(self, z: int, shore: bool, rng: random.Random) -> None:
        """Trade the farthest tiles of place ``z`` for nearer ones until it is no box or no
        trade is left, with the water and the rock too when ``shore``."""
        tiles = self.places[z]
        far = self._distance(tiles, rng)
        step = max(1, len(tiles) // 40)
        for _ in range(len(tiles) // (2 * step)):
            if not self._trade(z, shore, far, step) or not boxy(self.label, tiles):
                return

    def _distance(
        self, tiles: AbstractSet[Tile], rng: random.Random
    ) -> Callable[[Tile], tuple[float, Tile]]:
        """The order of tiles from the middle of ``tiles`` out, along an oval as long and as
        wide as they are, swayed by noise."""
        size = len(tiles)
        radius = math.sqrt(size / math.pi)
        mx, my = sum(x for x, _ in tiles) / size, sum(y for _, y in tiles) / size
        wide = max(1.0, math.sqrt(sum((x - mx) ** 2 for x, _ in tiles) / size))
        tall = max(1.0, math.sqrt(sum((y - my) ** 2 for _, y in tiles) / size))
        pad = math.ceil(radius)
        x0, y0 = min(x for x, _ in tiles) - pad, min(y for _, y in tiles) - pad
        across = max(x for x, _ in tiles) + pad - x0
        down = max(y for _, y in tiles) + pad - y0
        noise = outline_sway((down + 1, across + 1), size, rng)
        sway = cast("list[list[float]]", noise.tolist())

        def far(t: Tile) -> tuple[float, Tile]:
            reach = math.hypot((t[0] - mx) / wide, (t[1] - my) / tall) * radius / 2
            u, v = min(max(t[0] - x0, 0), across), min(max(t[1] - y0, 0), down)
            return reach + sway[v][u], t

        return far

    def _trade(
        self, z: int, shore: bool, far: Callable[[Tile], tuple[float, Tile]], most: int
    ) -> bool:
        """Give up to ``most`` of the farthest tiles of ``z`` away and take as many of the
        nearest ones around it. Returns whether any tile changed place."""
        around = {t: self._beside(t) for t in self.places[z]}
        rim = [
            t for t, near in around.items() if any(self._open(t, side, z, shore) for side in near)
        ]
        outer = {q for near in around.values() for q in near if self._open(q, q, z, shore)}
        gives = self._free(sorted(rim, key=far, reverse=True))
        takes = self._free(sorted(outer, key=far))
        traded = False
        for _, give, take in zip(range(most), gives, takes, strict=False):
            if far(take) >= far(give):
                break
            near = [
                self.label[v][u]
                for u, v in self._beside(give)
                if self._open(give, (u, v), z, shore)
            ]
            if not near:
                continue
            self._move(give, max(near, key=lambda p: (near.count(p), -p)))
            traded = True
            touching = any(self.label[v][u] == z for u, v in self._beside(take))
            if touching and not cuts(self.label, *take) and self._open(take, take, z, shore):
                self._move(take, z)
        return traded

    def _free(self, ranked: Sequence[Tile]) -> Iterator[Tile]:
        """The tiles of ``ranked`` that may leave their place, each judged as it is reached."""
        return (t for t in ranked if t not in self.pinned and not cuts(self.label, *t))

    def _open(self, t: Tile, side: Tile, z: int, shore: bool) -> bool:
        """Whether tile ``t`` may change hands between ``z`` and the holder of ``side``."""
        other = self.label[side[1]][side[0]]
        return other != z and (other >= 0 or (shore and self._alone(t, z)))

    def _alone(self, t: Tile, z: int) -> bool:
        x, y = t
        return all(
            self.label[v][u] in (-1, z)
            for v in range(max(0, y - 1), min(len(self.label), y + 2))
            for u in range(max(0, x - 1), min(len(self.label[0]), x + 2))
        )

    def _beside(self, t: Tile) -> list[Tile]:
        x, y = t
        return [
            (x + dx, y + dy)
            for dx, dy in NEIGHBOURS
            if 0 <= x + dx < len(self.label[0]) and 0 <= y + dy < len(self.label)
        ]

    def _move(self, t: Tile, to: int) -> None:
        old = self.label[t[1]][t[0]]
        if old >= 0:
            self.places[old].discard(t)
        if to >= 0:
            self.places[to].add(t)
        self.label[t[1]][t[0]] = to
        self._changed |= {old, to, *(self.label[v][u] for u, v in self._beside(t))}
