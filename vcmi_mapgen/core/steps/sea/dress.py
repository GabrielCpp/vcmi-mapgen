"""One level's water decoration: rocks, reefs and kelp placed at the corpus kind odds until
they block the map's share of the water. Open seas grown first at the map's open share keep
every decoration away, so the decoration gathers in fields as in the corpus. A decoration
never blocks a tile beside a cell a hero steps on from the water or beside a shipyard, and
never splits the sea."""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.model import CoverIndex, Identity, PlacedObject, Role, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.intensity import stoch_round
from vcmi_mapgen.core.priors.water import OPEN_SEA_REACH

SEA_OVERLAY_TILES = 600
MAX_SEA_OVERLAYS = 6
TRIES_PER_SEA_OVERLAY = 40
NEIGHBOURS = tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
STEPS = ((1, 0), (-1, 0), (0, 1), (0, -1))
REACH = tuple(
    (dx, dy)
    for dx in range(-OPEN_SEA_REACH, OPEN_SEA_REACH + 1)
    for dy in range(-OPEN_SEA_REACH, OPEN_SEA_REACH + 1)
)


@dataclass(frozen=True, slots=True)
class SeaLevel:
    """What one level's dressing reads: its water tiles, the tiles a decoration may not
    share, the tiles earlier objects block, the cells a boat must reach, the share of water
    to block, the share of water to keep open sea, the open seas per water tile, and the
    map's side, 0 when the map edge counts as shore."""

    level: int
    water: frozenset[Tile]
    taken: frozenset[Tile]
    blocked: frozenset[Tile]
    visits: frozenset[Tile]
    rate: float
    clear: float = 0.0
    seas: float = 0.0
    size: int = 0


def sea_visits(objs: Iterable[PlacedObject], water: AbstractSet[Tile]) -> frozenset[Tile]:
    """The cells a boat must reach: each visit or entrance cell on the water, and every cell
    of a shipyard, whose boat floats beside it. A hero visits a land object from the land, so
    rocks may hug it as they hug every corpus coast."""
    out: set[Tile] = set()
    for o in objs:
        if o.purpose == Purpose.WATER_TRANSPORT:
            out.update((x, y) for x, y, _b in FP.anchored_cells(o.footprint, o.x, o.y))
        else:
            out.update(t for t in FP.interactive_cells(o.footprint, o.x, o.y) if t in water)
    return frozenset(out)


def held_cells(objs: Iterable[PlacedObject]) -> frozenset[Tile]:
    """The cells a water decoration may not share: each visit, entrance and approach cell. A
    rock may stand under a tree's sprite or beside a building's wall on the coast, as on
    the corpus coasts, where most coast rocks do."""
    return frozenset(
        t
        for o in objs
        for t, role in o.footprint.at(o.x, o.y)
        if role.interactive or role is Role.APPROACH
    )


def dress_level(
    lv: SeaLevel, kinds: Sequence[tuple[Identity, float]], rng: random.Random
) -> list[PlacedObject]:
    """Water decorations for one level. The kinds are drawn by weight until they would block
    ``rate`` of the water, then placed biggest first, so small rocks never fill the gaps a
    reef needs. Each kind tries its own random order of the tiles out of reach of the open
    seas, and a kind with no spot left is dropped, so a hard fit lands at its odds."""
    if not lv.water or not kinds or lv.rate <= 0:
        return []
    goal = round(lv.rate * len(lv.water))
    near = {(x + dx, y + dy) for x, y in lv.visits for dx, dy in (*NEIGHBOURS, (0, 0))}
    seas = open_seas(lv, rng)
    near |= {(x + dx, y + dy) for x, y in seas for dx, dy in REACH}
    tiles = sorted(lv.water - near)
    taken = set(lv.taken)
    passable = set(lv.water) - lv.blocked
    spots: dict[Identity, list[Tile]] = {}
    out: list[PlacedObject] = []
    for ident in sorted(draw_kinds(kinds, goal, rng), key=lambda i: -solid_cells(i)):
        if ident not in spots:
            spots[ident] = rng.sample(tiles, len(tiles))
        free = spots[ident]
        while free:
            x, y = free.pop()
            cells = list(FP.anchored_cells(ident.footprint, x, y))
            if any((cx, cy) not in lv.water or (cx, cy) in taken for cx, cy, _b in cells):
                continue
            solid = {(cx, cy) for cx, cy, b in cells if b}
            if solid & near or not keeps_sea(passable, solid):
                continue
            out.append(PlacedObject.at(ident, (x, y), level=lv.level, purpose=Purpose.DECORATION))
            taken.update((cx, cy) for cx, cy, _b in cells)
            passable -= solid
            break
    return out


