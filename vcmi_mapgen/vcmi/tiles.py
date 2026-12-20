"""Tile art: which picture each tile of a terrain grid shows.

A `Cell` is one tile as VCMI draws it: the terrain, the frame (`view`), the mirror flag
(`m`) and any river or road with its own frame and flip. `tile` gives each tile of a
`Terrain` grid the frame and flip the corpus maps use for the same terrain with the same
eight neighbours, so shores, beaches and land-land blends come out as the editor draws them.
It backs off from the exact eight neighbours to the four orthogonal ones, then to a clean
interior frame. A road tile gets the road frame and flip the corpus uses for the same
pattern of road neighbours, backing off the same way. Tiling draws no random number, so the
exported map and the PNG render show the same art.

A tile string is VCMI's: the terrain prefix, frame and flip, then the road's code, frame and
flip, then the river's. The codes are the ``shortIdentifier`` values of VCMI's
``config/roads.json`` and ``config/rivers.json``.

`THIN_DRAWABLE` names the terrains whose tilesets can draw a shape one tile wide. Terrain
generation passes it to despeckle, which erodes one-wide shapes of every other terrain.
"""

from __future__ import annotations

import collections
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.vcmi.terrain import prefix_of, terrain_of

type ViewMirror = tuple[int, int]
type SigTable = dict[tuple[int, tuple[int, ...]], collections.Counter[ViewMirror]]
type MaskTable = dict[int, collections.Counter[ViewMirror]]

THIN_DRAWABLE: frozenset[Terrain] = frozenset({Terrain.DIRT, Terrain.SAND})
"""Sand has no transitions of its own, so a sand tile always renders clean. Dirt draws no
transition against normal land terrains (the neighbour draws the dirt border), while
despeckle still erodes 1-wide dirt shapes against sand, water, or rock where dirt must
draw its own sand border. Every other terrain needs a 2x2 square of its own: the corpus
tiles of those terrains in no such square are corners cut on two opposite sides, 0.36% of
subterranean and under 0.1% of the rest bar surface subterranean, and none is a straight
strip. A strip one tile wide would render as an abrupt untransitioned square."""

CLEAN_VIEWS: dict[int, list[int]] = {
    0: [21, 22, 23, 24, 25, 26, 27, 28, 29],
    1: [0, 1, 2, 3, 4, 5, 6, 7],
    2: [49, 50, 51, 52, 53, 54, 55, 56],
    3: [49, 50, 51, 52, 53, 54, 55, 56],
    4: [49, 50, 51, 52, 53, 54, 55, 56],
    5: [49, 50, 51, 52, 53, 54, 55, 56],
    6: [49, 50, 51, 52, 53, 54, 55, 56],
    7: [49, 50, 51, 52, 53, 54, 55, 56],
    8: [21, 22, 23, 24, 25, 26, 27, 28, 29],
    9: [0, 1, 2, 3, 4, 5, 6, 7],
}
"""Per terrain, the clean interior frames the corpus uses on tiles whose four neighbours
share their terrain. The low frames land on transition art for most terrains, which reads
as patchy ground."""

RIVER = {1: "rw", 2: "ri", 3: "rm", 4: "rl"}
_RIVER_REV = {v: k for k, v in RIVER.items()}
ROAD: dict[Road, str] = {Road.DIRT: "pd", Road.GRAVEL: "pg", Road.COBBLESTONE: "pc"}
_ROAD_REV = {v: k for k, v in ROAD.items()}

_TILE_RE = re.compile(
    r"^(?P<t>[a-z]{2})(?P<view>\d+)(?P<mir>[+|_-])"
    + r"(?:(?P<road>pd|pg|pc)(?P<od>\d+)(?P<om>[+|_-]))?"
    + r"(?:(?P<river>rw|ri|rm|rl)(?P<rd>\d+)(?P<rm>[+|_-]))?$"
)

_NO_ROADS: Mapping[Tile, Road] = MappingProxyType({})

_N8 = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
_DIAG_IDXS = (0, 2, 5, 7)
_ZERO4 = (0, 0, 0, 0)
_SAND_BORDER = frozenset({int(Terrain.SAND), int(Terrain.WATER), int(Terrain.ROCK)})
_BARRIER_TERRAIN = frozenset({int(Terrain.WATER), int(Terrain.ROCK)})


