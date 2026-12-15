"""Safe one-way monolith pairs (`monolithOneWayEntrance` + `monolithOneWayExit`).

Every pair links two zones of one side, a player's land or neutral land, both verified on the
same connected land component so stepping through a one-way entrance can never soft-lock a hero
(Invariant I5)."""

from __future__ import annotations

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import combinations

from vcmi_mapgen.core.catalog import Catalog, Crossing, PlacementContext
from vcmi_mapgen.core.grid.reach import STEPS8, reach
from vcmi_mapgen.core.model import CoverIndex, Identity, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.cells import CellRules, legal_cells
from vcmi_mapgen.core.placement.ground import stands
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.steps.portal import rescue as RS
from vcmi_mapgen.core.steps.portal.crossing import side_of
from vcmi_mapgen.core.steps.terrain_gen.result import TerritoryPlan

ONE_WAY_SALT = 0x10AE
MAX_PAIR_TRIES = 12
MIN_PAIR_DISTANCE_SQ = 12 * 12
MAX_ONE_WAY_PAIRS = 1


@dataclass(frozen=True, slots=True)
class _SiteCtx:
    catalog: Catalog
    grid: Sequence[Sequence[int]]
    cover: CoverIndex
    main_comp: frozenset[Tile]
    rules: CellRules
    rng: random.Random


def one_way_pairs(catalog: Catalog, terrain: str) -> list[tuple[Identity, Identity]]:
    """Matched `(entrance, exit)` one-way monolith identities of equal channel on ``terrain``,
    preferring compact footprints with no extra blocking tiles."""
    ins: dict[int, Identity] = {}
    outs: dict[int, Identity] = {}
    for ident in catalog.by_context(PlacementContext.ONE_WAY_PORTAL, terrain):
        if any(role.blocks and not role.interactive for _dx, _dy, role in ident.footprint.cells):
            continue
        crossing = catalog.crossing(ident.kind)
        if crossing is None:
            continue
        kind, channel = crossing
        if kind is Crossing.ONE_WAY_IN:
            _ = ins.setdefault(channel, ident)
        elif kind is Crossing.ONE_WAY_OUT:
            _ = outs.setdefault(channel, ident)
    return [(ins[ch], outs[ch]) for ch in sorted(ins.keys() & outs.keys())]


def _main_walkable(
    size: int, grid: Sequence[Sequence[int]], objs: Sequence[PlacedObject]
) -> set[Tile]:
    land = {(x, y) for y in range(size) for x in range(size) if grid[y][x] < 8}
    walk, hard = RS.walk_and_hard_cells(objs)
    return land - walk - hard


def _site_in_zone(ctx: _SiteCtx, ident: Identity, zr: ZoneRecord) -> Tile | None:
    candidates = sorted((zr.reach & ctx.main_comp) - ctx.cover.claims)
    if not candidates:
        return None
    ctx.rng.shuffle(candidates)
    for t in candidates[:40]:
        if legal_cells(ident, t, zr.reach, ctx.cover.claims, ctx.rules) is None:
            continue
        if not stands(ctx.catalog, ident, t, ctx.grid):
            continue
        probe = PlacedObject.at(ident, t, level=0, purpose=Purpose.TRANSPORT)
        if ctx.cover.accepts(probe):
            return t
    return None


def _has_return_path(
    walkable: set[Tile],
    root: Tile,
    ta: Tile,
    tb: Tile,
    targets: Sequence[Tile],
) -> bool:
    remaining = walkable - {ta, tb}
    if root not in remaining:
        return False
    comp = reach(remaining, [root], STEPS8)
    adj_a = any((ta[0] + dx, ta[1] + dy) in comp for dx, dy in STEPS8)
    adj_b = any((tb[0] + dx, tb[1] + dy) in comp for dx, dy in STEPS8)
    return adj_a and adj_b and all(t in comp for t in targets)


