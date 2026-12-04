"""Despeckle: merge terrain slivers into the terrain around them, so generated terrain
reads as coherent regions and does not fragment the map into unplayable sliver zones."""

import collections
from collections.abc import Collection
from dataclasses import dataclass
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.terrain import Terrain

MIN_TERRAIN_PATCH = 4
"""A patch, which becomes a zone, keeps its terrain with more than this many tiles, or with
exactly this many in a compact 2x2 square. Anything smaller, and every narrow four-tile
shape, merges into its dominant land neighbour. Hardcoded, not mined."""

_NB4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
_NB8 = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
_SAND_BORDER = (int(Terrain.SAND), int(Terrain.WATER), int(Terrain.ROCK))


def _rock_pinches(ids: list[list[int]]) -> list[Tile]:
    """Rock tiles whose 8-neighbourhood forms an opposing-side pinch (two non-rock corners
    across an interior rock tile, or a straight rock edge with a non-rock notch on the
    opposite side) that no H3 rock border sprite can draw seamlessly."""
    grid = np.array(ids, dtype=np.int64)
    is_rock: NDArray[np.bool_] = np.equal(grid, int(Terrain.ROCK))
    if not bool(np.any(is_rock)):
        return []
    pad: NDArray[np.bool_] = np.pad(is_rock, 1, constant_values=True)
    nw, n, ne = pad[:-2, :-2], pad[:-2, 1:-1], pad[:-2, 2:]
    w, e = pad[1:-1, :-2], pad[1:-1, 2:]
    sw, s, se = pad[2:, :-2], pad[2:, 1:-1], pad[2:, 2:]
    nn, ns, nw_, ne_ = (
        np.logical_not(n),
        np.logical_not(s),
        np.logical_not(w),
        np.logical_not(e),
    )
    cnw, cne, csw, cse = (
        np.logical_not(nw),
        np.logical_not(ne),
        np.logical_not(sw),
        np.logical_not(se),
    )
    diag_open = (
        cnw.astype(np.int64) + cne.astype(np.int64) + csw.astype(np.int64) + cse.astype(np.int64)
    )
    all4 = np.logical_and(np.logical_and(n, s), np.logical_and(w, e))
    p_diag = np.logical_and(all4, np.greater(diag_open, 1))
    p_n = np.logical_and(
        np.logical_and(nn, np.logical_and(w, np.logical_and(e, s))), np.logical_or(csw, cse)
    )
    p_s = np.logical_and(
        np.logical_and(ns, np.logical_and(w, np.logical_and(e, n))), np.logical_or(cnw, cne)
    )
    p_w = np.logical_and(
        np.logical_and(nw_, np.logical_and(n, np.logical_and(s, e))), np.logical_or(cne, cse)
    )
    p_e = np.logical_and(
        np.logical_and(ne_, np.logical_and(n, np.logical_and(s, w))), np.logical_or(cnw, csw)
    )
    pinch = np.logical_or(
        p_diag,
        np.logical_or(np.logical_or(p_n, p_s), np.logical_or(p_w, p_e)),
    )
    ys, xs = np.nonzero(np.logical_and(is_rock, pinch))
    return list(zip(cast(list[int], xs.tolist()), cast(list[int], ys.tolist()), strict=True))


def _thin_tiles(ids: list[list[int]], thin_drawable: Collection[int]) -> list[Tile]:
    """Tiles of a terrain outside ``thin_drawable`` that belong to no 2x2 same-terrain
    square. Off-map tiles count as the same terrain, as the tiler reads them."""
    grid = np.array(ids, dtype=np.int64)
    padded = np.pad(grid, 1, constant_values=-1)
    a, b, c, d = padded[:-1, :-1], padded[1:, :-1], padded[:-1, 1:], padded[1:, 1:]
    top = np.maximum(np.maximum(a, b), np.maximum(c, d))
    square = np.logical_and(
        np.logical_and(_blank_or(a, top), _blank_or(b, top)),
        np.logical_and(_blank_or(c, top), _blank_or(d, top)),
    )
    thick = np.logical_or(
        np.logical_or(square[:-1, :-1], square[1:, :-1]),
        np.logical_or(square[:-1, 1:], square[1:, 1:]),
    )
    thin = np.logical_and(np.logical_not(thick), np.isin(grid, list(thin_drawable), invert=True))
    ys, xs = np.nonzero(thin)
    return list(zip(cast(list[int], xs.tolist()), cast(list[int], ys.tolist()), strict=True))