def border_class(center: int, nb: int) -> int:
    """VCMI's transition border class for neighbour ``nb`` around ``center`` (from
    ``terrainViewPatterns.json``): 0 for native (no transition drawn on ``center``),
    1 for dirt border, and 2 for sand border."""
    if center == int(Terrain.SAND):
        return 0
    if center in _BARRIER_TERRAIN:
        return 0 if nb == center else 2
    if center == int(Terrain.DIRT):
        return 2 if nb in _SAND_BORDER else 0
    if nb == center:
        return 0
    return 2 if nb in _SAND_BORDER else 1


def border_sig(center: int, sig: tuple[int, ...]) -> tuple[int, ...]:
    """Map an 8- or 4-neighbour terrain signature to VCMI's canonical border classes."""
    return tuple(border_class(center, v) for v in sig)


def _build_class_tables(exact: SigTable, four: SigTable) -> tuple[SigTable, SigTable]:
    cls_exact: dict[tuple[int, tuple[int, ...]], collections.Counter[ViewMirror]] = (
        collections.defaultdict(collections.Counter)
    )
    cls_four: dict[tuple[int, tuple[int, ...]], collections.Counter[ViewMirror]] = (
        collections.defaultdict(collections.Counter)
    )
    for (t, sig), cnt in exact.items():
        cs = border_sig(t, sig)
        cls_exact[(t, cs)].update(cnt)
        if not four:
            f4 = four_of(cs)
            if f4 != _ZERO4:
                cls_four[(t, f4)].update(cnt)
    for (t, sig4), cnt in four.items():
        f4 = border_sig(t, sig4)
        if f4 != _ZERO4:
            cls_four[(t, f4)].update(cnt)
    return dict(cls_exact), dict(cls_four)


@dataclass(frozen=True, slots=True)
class Cell:
    t: int
    view: int = 0
    m: int = 0
    rt: int = 0
    rd: int = 0
    ot: int = 0
    od: int = 0
    rm: int = 0
    om: int = 0


@dataclass(frozen=True, slots=True)
class TilerTables:
    """The frames the corpus uses, counted per tile: ``exact`` keyed by terrain and the eight
    neighbour terrains, ``four`` keyed by terrain and the N, W, E, S neighbours, and
    ``clean`` keyed by terrain for tiles whose eight neighbours all share it. ``class_exact``
    and ``class_four`` aggregate those counts under VCMI's canonical border classes so mixed
    neighbours that share a transition art class resolve identically. The road frames are
    counted per road tile: ``road_exact`` keyed by the ``road_mask`` of its eight neighbours
    and ``road_four`` keyed by the mask of its N, W, E, S neighbours alone."""

    exact: SigTable
    four: SigTable
    clean: dict[int, collections.Counter[ViewMirror]]
    road_exact: MaskTable = field(default_factory=dict[int, collections.Counter[ViewMirror]])
    road_four: MaskTable = field(default_factory=dict[int, collections.Counter[ViewMirror]])
    class_exact: SigTable = field(init=False, repr=False, compare=False)
    class_four: SigTable = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        cls_exact, cls_four = _build_class_tables(self.exact, self.four)
        object.__setattr__(self, "class_exact", cls_exact)
        object.__setattr__(self, "class_four", cls_four)


def neighbours8(grid: Sequence[Sequence[int]], x: int, y: int) -> tuple[int, ...]:
    """The terrains of the eight tiles around ``(x, y)``. A tile off the map reads as the
    centre's own terrain."""
    H, W = len(grid), len(grid[0])
    t = grid[y][x]
    return tuple(
        grid[y + dy][x + dx] if 0 <= x + dx < W and 0 <= y + dy < H else t for dx, dy in _N8
    )


def four_of(sig: tuple[int, ...]) -> tuple[int, ...]:
    return (sig[1], sig[3], sig[4], sig[6])


def road_mask(roads: Mapping[Tile, int], x: int, y: int) -> int:
    """One bit per neighbour of ``(x, y)`` in the order of ``neighbours8``, set when that
    neighbour carries a road of any type."""
    return sum(1 << i for i, (dx, dy) in enumerate(_N8) if (x + dx, y + dy) in roads)


