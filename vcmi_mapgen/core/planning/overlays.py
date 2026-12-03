"""Non-blocking land overlays (`TERRAIN_MODIFIER`) and visual ground dressing (`hole`).

Every placed object has zero blocking cells and zero interactive cells, stays off player
starting aprons and existing interactive visit tiles, and leaves walkability and routes
untouched."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model import CoverIndex, Identity, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.context import context_anim_weights, context_count
from vcmi_mapgen.core.placement.intensity import stoch_round
from vcmi_mapgen.core.priors.gameplay import TerrainStats

OVERLAY_SALT = 0x5EED1
HOLE_SALT = 0x401E
HOME_APRON_RADIUS = 4
MIN_WALK_FRACTION = 0.5
HOLE_RATE_FALLBACK = 0.0006
TRIES_PER_OVERLAY = 40
TRIES_PER_HOLE = 20


@dataclass(frozen=True, slots=True)
class _LevelView:
    level: int
    grid: Sequence[Sequence[Terrain]]
    stats: Mapping[str, TerrainStats]
    walkable: frozenset[Tile]
    forbid: frozenset[Tile]
    cover: CoverIndex


def _home_aprons(map_state: MapState, level: int) -> frozenset[Tile]:
    out: set[Tile] = set()
    for town in map_state.player_towns:
        if town.level != level:
            continue
        for dx in range(-HOME_APRON_RADIUS, HOME_APRON_RADIUS + 1):
            for dy in range(-HOME_APRON_RADIUS, HOME_APRON_RADIUS + 1):
                out.add((town.x + dx, town.y + dy))
    return frozenset(out)


def _interactive_tiles(objs: Sequence[PlacedObject]) -> frozenset[Tile]:
    return frozenset(t for o in objs for t in FP.interactive_cells(o.footprint, o.x, o.y))


def _walkable_land(
    grid: Sequence[Sequence[Terrain]], objs: Sequence[PlacedObject]
) -> frozenset[Tile]:
    blocked = set(FP.blocking_cells(objs))
    return frozenset(
        (x, y)
        for y, row in enumerate(grid)
        for x, t in enumerate(row)
        if t.is_land and (x, y) not in blocked
    )


def _weighted_pick(
    pool: Sequence[Identity], weights: Mapping[str, int], rng: random.Random
) -> Identity:
    ws = [weights.get(i.kind.lower(), 0) + 0.3 for i in pool]
    return rng.choices(pool, weights=ws, k=1)[0]


def _overlay_fits(
    ident: Identity,
    anchor: Tile,
    lv: _LevelView,
    forbid: AbstractSet[Tile],
) -> frozenset[Tile] | None:
    h = len(lv.grid)
    w = len(lv.grid[0]) if h else 0
    cells = list(FP.anchored_cells(ident.footprint, anchor[0], anchor[1]))
    if not cells:
        return None
    tiles: set[Tile] = set()
    walk_hits = 0
    for cx, cy, is_blk in cells:
        if is_blk or not (0 <= cx < w and 0 <= cy < h):
            return None
        if not lv.grid[cy][cx].is_land or (cx, cy) in forbid:
            return None
        tiles.add((cx, cy))
        if (cx, cy) in lv.walkable:
            walk_hits += 1
    if walk_hits / len(tiles) < MIN_WALK_FRACTION:
        return None
    return frozenset(tiles)


def _expected_modifiers(catalog: Catalog, lv: _LevelView) -> float:
    counts_by_terrain: dict[str, int] = {}
    for x, y in lv.walkable:
        name = catalog.terrain_name(lv.grid[y][x])
        if name:
            counts_by_terrain[name] = counts_by_terrain.get(name, 0) + 1
    total = 0.0
    for name, area in counts_by_terrain.items():
        st = lv.stats.get(name)
        if st is not None and st.tiles > 0:
            rate = context_count(catalog, PlacementContext.LAND_OVERLAY, name, st) / st.tiles
            total += area * rate
    return total


def _place_level_modifiers(
    catalog: Catalog, lv: _LevelView, rng: random.Random
) -> list[PlacedObject]:
    cap = max(1, len(lv.walkable) // 350)
    target = min(cap, stoch_round(rng, _expected_modifiers(catalog, lv)))
    candidates = sorted(lv.walkable - lv.forbid)
    if target <= 0 or not candidates:
        return []
    forbid = set(lv.forbid)
    out: list[PlacedObject] = []
    for _ in range(target * TRIES_PER_OVERLAY):
        if len(out) >= target:
            break
        anchor = rng.choice(candidates)
        tname = catalog.terrain_name(lv.grid[anchor[1]][anchor[0]])
        pool = catalog.by_context(PlacementContext.LAND_OVERLAY, tname)
        if not pool:
            continue
        st = lv.stats.get(tname)
        weights = (
            context_anim_weights(catalog, PlacementContext.LAND_OVERLAY, tname, st)
            if st is not None
            else {}
        )
        ident = _weighted_pick(pool, weights, rng)
        used = _overlay_fits(ident, anchor, lv, forbid)
        if used is None:
            continue
        obj = PlacedObject.at(ident, anchor, level=lv.level, purpose=Purpose.TERRAIN_MODIFIER)
        if not lv.cover.try_add(obj):
            continue
        out.append(obj)
        forbid |= used
    return out


def _place_level_holes(catalog: Catalog, lv: _LevelView, rng: random.Random) -> list[PlacedObject]:
    target = stoch_round(rng, len(lv.walkable) * HOLE_RATE_FALLBACK)
    candidates = sorted(lv.walkable - lv.forbid)
    if target <= 0 or not candidates:
        return []
    taken = set(lv.forbid)
    out: list[PlacedObject] = []
    for _ in range(target * TRIES_PER_HOLE):
        if len(out) >= target:
            break
        anchor = rng.choice(candidates)
        if anchor in taken:
            continue
        tname = catalog.terrain_name(lv.grid[anchor[1]][anchor[0]])
        pool = catalog.by_context(PlacementContext.NON_BLOCKING_DRESSING, tname)
        if not pool:
            continue
        ident = rng.choice(pool)
        obj = PlacedObject.at(ident, anchor, level=lv.level, purpose=Purpose.DECORATION)
        if not lv.cover.try_add(obj):
            continue
        out.append(obj)
        taken.add(anchor)
    return out


def place_land_overlays(
    catalog: Catalog,
    map_state: MapState,
    gameplay: Mapping[int, Mapping[str, TerrainStats]],
    seed: int,
) -> list[PlacedObject]:
    """Place non-blocking terrain modifiers and ground holes across every level of
    ``map_state``."""
    out: list[PlacedObject] = []
    for level, grid in sorted(map_state.terrain.items()):
        objs = [o for o in map_state.objs if o.level == level]
        walkable = _walkable_land(grid, objs)
        aprons = _home_aprons(map_state, level)
        interactive = _interactive_tiles(objs)
        roads = frozenset(map_state.roads.get(level, ()))
        stats = gameplay.get(level, {})
        cover = CoverIndex(objs)
        mod_view = _LevelView(level, grid, stats, walkable, aprons | interactive, cover)
        rng_mod = random.Random(seed ^ OVERLAY_SALT ^ (level * 0x517))
        out.extend(_place_level_modifiers(catalog, mod_view, rng_mod))
        hole_forbid = map_state.taken_tiles(level) | aprons | interactive | roads
        hole_view = _LevelView(level, grid, stats, walkable, hole_forbid, cover)
        rng_hole = random.Random(seed ^ HOLE_SALT ^ (level * 0x733))
        out.extend(_place_level_holes(catalog, hole_view, rng_hole))
    return out
