"""Despeckle: merge terrain slivers into the terrain around them, so generated terrain
reads as coherent regions and does not fragment the map into unplayable sliver zones."""

import collections
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.terrain import Terrain

MIN_TERRAIN_PATCH = 4
"""A patch, which becomes a zone, keeps its terrain with more than this many tiles, or with
exactly this many in a compact 2x2 square. Anything smaller, and every narrow four-tile
shape, merges into its dominant land neighbour. Hardcoded, not mined."""

_NB4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
_NB8 = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
_SQUARES = tuple(((dx, 0), (0, dy), (dx, dy)) for dx in (-1, 1) for dy in (-1, 1))
_OPPOSITE = (
    ((0, -1), ((-1, 1), (1, 1))),
    ((0, 1), ((-1, -1), (1, -1))),
    ((-1, 0), ((1, -1), (1, 1))),
    ((1, 0), ((-1, -1), (-1, 1))),
)
_CORNERS = ((-1, -1), (1, -1), (-1, 1), (1, 1))
_SAND_BORDER = frozenset({int(Terrain.SAND), int(Terrain.WATER), int(Terrain.ROCK)})
_NOT_SAND_BORDER = frozenset(int(t) for t in Terrain) - _SAND_BORDER
_ROCK = frozenset({int(Terrain.ROCK)})
_BARRIERS = frozenset(int(t) for t in Terrain if t.is_barrier)
MAX_ROUNDS = 24

type Edit = dict[Tile, int]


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

    def _holds(self, x: int, y: int, kin: Collection[int]) -> bool:
        """Whether ``(x, y)`` carries a terrain of ``kin``. A tile off the map does."""
        ids = self.ids
        return not (0 <= y < len(ids) and 0 <= x < len(ids[0])) or ids[y][x] in kin

    def _in_square(self, x: int, y: int, kin: Collection[int]) -> bool:
        """Whether some 2x2 square over ``(x, y)`` carries only terrains of ``kin``."""
        return any(all(self._holds(x + dx, y + dy, kin) for dx, dy in sq) for sq in _SQUARES)

    def _pinched(self, x: int, y: int) -> bool:
        """Whether the rock tile ``(x, y)`` is open on two corners inside rock, or on one
        side and a corner across from it."""
        sides = [
            side for side in _OPPOSITE if not self._holds(x + side[0][0], y + side[0][1], _ROCK)
        ]
        if len(sides) > 1:
            return False
        corners = sides[0][1] if sides else _CORNERS
        gaps = sum(not self._holds(x + dx, y + dy, _ROCK) for dx, dy in corners)
        return gaps > (0 if sides else 1)

    def undrawable(self, x: int, y: int) -> bool:
        """Whether no tile art draws ``(x, y)`` beside its neighbours: a tile outside
        ``thin_drawable`` in no 2x2 square of its terrain, a ``DIRT`` tile in no 2x2 square
        clear of sand, water and rock, or a pinched rock tile."""
        t = self.ids[y][x]
        if t not in self.thin_drawable and not self._in_square(x, y, (t,)):
            return True
        if t == Terrain.DIRT:
            return not self._in_square(x, y, _NOT_SAND_BORDER)
        return t == Terrain.ROCK and not self.keep_barriers and self._pinched(x, y)

    def _allowed(self, tile: Tile, t: int) -> bool:
        here = self.ids[tile[1]][tile[0]]
        if self.keep_barriers and (here in _BARRIERS or t in _BARRIERS):
            return False
        return t not in _BARRIERS or tile not in self.protect

    def _around(self, tiles: Iterable[Tile]) -> set[Tile]:
        H, W = len(self.ids), len(self.ids[0])
        return {
            (x + dx, y + dy)
            for x, y in tiles
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            if 0 <= x + dx < W and 0 <= y + dy < H
        }

    def _write(self, edit: Edit) -> Edit:
        """Apply ``edit`` and return the edit that undoes it."""
        undo = {(x, y): self.ids[y][x] for x, y in edit}
        for (x, y), t in edit.items():
            self.ids[y][x] = t
        return undo

    def _gain(self, edit: Edit) -> int:
        """How many undrawable tiles ``edit`` removes, negative when it adds some."""
        near = self._around(edit)
        before = sum(self.undrawable(x, y) for x, y in near)
        undo = self._write(edit)
        after = sum(self.undrawable(x, y) for x, y in near)
        _ = self._write(undo)
        return before - after

    def _erosion(self, x: int, y: int) -> int | None:
        """The terrain ``(x, y)`` erodes into: for dirt the sand, water or rock it borders
        most, for any other terrain the neighbour ``dominant_neighbour`` gives."""
        t = self.ids[y][x]
        sand = self.dominant_sand_border(x, y) if t == Terrain.DIRT else None
        return self.dominant_neighbour([(x, y)], t) if sand is None else sand

    def _edits(self, x: int, y: int) -> Iterator[Edit]:
        """Every edit that may make ``(x, y)`` drawable: the tile in a neighbour's terrain,
        then each 2x2 square over it filled with its own terrain or a neighbour's."""
        ids = self.ids
        H, W = len(ids), len(ids[0])
        near = [(x + dx, y + dy) for dx, dy in _NB8 if 0 <= x + dx < W and 0 <= y + dy < H]
        kinds = list(dict.fromkeys([ids[y][x], *(ids[b][a] for a, b in near)]))
        squares = [[(x, y), *((x + dx, y + dy) for dx, dy in sq)] for sq in _SQUARES]
        for tiles in ([(x, y)], *squares):
            for t in kinds:
                edit = {(a, b): t for a, b in tiles if 0 <= a < W and 0 <= b < H and ids[b][a] != t}
                if edit and all(self._allowed(tile, t) for tile in edit):
                    yield edit

    def _mend(self, x: int, y: int) -> Edit | None:
        """The edit that makes ``(x, y)`` drawable: its erosion when that removes an
        undrawable tile, otherwise the edit that removes the most, the smallest one first.
        None when every edit adds as many as it removes."""
        t = self._erosion(x, y)
        if t is not None and self._allowed((x, y), t) and self._gain({(x, y): t}) > 0:
            return {(x, y): t}
        ranked = [
            (-self._gain(edit), len(edit), i, edit) for i, edit in enumerate(self._edits(x, y))
        ]
        best = min(ranked, key=lambda r: r[:3], default=None)
        return best[3] if best is not None and best[0] < 0 else None

    def erode(self) -> bool:
        """Mend undrawable tiles one at a time, each edit on the grid the last one left.
        Every edit lowers their count, so the erosion ends and never undoes itself."""
        H, W = len(self.ids), len(self.ids[0])
        queue = collections.deque((x, y) for y in range(H) for x in range(W))
        changed = False
        while queue:
            x, y = queue.popleft()
            if not self.undrawable(x, y):
                continue
            edit = self._mend(x, y)
            if edit is not None:
                _ = self._write(edit)
                queue.extend(sorted(self._around(edit)))
                changed = True
        return changed