ROAD_FOUR_BITS = 0b01011010
_ROAD_N = 1 << 1
_ROAD_W = 1 << 3
_ROAD_E = 1 << 4
_ROAD_S = 1 << 6

_BASE_ROAD_EDGES: tuple[int, ...] = (
    _ROAD_E | _ROAD_S,
    _ROAD_E | _ROAD_S,
    _ROAD_E | _ROAD_S,
    _ROAD_E | _ROAD_S,
    _ROAD_E | _ROAD_S,
    _ROAD_E | _ROAD_S,
    _ROAD_N | _ROAD_E | _ROAD_S,
    _ROAD_N | _ROAD_E | _ROAD_S,
    _ROAD_W | _ROAD_E | _ROAD_S,
    _ROAD_W | _ROAD_E | _ROAD_S,
    _ROAD_N | _ROAD_S,
    _ROAD_N | _ROAD_S,
    _ROAD_W | _ROAD_E,
    _ROAD_W | _ROAD_E,
    _ROAD_S,
    _ROAD_E,
    _ROAD_N | _ROAD_W | _ROAD_E | _ROAD_S,
)

_FALLBACK_ROAD: dict[int, ViewMirror] = {
    0: (14, 2),
    _ROAD_N: (14, 2),
    _ROAD_S: (14, 0),
    _ROAD_E: (15, 0),
    _ROAD_W: (15, 1),
    _ROAD_N | _ROAD_S: (10, 0),
    _ROAD_W | _ROAD_E: (12, 0),
    _ROAD_E | _ROAD_S: (0, 0),
    _ROAD_W | _ROAD_S: (0, 1),
    _ROAD_N | _ROAD_E: (0, 2),
    _ROAD_N | _ROAD_W: (0, 3),
    _ROAD_N | _ROAD_E | _ROAD_S: (6, 0),
    _ROAD_N | _ROAD_W | _ROAD_S: (6, 1),
    _ROAD_W | _ROAD_E | _ROAD_S: (8, 0),
    _ROAD_N | _ROAD_W | _ROAD_E: (8, 2),
    _ROAD_N | _ROAD_W | _ROAD_E | _ROAD_S: (16, 0),
}


def road_frame_edges(od: int, om: int) -> int:
    if not 0 <= od < len(_BASE_ROAD_EDGES):
        return 0
    edges = _BASE_ROAD_EDGES[od]
    if om & 1:
        west = edges & _ROAD_W
        east = edges & _ROAD_E
        edges = (edges & ~(_ROAD_W | _ROAD_E)) | (_ROAD_E if west else 0) | (_ROAD_W if east else 0)
    if om & 2:
        north = edges & _ROAD_N
        south = edges & _ROAD_S
        edges = (
            (edges & ~(_ROAD_N | _ROAD_S)) | (_ROAD_S if north else 0) | (_ROAD_N if south else 0)
        )
    return edges


def _matching_road(
    hit: collections.Counter[ViewMirror] | None, four: int
) -> collections.Counter[ViewMirror]:
    if not hit:
        return collections.Counter()
    if four == 0:
        return hit
    return collections.Counter(
        {vm: n for vm, n in hit.items() if road_frame_edges(vm[0], vm[1]) == four}
    )


VARIANT_SHARE = 0.25
"""A road frame counts as a variant of its pattern's most common frame when the corpus draws
it at least this share as often. The corpus alternates such variants, for example the two
straight frames, so the tiler picks one by position."""


def _road_frame(mask: int, x: int, y: int, tables: TilerTables) -> ViewMirror:
    four = mask & ROAD_FOUR_BITS
    hit = _matching_road(tables.road_exact.get(mask), four) or _matching_road(
        tables.road_four.get(four), four
    )
    if not hit:
        return _FALLBACK_ROAD.get(four, (14, 2))
    ranked = hit.most_common()
    opts = sorted(vm for vm, n in ranked if n >= VARIANT_SHARE * ranked[0][1])
    return opts[(x * 7 + y * 13) % len(opts)]