def draw_kinds(
    kinds: Sequence[tuple[Identity, float]], goal: int, rng: random.Random
) -> list[Identity]:
    """Kinds drawn by weight until their blocking cells add up to ``goal``. None when no
    kind blocks a cell."""
    if not any(solid_cells(k) for k, _w in kinds):
        return []
    idents = [k for k, _w in kinds]
    weights = [w for _k, w in kinds]
    drawn: list[Identity] = []
    cells = 0
    while cells < goal:
        ident = rng.choices(idents, weights)[0]
        drawn.append(ident)
        cells += solid_cells(ident)
    return drawn


def solid_cells(ident: Identity) -> int:
    """The cells of a decoration that block."""
    return sum(1 for _x, _y, b in FP.anchored_cells(ident.footprint, 0, 0) if b)


def open_seas(lv: SeaLevel, rng: random.Random) -> set[Tile]:
    """The open seas of one level: ``seas`` per water tile, each grown one random edge tile
    at a time from a water tile drawn by its distance from the shore, until they hold
    ``clear`` of the water. The deep water opens first, as in the corpus."""
    goal = round(lv.clear * len(lv.water))
    if goal <= 0:
        return set()
    tiles = sorted(lv.water)
    count = max(1, round(lv.seas * len(tiles)))
    depth = shore_distance(lv.water, lv.size)
    grown: set[Tile] = set()
    edge = rng.choices(tiles, [depth[t] for t in tiles], k=count)
    while edge and len(grown) < goal:
        i = rng.randrange(len(edge))
        edge[i], edge[-1] = edge[-1], edge[i]
        x, y = edge.pop()
        if (x, y) in grown:
            continue
        grown.add((x, y))
        edge.extend(
            t for t in ((x + dx, y + dy) for dx, dy in STEPS) if t in lv.water and t not in grown
        )
    return grown


def shore_distance(water: frozenset[Tile], size: int = 0) -> dict[Tile, int]:
    """Each water tile's king steps to the nearest tile off the water, 1 beside the land.
    The edge of a map of side ``size`` is no shore. With ``size`` 0 every tile off the
    water is shore."""
    depth: dict[Tile, int] = {}
    ring: list[Tile] = []
    for x, y in sorted(water):
        if any(
            (x + dx, y + dy) not in water
            and (not size or (0 <= x + dx < size and 0 <= y + dy < size))
            for dx, dy in NEIGHBOURS
        ):
            depth[(x, y)] = 1
            ring.append((x, y))
    if not ring:
        return dict.fromkeys(water, 1)
    while ring:
        nxt: list[Tile] = []
        for x, y in ring:
            for dx, dy in NEIGHBOURS:
                t = (x + dx, y + dy)
                if t in water and t not in depth:
                    depth[t] = depth[(x, y)] + 1
                    nxt.append(t)
        ring = nxt
    return depth


def keeps_sea(passable: set[Tile], solid: set[Tile]) -> bool:
    """Whether blocking ``solid`` leaves every passable neighbour of it joined to the others
    inside the box around it, so no sea splits."""
    if not solid:
        return True
    xs = [x for x, _y in solid]
    ys = [y for _x, y in solid]
    x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
    box = {
        (x, y)
        for x in range(x0, x1 + 1)
        for y in range(y0, y1 + 1)
        if (x, y) in passable and (x, y) not in solid
    }
    ring = {(x + dx, y + dy) for x, y in solid for dx, dy in NEIGHBOURS} & box
    if not ring:
        return True
    start = next(iter(ring))
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx, dy in NEIGHBOURS:
            t = (x + dx, y + dy)
            if t in box and t not in seen:
                seen.add(t)
                stack.append(t)
    return ring <= seen


def place_sea_overlays(
    lv: SeaLevel,
    pool: Sequence[Identity],
    rng: random.Random,
    existing: Sequence[PlacedObject] = (),
) -> list[PlacedObject]:
    """Place non-blocking sea overlays (`favorableWinds`) on open navigable sea patches."""
    if not lv.water or not pool:
        return []
    expected = len(lv.water) / SEA_OVERLAY_TILES
    target = min(
        MAX_SEA_OVERLAYS, max(1 if len(lv.water) >= 200 else 0, stoch_round(rng, expected))
    )
    if target <= 0:
        return []
    tiles = sorted(lv.water)
    taken = set(lv.taken)
    cover = CoverIndex(existing)
    out: list[PlacedObject] = []
    for _ in range(target * TRIES_PER_SEA_OVERLAY):
        if len(out) >= target:
            break
        ident = rng.choice(pool)
        x, y = rng.choice(tiles)
        cells = list(FP.anchored_cells(ident.footprint, x, y))
        if not cells:
            continue
        if any(is_blk or (cx, cy) not in lv.water or (cx, cy) in taken for cx, cy, is_blk in cells):
            continue
        obj = PlacedObject.at(ident, (x, y), level=lv.level, purpose=Purpose.TERRAIN_MODIFIER)
        if not cover.try_add(obj):
            continue
        out.append(obj)
        taken.update((cx, cy) for cx, cy, _b in cells)
    return out