def _thin_dirt_against_sand_border(ids: list[list[int]]) -> list[Tile]:
    """``DIRT`` tiles belonging to no 2x2 square of non-sand-border land. Dirt draws no
    transition against normal land terrains, so thin dirt inland renders clean, but
    against sand, water, or rock dirt draws its own sand border and has no 1-wide
    peninsula sprite."""
    grid = np.array(ids, dtype=np.int64)
    is_dirt: NDArray[np.bool_] = np.equal(grid, int(Terrain.DIRT))
    if not bool(np.any(is_dirt)):
        return []
    padded = np.pad(grid, 1, constant_values=-1)
    non_sand = np.isin(padded, _SAND_BORDER, invert=True)
    ns_sq = np.logical_and(
        np.logical_and(non_sand[:-1, :-1], non_sand[1:, :-1]),
        np.logical_and(non_sand[:-1, 1:], non_sand[1:, 1:]),
    )
    ns_thick = np.logical_or(
        np.logical_or(ns_sq[:-1, :-1], ns_sq[1:, :-1]),
        np.logical_or(ns_sq[:-1, 1:], ns_sq[1:, 1:]),
    )
    ys, xs = np.nonzero(np.logical_and(is_dirt, np.logical_not(ns_thick)))
    return list(zip(cast(list[int], xs.tolist()), cast(list[int], ys.tolist()), strict=True))


def _blank_or(corner: NDArray[np.int64], top: NDArray[np.int64]) -> NDArray[np.bool_]:
    return np.logical_or(np.equal(corner, -1), np.equal(corner, top))


def keep_patch(tiles: Collection[Tile], min_patch: int = MIN_TERRAIN_PATCH) -> bool:
    """Shape-aware keep rule: more than ``min_patch`` tiles always stays; exactly ``min_patch``
    stays only when compact (bounding box 2x2 — for 4 tiles that forces the full square, the
    one 4-tile shape that isn't a narrow sliver); anything smaller is absorbed."""
    if len(tiles) > min_patch:
        return True
    if len(tiles) == min_patch:
        xs = [x for x, _ in tiles]
        ys = [y for _, y in tiles]
        return max(xs) - min(xs) == 1 and max(ys) - min(ys) == 1
    return False