def _clean_cell(t: int, x: int, y: int) -> Cell:
    vs = CLEAN_VIEWS.get(t, [49, 50, 51, 52, 53, 54, 55, 56])
    return Cell(t=t, view=vs[(x * 7 + y * 13) % len(vs)])


def _border_hit(
    t: int, cs: tuple[int, ...], tables: TilerTables
) -> collections.Counter[ViewMirror] | None:
    hit = tables.class_exact.get((t, cs))
    if hit:
        return hit
    f4 = four_of(cs)
    if f4 != _ZERO4:
        hit = tables.class_four.get((t, f4))
        if not hit and 1 in f4 and 2 in f4:
            dom = 2 if f4.count(2) >= f4.count(1) else 1
            hit = tables.class_four.get((t, tuple(dom if v else 0 for v in f4)))
        return hit
    for idx in _DIAG_IDXS:
        if cs[idx] != 0:
            single = tuple(cs[i] if i == idx else 0 for i in range(8))
            hit = tables.class_exact.get((t, single))
            if hit:
                return hit
    return None


def _tile_cell(t: int, sig: tuple[int, ...], x: int, y: int, tables: TilerTables) -> Cell:
    cs = border_sig(t, sig)
    if all(v == 0 for v in cs):
        cc = tables.clean.get(t)
        if cc:
            opts = [vm for vm, _ in cc.most_common(8)]
            view, mm = opts[(x * 7 + y * 13) % len(opts)]
            return Cell(t=t, view=view, m=mm)
        return _clean_cell(t, x, y)
    hit = _border_hit(t, cs, tables)
    if not hit:
        return _clean_cell(t, x, y)
    view, mm = hit.most_common(1)[0][0]
    return Cell(t=t, view=view, m=mm)


def tile(
    terrain: Sequence[Sequence[Terrain]],
    tables: TilerTables,
    roads: Mapping[Tile, Road] = _NO_ROADS,
) -> list[list[Cell]]:
    """Each tile of ``terrain`` with the frame and flip the corpus uses for it, and the road
    of ``roads`` with its frame and flip where a tile carries one."""
    grid = [[int(t) for t in row] for row in terrain]
    cells = [
        [_tile_cell(t, neighbours8(grid, x, y), x, y, tables) for x, t in enumerate(row)]
        for y, row in enumerate(grid)
    ]
    for (x, y), road in sorted(roads.items()):
        od, om = _road_frame(road_mask(roads, x, y), x, y, tables)
        c = cells[y][x]
        cells[y][x] = Cell(c.t, c.view, c.m, ot=int(road), od=od, om=om)
    return cells


def _mir(m: int) -> str:
    h, v = m & 1, m & 2
    return "+" if (h and v) else "|" if v else "-" if h else "_"


def _mir_code(ch: str) -> int:
    return {"+": 3, "|": 2, "-": 1, "_": 0}[ch]


def tile_string(c: Cell) -> str:
    s = f"{prefix_of(c.t)}{c.view}{_mir(c.m)}"
    if c.ot:
        s += f"{ROAD[Road(c.ot)]}{c.od}{_mir(c.om)}"
    if c.rt:
        s += f"{RIVER[c.rt]}{c.rd}{_mir(c.rm)}"
    return s


def tile_strings(
    terrain: Sequence[Sequence[Terrain]],
    tables: TilerTables,
    roads: Mapping[Tile, Road] = _NO_ROADS,
) -> list[list[str]]:
    return [[tile_string(c) for c in row] for row in tile(terrain, tables, roads)]


def decode_tile_string(s: str) -> Cell:
    """Inverse of `tile_string`: a VCMI tile token to its `Cell`."""
    m = _TILE_RE.match(s)
    if not m:
        raise ValueError(f"not a VCMI tile string: {s!r}")
    road, river = m["road"], m["river"]
    return Cell(
        t=int(terrain_of(m["t"])),
        view=int(m["view"]),
        m=_mir_code(m["mir"]),
        rt=_RIVER_REV.get(river, 0),
        rd=int(m["rd"]) if river else 0,
        ot=int(_ROAD_REV[road]) if road else 0,
        od=int(m["od"]) if road else 0,
        rm=_mir_code(m["rm"]) if river else 0,
        om=_mir_code(m["om"]) if road else 0,
    )
