"""Open multi-tile pickups (`corpse`, `wagon`, `leanTo`) and optional off-route wild guards
(`randomMonster`) placed during `ScatterStep` outside every guard ZOC and critical route."""

from __future__ import annotations

import random
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.grid.reach import HERO_STEPS, reach
from vcmi_mapgen.core.model import CoverIndex, Guard, Identity, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.ground import stands
from vcmi_mapgen.core.placement.guards import guard_spaced, guard_zoc
from vcmi_mapgen.core.placement.intensity import stoch_round
from vcmi_mapgen.core.steps.scatter.piles import PileLevel

OPEN_PICKUP_SALT = 0x5C47
WILD_GUARD_SALT = 0xB11D
OPEN_PICKUP_RATE = 0.0014
WILD_GUARD_RATE = 0.0005
MAX_WILD_PER_LEVEL = 2
HOME_SAFE_RADIUS = 6
TRIES_PER_ITEM = 30


@dataclass(slots=True)
class _ScatterWork:
    level: int
    cover: CoverIndex
    zoc: set[Tile]
    guards: list[Tile]
    ground: Sequence[Sequence[Terrain]]
    forbid: AbstractSet[Tile]


@dataclass(slots=True)
class _ZoneRoom:
    passable: set[Tile]
    prot: AbstractSet[Tile]


def _home_safe(map_state: MapState, level: int) -> frozenset[Tile]:
    out: set[Tile] = set()
    for town in map_state.player_towns:
        if town.level != level:
            continue
        for dx in range(-HOME_SAFE_RADIUS, HOME_SAFE_RADIUS + 1):
            for dy in range(-HOME_SAFE_RADIUS, HOME_SAFE_RADIUS + 1):
                out.add((town.x + dx, town.y + dy))
    return frozenset(out)


def _blocking_open_pickups(catalog: Catalog, terrain: str) -> list[Identity]:
    return [
        i
        for i in catalog.by_context(PlacementContext.OPEN_PICKUP, terrain)
        if any(role.blocks for _dx, _dy, role in i.footprint.cells)
    ]


def _try_open_pickup(
    catalog: Catalog,
    ident: Identity,
    anchor: Tile,
    room: _ZoneRoom,
    work: _ScatterWork,
) -> tuple[PlacedObject, frozenset[Tile]] | None:
    cells = list(FP.anchored_cells(ident.footprint, anchor[0], anchor[1]))
    all_tiles = {(cx, cy) for cx, cy, _b in cells}
    blk = frozenset((cx, cy) for cx, cy, is_blk in cells if is_blk)
    if all_tiles & work.zoc or all_tiles & work.forbid:
        return None
    if not all_tiles.issubset(room.passable):
        return None
    if work.ground and not stands(catalog, ident, anchor, work.ground):
        return None
    obj = PlacedObject.at(ident, anchor, level=work.level, purpose=Purpose.REWARD_PICKUP)
    if not work.cover.accepts(obj):
        return None
    remaining = room.passable - blk
    seeds = room.prot & remaining
    if seeds and len(reach(remaining, seeds, HERO_STEPS)) < len(remaining):
        return None
    if not work.cover.try_add(obj):
        return None
    return obj, blk


def _place_open_pickups(
    catalog: Catalog,
    lv: PileLevel,
    work: _ScatterWork,
    seed: int,
) -> list[PlacedObject]:
    rng = random.Random(seed ^ OPEN_PICKUP_SALT ^ (lv.level * 0x9E37))
    out: list[PlacedObject] = []
    for zr in lv.records:
        if zr.loot_zone:
            continue
        zone = lv.plan.zones[zr.zid]
        pz = lv.placed[zr.zid]
        pool = _blocking_open_pickups(catalog, zone.terrain)
        if not pool:
            continue
        room = _ZoneRoom(set(pz.passable), pz.prot)
        candidates = sorted(
            (pz.open_set - zone.ent_bands - zone.prot - zone.town.clear - work.zoc - work.forbid)
            & room.passable
        )
        target = stoch_round(rng, len(candidates) * OPEN_PICKUP_RATE)
        if target <= 0 or not candidates:
            continue
        placed = 0
        for _ in range(target * TRIES_PER_ITEM):
            if placed >= target:
                break
            hit = _try_open_pickup(catalog, rng.choice(pool), rng.choice(candidates), room, work)
            if hit is None:
                continue
            obj, blk = hit
            out.append(obj)
            room.passable -= blk
            placed += 1
    return out


def _wild_candidates(lv: PileLevel, work: _ScatterWork) -> list[tuple[Tile, str]]:
    out: list[tuple[Tile, str]] = []
    for zr in lv.records:
        if zr.loot_zone:
            continue
        zone = lv.plan.zones[zr.zid]
        pz = lv.placed[zr.zid]
        open_tiles = (
            pz.open_set - zone.ent_bands - zone.prot - zone.town.clear - work.zoc - work.forbid
        )
        for t in sorted(open_tiles):
            out.append((t, zone.terrain))
    return out


def _place_wild_guards(
    catalog: Catalog,
    lv: PileLevel,
    work: _ScatterWork,
    seed: int,
) -> list[PlacedObject]:
    rng = random.Random(seed ^ WILD_GUARD_SALT ^ (lv.level * 0x517))
    candidates = _wild_candidates(lv, work)
    target = min(MAX_WILD_PER_LEVEL, stoch_round(rng, len(candidates) * WILD_GUARD_RATE))
    if target <= 0 or not candidates:
        return []
    out: list[PlacedObject] = []
    for _ in range(target * TRIES_PER_ITEM):
        if len(out) >= target:
            break
        tile, terrain = rng.choice(candidates)
        if tile in work.zoc or not guard_spaced(tile, work.guards):
            continue
        pool = catalog.by_context(PlacementContext.WILD_GUARD, terrain)
        if not pool:
            continue
        ident = rng.choice(pool)
        if work.ground and not stands(catalog, ident, tile, work.ground):
            continue
        obj = PlacedObject.at(ident, tile, level=lv.level, purpose=Purpose.GUARD, payload=Guard())
        if not work.cover.try_add(obj):
            continue
        out.append(obj)
        work.guards.append(tile)
        work.zoc.update(guard_zoc([obj]))
    return out


@dataclass(frozen=True, slots=True)
class WildContext:
    """Inputs for placing blocking open pickups and off-route wild guards on one level."""

    lv: PileLevel
    map_state: MapState
    existing: Sequence[PlacedObject]
    ways: AbstractSet[Tile]
    seed: int


def scatter_open_and_wild(catalog: Catalog, ctx: WildContext) -> list[PlacedObject]:
    """Place blocking open pickups (`corpse`, `wagon`, `leanTo`) and optional off-route
    `randomMonster` guards on ``ctx.lv.level``."""
    taken = {
        (cx, cy) for o in ctx.existing for cx, cy, _b in FP.anchored_cells(o.footprint, o.x, o.y)
    }
    cover = CoverIndex(ctx.existing, ctx.lv.claims | taken)
    zoc = set(guard_zoc(ctx.existing))
    guards = [(o.x, o.y) for o in ctx.existing if o.purpose == Purpose.GUARD]
    ground = ctx.map_state.terrain.get(ctx.lv.level, ())
    forbid = frozenset(ctx.ways) | _home_safe(ctx.map_state, ctx.lv.level)
    work = _ScatterWork(ctx.lv.level, cover, zoc, guards, ground, forbid)
    pickups = _place_open_pickups(catalog, ctx.lv, work, ctx.seed)
    wild = _place_wild_guards(catalog, ctx.lv, work, ctx.seed)
    return [*pickups, *wild]
