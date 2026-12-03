"""Interior pond placement (`lake`, `lakeDUPLICATE`, `frozenLake`) inside zone interiors.

Ponds stay strictly inside a zone (all 8 neighbours belong to the zone), off border walls,
entrances, roads/webs and town clearances, and never split a zone's reachable area."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.grid.reach import HERO_STEPS, reach
from vcmi_mapgen.core.model import CoverIndex, Identity, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.ground import stands
from vcmi_mapgen.core.placement.intensity import stoch_round
from vcmi_mapgen.core.planning.zone_plan import PlanLevel, PlanZone
from vcmi_mapgen.core.steps.vegetation.result import VegetatedZone

POND_SALT = 0x90AD
POND_RATE = 0.0025
MAX_PONDS_PER_ZONE = 2
TRIES_PER_POND = 24
_RING8: tuple[tuple[int, int], ...] = (
    (-1, -1),
    (0, -1),
    (1, -1),
    (-1, 0),
    (1, 0),
    (-1, 1),
    (0, 1),
    (1, 1),
)


@dataclass(frozen=True, slots=True)
class PondLevel:
    """Inputs for interior pond placement on one map level."""

    level: int
    plan: PlanLevel
    veg: Mapping[int, VegetatedZone]
    existing: Sequence[PlacedObject]
    ground: Sequence[Sequence[Terrain]]
    avoid: AbstractSet[Tile]


@dataclass(slots=True)
class _ZoneWork:
    interior: set[Tile]
    passable: set[Tile]
    prot: AbstractSet[Tile]
    cover: CoverIndex


def _interior_tiles(zone: PlanZone, veg: VegetatedZone, avoid: AbstractSet[Tile]) -> set[Tile]:
    ts = zone.ts
    forbid = avoid | zone.ent_bands | zone.prot | zone.town.clear
    return {
        t
        for t in veg.open_set
        if t not in forbid and all((t[0] + dx, t[1] + dy) in ts for dx, dy in _RING8)
    }


def _try_pond(
    catalog: Catalog,
    ident: Identity,
    anchor: Tile,
    lv: PondLevel,
    work: _ZoneWork,
) -> tuple[PlacedObject, frozenset[Tile]] | None:
    cells = list(FP.anchored_cells(ident.footprint, anchor[0], anchor[1]))
    blk = frozenset((cx, cy) for cx, cy, is_blk in cells if is_blk)
    if not blk or not blk.issubset(work.interior):
        return None
    if lv.ground and not stands(catalog, ident, anchor, lv.ground):
        return None
    obj = PlacedObject.at(ident, anchor, level=lv.level, purpose=Purpose.DECORATION)
    if not work.cover.accepts(obj):
        return None
    remaining = work.passable - blk
    seeds = work.prot & remaining
    if seeds and len(reach(remaining, seeds, HERO_STEPS)) < len(remaining):
        return None
    if not work.cover.try_add(obj):
        return None
    return obj, blk


def place_interior_ponds(
    catalog: Catalog,
    lv: PondLevel,
    seed: int,
) -> tuple[list[PlacedObject], dict[int, VegetatedZone]]:
    """Place terrain-matched interior ponds strictly inside zone interiors on ``lv.level``."""
    rng = random.Random(seed ^ POND_SALT ^ (lv.level * 0x9E37))
    cover = CoverIndex(lv.existing)
    out: list[PlacedObject] = []
    updated = dict(lv.veg)
    for zid, zone in sorted(lv.plan.zones.items()):
        pool = catalog.by_context(PlacementContext.INTERIOR_POND, zone.terrain)
        vz = updated.get(zid)
        if not pool or vz is None:
            continue
        interior = _interior_tiles(zone, vz, lv.avoid)
        target = min(MAX_PONDS_PER_ZONE, stoch_round(rng, len(interior) * POND_RATE))
        if target <= 0 or len(interior) < 12:
            continue
        work = _ZoneWork(interior, set(vz.passable), zone.prot, cover)
        open_set = set(vz.open_set)
        placed = 0
        ordered = sorted(interior)
        for _ in range(target * TRIES_PER_POND):
            if placed >= target or not ordered:
                break
            hit = _try_pond(catalog, rng.choice(pool), rng.choice(ordered), lv, work)
            if hit is None:
                continue
            obj, blk = hit
            out.append(obj)
            work.passable -= blk
            open_set -= blk
            work.interior -= blk
            placed += 1
        if placed:
            updated[zid] = VegetatedZone(frozenset(open_set), frozenset(work.passable))
    return out, updated
