"""Visual ground dressing (`hole`): non-blocking land overlays with no gameplay.

Every placed hole has zero blocking cells and zero interactive cells, stays off player
starting aprons, roads, taken tiles and interactive visit tiles, and leaves walkability and
routes untouched. Battlefield terrain patches (`TERRAIN_MODIFIER`) are not placed on land:
the corpus lays them as thematic zones, and the generator has no zone theme."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model import CoverIndex, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.intensity import stoch_round

HOLE_SALT = 0x401E
HOME_APRON_RADIUS = 4
HOLE_RATE_FALLBACK = 0.0006
TRIES_PER_HOLE = 20


@dataclass(frozen=True, slots=True)
class _LevelView:
    level: int
    grid: Sequence[Sequence[Terrain]]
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


def place_ground_holes(catalog: Catalog, map_state: MapState, seed: int) -> list[PlacedObject]:
    """Place ground holes across every level of ``map_state``."""
    out: list[PlacedObject] = []
    for level, grid in sorted(map_state.terrain.items()):
        objs = [o for o in map_state.objs if o.level == level]
        forbid = (
            map_state.taken_tiles(level)
            | _home_aprons(map_state, level)
            | _interactive_tiles(objs)
            | frozenset(map_state.roads.get(level, ()))
        )
        rng = random.Random(seed ^ HOLE_SALT ^ (level * 0x733))
        lv = _LevelView(level, grid, _walkable_land(grid, objs), forbid, CoverIndex(objs))
        out.extend(_place_level_holes(catalog, lv, rng))
    return out