@dataclass(frozen=True, slots=True)
class _Despeckler:
    ids: list[list[int]]
    thin_drawable: Collection[int]
    min_patch: int
    protect: Collection[Tile]
    keep_barriers: bool = False

    def components(self) -> list[tuple[list[Tile], int]]:
        ids = self.ids
        H, W = len(ids), len(ids[0])
        comp = [[-1] * W for _ in range(H)]
        comps: list[tuple[list[Tile], int]] = []
        cid = 0
        for y in range(H):
            for x in range(W):
                if comp[y][x] >= 0:
                    continue
                t = ids[y][x]
                stack, tiles = [(x, y)], [(x, y)]
                comp[y][x] = cid
                while stack:
                    a, b = stack.pop()
                    for dx, dy in _NB4:
                        nx, ny = a + dx, b + dy
                        if 0 <= nx < W and 0 <= ny < H and comp[ny][nx] < 0 and ids[ny][nx] == t:
                            comp[ny][nx] = cid
                            stack.append((nx, ny))
                            tiles.append((nx, ny))
                comps.append((tiles, t))
                cid += 1
        return comps

    def dominant_neighbour(
        self, tiles: list[Tile], t: int, steps: tuple[Tile, ...] = _NB4
    ) -> int | None:
        ids = self.ids
        H, W = len(ids), len(ids[0])
        nbr_land: collections.Counter[int] = collections.Counter()
        nbr_all: collections.Counter[int] = collections.Counter()
        for x, y in tiles:
            for dx, dy in steps:
                nx, ny = x + dx, y + dy
                if 0 <= nx < W and 0 <= ny < H and ids[ny][nx] != t:
                    nbr_all[ids[ny][nx]] += 1
                    if Terrain(ids[ny][nx]).is_land:
                        nbr_land[ids[ny][nx]] += 1
        nbr = nbr_land or nbr_all
        if nbr:
            return nbr.most_common(1)[0][0]
        return None

    def dominant_sand_border(self, x: int, y: int) -> int | None:
        ids = self.ids
        H, W = len(ids), len(ids[0])
        counts: collections.Counter[int] = collections.Counter()
        for dx, dy in _NB4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and ids[ny][nx] in _SAND_BORDER:
                if self.keep_barriers and Terrain(ids[ny][nx]).is_barrier:
                    continue
                counts[ids[ny][nx]] += 1
        return counts.most_common(1)[0][0] if counts else None

    def absorb_patches(self) -> bool:
        changed = False
        for tiles, t in self.components():
            if self.keep_barriers and Terrain(t).is_barrier:
                continue
            if keep_patch(tiles, self.min_patch) or any(tp in self.protect for tp in tiles):
                continue
            newt = self.dominant_neighbour(tiles, t)
            if newt is not None and not (self.keep_barriers and Terrain(newt).is_barrier):
                for x, y in tiles:
                    self.ids[y][x] = newt
                changed = True
        return changed

    def erode_thin(self) -> bool:
        changed = False
        for x, y in _thin_tiles(self.ids, self.thin_drawable):
            if (x, y) in self.protect:
                continue
            t = self.ids[y][x]
            if self.keep_barriers and Terrain(t).is_barrier:
                continue
            newt = self.dominant_neighbour([(x, y)], t)
            if newt is not None and not (self.keep_barriers and Terrain(newt).is_barrier):
                self.ids[y][x] = newt
                changed = True
        for x, y in _thin_dirt_against_sand_border(self.ids):
            if (x, y) in self.protect:
                continue
            newt = self.dominant_sand_border(x, y)
            if newt is not None:
                self.ids[y][x] = newt
                changed = True
        return changed

    def _pinch_bridge(self, x: int, y: int) -> Tile | None:
        ids = self.ids
        H, W = len(ids), len(ids[0])
        rock = int(Terrain.ROCK)
        for dx, dy, ox, oy in (
            (-1, -1, 0, -1),
            (1, -1, 0, -1),
            (-1, 1, 0, 1),
            (1, 1, 0, 1),
        ):
            cx, cy = x + dx, y + dy
            bx, by = x + ox, y + oy
            if (
                0 <= cx < W
                and 0 <= cy < H
                and ids[cy][cx] != rock
                and 0 <= bx < W
                and 0 <= by < H
                and ids[by][bx] == rock
                and (bx, by) not in self.protect
            ):
                return (bx, by)
        return None

    def erode_rock_pinches(self) -> bool:
        changed = False
        for x, y in _rock_pinches(self.ids):
            if (x, y) in self.protect:
                continue
            t = self.ids[y][x]
            newt = self.dominant_neighbour([(x, y)], t, _NB4)
            if newt is None:
                newt = self.dominant_neighbour([(x, y)], t, _NB8)
                bridge = self._pinch_bridge(x, y)
                if newt is not None and bridge is not None:
                    self.ids[bridge[1]][bridge[0]] = newt
            if newt is not None:
                self.ids[y][x] = newt
                changed = True
        return changed


def despeckle(
    ids: list[list[int]],
    thin_drawable: Collection[Terrain],
    protect: Collection[Tile] = (),
    min_patch: int = MIN_TERRAIN_PATCH,
    keep_barriers: bool = False,
) -> list[list[Terrain]]:
    """Reassign every connected same-terrain patch failing ``keep_patch``, every tile
    outside ``thin_drawable`` in no 2x2 same-terrain square, every thin ``DIRT`` tile
    against sand/water/rock, and every rock pinch with no seamless border sprite to the
    neighbouring terrain it borders most. Water or rock takes a land tile only when no
    land borders it (or when thin dirt protrudes into water/rock), unless ``keep_barriers``
    holds the barrier mask fixed. It repeats until no small patch, thin tile, or rock pinch
    remains, since a merge can expose new ones. ``protect`` tiles are never merged: an
    underground tunnel can flank rock on both long sides, and a short stretch of it would
    otherwise out-vote to rock and sever a connection the generator built on purpose."""
    work = [row[:] for row in ids]
    despeckler = _Despeckler(
        work, frozenset(int(t) for t in thin_drawable), min_patch, protect, keep_barriers
    )
    for _ in range(24):
        patched = despeckler.absorb_patches()
        thinned = despeckler.erode_thin()
        pinched = False if keep_barriers else despeckler.erode_rock_pinches()
        if not (patched or thinned or pinched):
            break
    return [[Terrain(t) for t in row] for row in work]