def despeckle(
    ids: list[list[int]],
    thin_drawable: Collection[Terrain],
    protect: Collection[Tile] = (),
    min_patch: int = MIN_TERRAIN_PATCH,
    keep_barriers: bool = False,
) -> list[list[Terrain]]:
    """Reassign every connected same-terrain patch failing ``keep_patch`` to the terrain it
    borders most, and mend every tile no art draws: a tile outside ``thin_drawable`` in no
    2x2 same-terrain square, a thin ``DIRT`` tile against sand, water or rock, and a rock
    pinch. Water or rock takes a small patch only when no land borders it, and
    ``keep_barriers`` holds the barrier mask fixed. It repeats until no small patch is left
    to merge, since a merge can leave a thin tile. ``protect`` tiles never turn to water or
    rock: an underground tunnel can flank rock on both long sides, and a short stretch of it
    would otherwise out-vote to rock and sever a connection the generator built on
    purpose."""
    work = [row[:] for row in ids]
    despeckler = _Despeckler(
        work, frozenset(int(t) for t in thin_drawable), min_patch, protect, keep_barriers
    )
    for _ in range(MAX_ROUNDS):
        patched = despeckler.absorb_patches()
        eroded = despeckler.erode()
        if not (patched or eroded):
            break
    return [[Terrain(t) for t in row] for row in work]


def undrawable_tiles(
    grid: Sequence[Sequence[Terrain]], thin_drawable: Collection[Terrain]
) -> list[Tile]:
    """Every tile of ``grid`` no art draws, with the barrier mask taken as it is."""
    despeckler = _Despeckler(
        [[int(t) for t in row] for row in grid],
        frozenset(int(t) for t in thin_drawable),
        0,
        (),
        keep_barriers=True,
    )
    return [
        (x, y) for y, row in enumerate(grid) for x in range(len(row)) if despeckler.undrawable(x, y)
    ]