def _try_pair(
    ctx: _SiteCtx,
    pair: tuple[Identity, Identity],
    zones: tuple[ZoneRecord, ZoneRecord],
    walkable: set[Tile],
    targets: Sequence[Tile],
) -> tuple[PlacedObject, PlacedObject] | None:
    ent_ident, ext_ident = pair
    za, zb = zones
    ta = _site_in_zone(ctx, ent_ident, za)
    tb = _site_in_zone(ctx, ext_ident, zb)
    if ta is None or tb is None:
        return None
    if (ta[0] - tb[0]) ** 2 + (ta[1] - tb[1]) ** 2 < MIN_PAIR_DISTANCE_SQ:
        return None
    if not _has_return_path(walkable, targets[0], ta, tb, targets):
        return None
    obj_in = PlacedObject.at(ent_ident, ta, level=0, purpose=Purpose.TRANSPORT)
    obj_out = PlacedObject.at(ext_ident, tb, level=0, purpose=Purpose.TRANSPORT)
    mark = ctx.cover.mark()
    cells_in = [(cx, cy) for cx, cy, _b in FP.anchored_cells(ent_ident.footprint, *ta)]
    cells_out = [(cx, cy) for cx, cy, _b in FP.anchored_cells(ext_ident.footprint, *tb)]
    if not (ctx.cover.try_claim(obj_in, cells_in) and ctx.cover.try_claim(obj_out, cells_out)):
        ctx.cover.rollback(mark)
        return None
    return obj_in, obj_out


def same_side_pairs(
    zones: Sequence[ZoneRecord], plan: TerritoryPlan
) -> list[tuple[ZoneRecord, ZoneRecord]]:
    """The pairs of ``zones`` a free jump may join: both in one player's land or both in land no
    player owns, so no seat lands behind the doors of another."""
    owner = {zr.zid: side_of(plan, zr.zid).owner for zr in zones}
    return [(a, b) for a, b in combinations(zones, 2) if owner[a.zid] == owner[b.zid]]


def place_safe_one_way(
    catalog: Catalog,
    world: RS.PortalWorld,
    home_zids: Collection[tuple[int, int]],
    seed: int,
) -> int:
    """Place up to `MAX_ONE_WAY_PAIRS` matched one-way monolith pairs on the ``same_side_pairs``
    of the surface zones, the homes aside, within the same connected land component. Returns the
    number of pairs placed."""
    if 0 not in world.grids or 0 not in world.zone_records_by_level:
        return 0
    grid = world.grids[0]
    objs = world.objs_by_level[0]
    cover = world.covers[0]
    homes0 = {zid for lv, zid in home_zids if lv == 0}
    plan = world.territories.get(0, TerritoryPlan())
    neutrals = [
        zr for zr in world.zone_records_by_level[0] if not zr.loot_zone and zr.zid not in homes0
    ]
    walkable = _main_walkable(world.size, grid, objs)
    targets = [t for t in world.targets_by_level.get(0, ()) if t in walkable]
    if len(neutrals) < 2 or not targets:
        return 0
    main_comp = frozenset(reach(walkable, [targets[0]], STEPS8))
    main_targets = [t for t in targets if t in main_comp]
    eligible = [zr for zr in neutrals if (zr.reach & main_comp) - cover.claims]
    if len(eligible) < 2:
        return 0
    pairs = one_way_pairs(catalog, eligible[0].terrain)
    if not pairs:
        return 0
    rng = random.Random(seed ^ ONE_WAY_SALT)
    rng.shuffle(eligible)
    ctx = _SiteCtx(catalog, grid, cover, main_comp, CellRules(bounds=(world.size, world.size)), rng)
    placed = 0
    used_zids: set[int] = set()
    for idents in pairs[:MAX_ONE_WAY_PAIRS]:
        avail = [zr for zr in eligible if zr.zid not in used_zids]
        tried = same_side_pairs(avail, plan)[:MAX_PAIR_TRIES]
        found = ((z, _try_pair(ctx, idents, z, walkable, main_targets)) for z in tried)
        for zones, result in found:
            if result is None:
                continue
            objs.extend(result)
            walkable -= {(o.x, o.y) for o in result}
            used_zids.update(zr.zid for zr in zones)
            placed += 1
            break
    return placed
