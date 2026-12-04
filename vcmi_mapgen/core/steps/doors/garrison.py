"""Directional chokepoint garrison placement (`garrisonHorizontal`, `garrisonVertical`).

Converts eligible inter-zone door guards into axis-matched neutral garrisons only when the
garrison's two flanking blocking cells seal the corridor with zero 8-connected local bypass
(Invariant I3). Border trees standing directly under the garrison's stone flanks are lifted
and any bare cells they leave behind are refilled with one-tile blocking decorations."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, replace

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.grid.reach import HERO_STEPS, reach
from vcmi_mapgen.core.model import (
    CoverIndex,
    Garrison,
    Identity,
    MapState,
    PlacedObject,
    QuestBarrier,
    Role,
    Tile,
)
from vcmi_mapgen.core.model.purpose import DECOR, Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.ground import stands
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.steps.doors.result import DoorGuard

GARRISON_SHARE = 0.65
MAX_GARRISONS_PER_LEVEL = 3
MIN_GARRISON_LEVEL = 2
MAX_GARRISON_LEVEL = 7
QUEST_GUARD_SHARE = 0.40
MAX_QUEST_GUARDS_PER_LEVEL = 1
MIN_QUEST_LEVEL = 3
CHOKEPOINT_RADIUS = 7
MIN_SIDE_TILES = 4


@dataclass(frozen=True, slots=True)
class GarrisonUpgrade:
    """Updated door guards together with any border decorations lifted or refilled to seat
    the garrisons and quest barriers."""

    doors: list[DoorGuard]
    lifted: list[PlacedObject]
    refilled: list[PlacedObject]


@dataclass(slots=True)
class _LevelState:
    level: int
    ground: Sequence[Sequence[Terrain]]
    walkable: set[Tile]
    cover: CoverIndex
    placed: int = 0
    quests_placed: int = 0


@dataclass(frozen=True, slots=True)
class _Attempt:
    ctx: PlacementContext
    ends: tuple[Tile, Tile]
    payload: Garrison


def _walkable_land(grid: Sequence[Sequence[Terrain]], objs: Sequence[PlacedObject]) -> set[Tile]:
    blocked = set(FP.blocking_cells(objs))
    return {
        (x, y)
        for y, row in enumerate(grid)
        for x, t in enumerate(row)
        if t.is_land and (x, y) not in blocked
    }


def _entrance_offset(ident: Identity) -> Tile | None:
    for dx, dy, role in ident.footprint.cells:
        if role is Role.ENTRANCE:
            return dx, dy
    return None


def is_sealed_chokepoint(
    walkable: set[Tile],
    door: Tile,
    flanks: frozenset[Tile],
    ends: tuple[Tile, Tile],
) -> bool:
    """True when placing ``flanks`` around ``door`` leaves both ``ends`` open on opposite
    sides, permits zero 8-connected local bypass around ``door`` + ``flanks``, and cuts off
    no neighbouring tiles."""
    p1, p2 = ends
    if p1 not in walkable or p2 not in walkable or p1 in flanks or p2 in flanks:
        return False
    tx, ty = door
    local = {
        t
        for t in walkable
        if abs(t[0] - tx) <= CHOKEPOINT_RADIUS and abs(t[1] - ty) <= CHOKEPOINT_RADIUS
    }
    before = reach(local, {p1, p2}, HERO_STEPS)
    after_flanks = local - flanks
    if not (before - flanks).issubset(reach(after_flanks, {p1, p2}, HERO_STEPS)):
        return False
    sealed = after_flanks - {door}
    side1 = reach(sealed, {p1}, HERO_STEPS)
    if p2 in side1 or len(side1) < MIN_SIDE_TILES:
        return False
    return len(reach(sealed, {p2}, HERO_STEPS)) >= MIN_SIDE_TILES


def _garrison_payload(catalog: Catalog, stacks: Stacks, level: int, tile: Tile) -> Garrison | None:
    stack = stacks.post(catalog, level, tile, allow_random=False)
    creature = stack.ident.subtype
    if not creature or stack.guard.count <= 0:
        return None
    return Garrison(((creature, stack.guard.count),), guard_level=level, removable=False)


def _carve_flanks(
    catalog: Catalog,
    obj: PlacedObject,
    flanks: frozenset[Tile],
    lv: _LevelState,
    rng: random.Random,
) -> tuple[list[PlacedObject], list[PlacedObject]] | None:
    """Lift blocking border decorations directly under ``flanks`` and refill any bare cells
    they leave outside ``flanks`` with one-tile blocking decorations."""
    trees = {id(c.obj): c.obj for t in flanks for c in lv.cover.covers_at(t)}
    if any(o.purpose not in DECOR for o in trees.values()):
        return None
    mark = lv.cover.mark()
    for tree in trees.values():
        lv.cover.lift(tree)
    bare = {
        t
        for tree in trees.values()
        for t, role in tree.footprint.at(tree.x, tree.y)
        if role.blocks and t not in flanks
    }
    refilled: list[PlacedObject] = []
    for t in sorted(bare):
        tname = catalog.terrain_name(lv.ground[t[1]][t[0]]) if lv.ground else ""
        pool = [
            i
            for i in catalog.decor(tname, blocking=True, max_cells=1)
            if not lv.ground or stands(catalog, i, t, lv.ground)
        ]
        if not pool:
            lv.cover.rollback(mark)
            return None
        plant = PlacedObject.at(rng.choice(pool), t, level=lv.level, purpose="")
        if not lv.cover.try_add(plant):
            lv.cover.rollback(mark)
            return None
        refilled.append(plant)
    if not lv.cover.try_add(obj):
        lv.cover.rollback(mark)
        return None
    return list(trees.values()), refilled


def _try_orientation(
    catalog: Catalog,
    attempt: _Attempt,
    guard: DoorGuard,
    lv: _LevelState,
    rng: random.Random,
) -> tuple[PlacedObject, frozenset[Tile], list[PlacedObject], list[PlacedObject]] | None:
    tx, ty = guard.tile
    terrain = catalog.terrain_name(lv.ground[ty][tx]) if lv.ground else ""
    pool = catalog.by_context(attempt.ctx, terrain)
    if not pool:
        return None
    ident = rng.choice(pool)
    offset = _entrance_offset(ident)
    if offset is None:
        return None
    anchor = (tx - offset[0], ty - offset[1])
    h = len(lv.ground)
    w = len(lv.ground[0]) if h else 0
    if lv.ground and not (0 <= anchor[0] < w and 0 <= anchor[1] < h):
        return None
    if lv.ground and any(
        role.blocks and not (0 <= cx < w and 0 <= cy < h)
        for (cx, cy), role in ident.footprint.at(*anchor)
    ):
        return None
    if lv.ground and not stands(catalog, ident, anchor, lv.ground):
        return None
    flanks = frozenset(t for t, role in ident.footprint.at(*anchor) if role is Role.BLOCKING)
    if not is_sealed_chokepoint(lv.walkable, guard.tile, flanks, attempt.ends):
        return None
    obj = PlacedObject.at(
        ident, anchor, level=guard.level, purpose=Purpose.SPECIAL, payload=attempt.payload
    )
    carved = _carve_flanks(catalog, obj, flanks, lv, rng)
    if carved is None:
        return None
    return obj, flanks, carved[0], carved[1]


def _try_door(
    catalog: Catalog,
    guard: DoorGuard,
    lv: _LevelState,
    stacks: Stacks,
    rng: random.Random,
) -> tuple[DoorGuard, list[PlacedObject], list[PlacedObject]] | None:
    tx, ty = guard.tile
    payload = _garrison_payload(catalog, stacks, guard.guard_level, guard.tile)
    if payload is None:
        return None
    orientations: list[tuple[PlacementContext, tuple[Tile, Tile]]] = [
        (PlacementContext.CHOKEPOINT_HORIZONTAL, ((tx, ty - 1), (tx, ty + 1))),
        (PlacementContext.CHOKEPOINT_VERTICAL, ((tx - 1, ty), (tx + 1, ty))),
    ]
    rng.shuffle(orientations)
    lv.cover.lift(guard.obj)
    for ctx, ends in orientations:
        hit = _try_orientation(catalog, _Attempt(ctx, ends, payload), guard, lv, rng)
        if hit is not None:
            obj, flanks, lifted, refilled = hit
            lv.walkable -= flanks
            lv.placed += 1
            return replace(guard, obj=obj), lifted, refilled
    _ = lv.cover.try_add(guard.obj)
    return None


def _seal_open_flanks(
    catalog: Catalog,
    flanks: frozenset[Tile],
    lv: _LevelState,
    rng: random.Random,
) -> list[PlacedObject] | None:
    sealed: list[PlacedObject] = []
    for t in sorted(flanks & lv.walkable):
        tname = catalog.terrain_name(lv.ground[t[1]][t[0]]) if lv.ground else ""
        pool = [
            i
            for i in catalog.decor(tname, blocking=True, max_cells=1)
            if not lv.ground or stands(catalog, i, t, lv.ground)
        ]
        if not pool:
            return None
        plant = PlacedObject.at(rng.choice(pool), t, level=lv.level, purpose="")
        if not lv.cover.try_add(plant):
            return None
        sealed.append(plant)
    return sealed


def _try_quest_door(
    catalog: Catalog,
    guard: DoorGuard,
    lv: _LevelState,
    rng: random.Random,
) -> tuple[DoorGuard, list[PlacedObject], list[PlacedObject]] | None:
    tx, ty = guard.tile
    terrain = catalog.terrain_name(lv.ground[ty][tx]) if lv.ground else ""
    pool = catalog.by_context(PlacementContext.QUEST_BARRIER, terrain)
    if not pool:
        return None
    ident = rng.choice(pool)
    if lv.ground and not stands(catalog, ident, guard.tile, lv.ground):
        return None
    orientations: list[tuple[frozenset[Tile], tuple[Tile, Tile]]] = [
        (frozenset({(tx - 1, ty), (tx + 1, ty)}), ((tx, ty - 1), (tx, ty + 1))),
        (frozenset({(tx, ty - 1), (tx, ty + 1)}), ((tx - 1, ty), (tx + 1, ty))),
    ]
    rng.shuffle(orientations)
    hero_level = max(4, min(14, guard.guard_level * 2))
    payload = QuestBarrier(hero_level=hero_level, guard_level=guard.guard_level)
    lv.cover.lift(guard.obj)
    for flanks, ends in orientations:
        if not is_sealed_chokepoint(lv.walkable, guard.tile, flanks, ends):
            continue
        mark = lv.cover.mark()
        obj = PlacedObject.at(
            ident, guard.tile, level=guard.level, purpose=Purpose.QUEST_GATE, payload=payload
        )
        if not lv.cover.try_add(obj):
            lv.cover.rollback(mark)
            continue
        sealed = _seal_open_flanks(catalog, flanks, lv, rng)
        if sealed is None:
            lv.cover.rollback(mark)
            continue
        lv.walkable -= flanks
        lv.quests_placed += 1
        return replace(guard, obj=obj), [], sealed
    _ = lv.cover.try_add(guard.obj)
    return None


def upgrade_to_garrisons(
    catalog: Catalog,
    map_state: MapState,
    posted: Sequence[DoorGuard],
    stacks: Stacks,
    rng: random.Random,
) -> GarrisonUpgrade:
    """Upgrade a random subset of eligible inter-zone door guards into axis-aligned neutral
    garrisons or level-gated quest guards whenever the local corridor seals cleanly with zero
    bypass."""
    by_level: dict[int, _LevelState] = {}
    for g in posted:
        if g.level not in by_level:
            grid = map_state.terrain.get(g.level, ())
            existing = [o for o in map_state.objs if o.level == g.level]
            doors_here = [d.obj for d in posted if d.level == g.level]
            by_level[g.level] = _LevelState(
                g.level,
                grid,
                _walkable_land(grid, existing),
                CoverIndex([*existing, *doors_here]),
            )
    out: list[DoorGuard] = []
    lifted: list[PlacedObject] = []
    refilled: list[PlacedObject] = []
    for g in posted:
        lv = by_level[g.level]
        upgraded = _upgrade_one(catalog, g, lv, stacks, rng)
        if upgraded is not None:
            out.append(upgraded[0])
            lifted.extend(upgraded[1])
            refilled.extend(upgraded[2])
        else:
            out.append(g)
    return GarrisonUpgrade(out, lifted, refilled)


def _upgrade_one(
    catalog: Catalog,
    guard: DoorGuard,
    lv: _LevelState,
    stacks: Stacks,
    rng: random.Random,
) -> tuple[DoorGuard, list[PlacedObject], list[PlacedObject]] | None:
    if (
        MIN_QUEST_LEVEL <= guard.guard_level <= MAX_GARRISON_LEVEL
        and lv.quests_placed < MAX_QUEST_GUARDS_PER_LEVEL
        and rng.random() < QUEST_GUARD_SHARE
    ):
        hit = _try_quest_door(catalog, guard, lv, rng)
        if hit is not None:
            return hit
    if (
        MIN_GARRISON_LEVEL <= guard.guard_level <= MAX_GARRISON_LEVEL
        and lv.placed < MAX_GARRISONS_PER_LEVEL
        and rng.random() < GARRISON_SHARE
    ):
        return _try_door(catalog, guard, lv, stacks, rng)
    return None
