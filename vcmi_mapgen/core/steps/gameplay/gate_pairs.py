"""Subterranean Gate pairs placed against the vegetated field. A pair is one `avtcave` at the
same (x, y) on both levels, inside one zone per level, with its entrance reachable from both
zones' webs. Among the anchors near a spread-admitted tile the one whose sprite tops rest
most against unwalkable tiles, summed over both levels, wins. The gates the terrain model
planned go first, each kept in its planned zone on both levels."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import final

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.guards import NO_TILES, Fit
from vcmi_mapgen.core.placement.site import NEIGHBOURHOOD, SiteIndex, ZoneSite, cheb
from vcmi_mapgen.core.priors.gates import GateStats
from vcmi_mapgen.core.steps.gameplay.result import GateResult
from vcmi_mapgen.core.steps.terrain_gen.result import PlannedDoor

GUARD_P = 0.65
PIN_RINGS = 4
GUARD_SALT = 0x6A7F

type Side = tuple[ZoneSite, Fit]
type Pin = tuple[Tile, tuple[int, int] | None]


def _side(idx: SiteIndex) -> GateSide:
    return GateSide(frozenset(idx.zone_of), NO_TILES, zone_of=idx.zone_of)


@final
class _GatePlacer:
    def __init__(
        self, catalog: Catalog, idxs: tuple[SiteIndex, SiteIndex], seed: int, guarded: bool = False
    ) -> None:
        self.guarded = guarded
        self.catalog = catalog
        self.idx = idxs
        self.ident = catalog.subterranean_gate()
        self.rng = random.Random(seed ^ GUARD_SALT)
        self.cache: dict[tuple[int, Tile], Side | None] = {}
        self.objs: list[PlacedObject] = []
        self.blk: dict[int, set[Tile]] = {0: set(), 1: set()}

    def _fit(self, level: int, t: Tile) -> Side | None:
        key = (level, t)
        if key not in self.cache:
            site = self.idx[level].site_at(t)
            fit = None if site is None else site.fit(self.ident, t)
            self.cache[key] = None if site is None or fit is None else (site, fit)
        return self.cache[key]

    def _cover(self, t: Tile, a: Side, b: Side) -> int:
        return a[0].cover(self.ident, t) + b[0].cover(self.ident, t)

    def zones_at(self, t: Tile) -> tuple[int, int] | None:
        z0, z1 = self.idx[0].zone_of.get(t), self.idx[1].zone_of.get(t)
        return None if z0 is None or z1 is None else (z0, z1)

    def place(self, pin: Pin, spread: Spread) -> Tile | None:
        """The anchor of a gate pair committed near the pin's tile, None when none fits.
        A free pin looks ``NEIGHBOURHOOD`` tiles around it. A planned pin keeps to its zones
        and widens its search ring by ring up to ``PIN_RINGS`` times as far."""
        c, zones = pin
        rings = 1 if zones is None else PIN_RINGS
        for ring in range(rings):
            lo, hi = ring * NEIGHBOURHOOD, (ring + 1) * NEIGHBOURHOOD
            cands: list[tuple[int, int, Tile, Side, Side]] = []
            for dx in range(-hi, hi + 1):
                for dy in range(-hi, hi + 1):
                    t = (c[0] + dx, c[1] + dy)
                    if ring and max(abs(dx), abs(dy)) <= lo:
                        continue
                    if not spread.admits(t) or (zones is not None and self.zones_at(t) != zones):
                        continue
                    a, b = self._fit(0, t), self._fit(1, t)
                    if a is not None and b is not None:
                        cands.append((-self._cover(t, a, b), cheb(t, c), t, a, b))
            cands.sort(key=lambda k: (k[0], k[1], k[2]))
            if self.guarded:
                cands.sort(key=lambda k: not self._takes_guard(k[4]))
            for _cover, _d, t, a, b in cands:
                if self._commit(t, a, b):
                    return t
        return None

    @staticmethod
    def _takes_guard(side: Side) -> bool:
        site, fit = side
        return site.guard_ok(fit[2]) and not site.lf.parts(fit[2], fit[1])

    def _commit(self, t: Tile, a: Side, b: Side) -> bool:
        staged: list[tuple[ZoneSite, Fit, PlacedObject, set[Tile]]] = []
        for level, (site, fit) in enumerate((a, b)):
            obj = PlacedObject.at(self.ident, t, level=level, purpose=Purpose.TRANSPORT)
            if not site.lf.accepts(obj):
                return False
            reach = site.reach_without(fit[1])
            if reach is None:
                return False
            staged.append((site, fit, obj, reach))
        for site, fit, obj, reach in staged:
            site.commit(obj, fit, reach)
            site.gates += 1
            self.blk[site.lf.level].update(fit[1])
            self.objs.append(obj)
        self.cache.clear()
        drawn = self.rng.random() < GUARD_P
        if (self.guarded or drawn) and b[0].guard_ok(b[1][2]) and not b[0].lf.parts(b[1][2]):
            self.objs.append(b[0].add_guard(3, b[1][2]))
        return True


@dataclass(frozen=True, slots=True)
class GatePlan:
    """What the gates stand by: the corpus statistics, the gates the terrain planned, and
    whether a seat is at home underground, so every gate is guarded as its front door."""

    stats: GateStats
    planned: Sequence[PlannedDoor]
    seated: bool = False


def place_gate_pairs(
    catalog: Catalog,
    indexes: tuple[SiteIndex, SiteIndex],
    plan: GatePlan,
    size: int,
    seed: int,
) -> GateResult:
    """The gate pairs and the tiles they block, the planned gates of ``plan`` first."""
    idx0, idx1 = indexes
    placer = _GatePlacer(catalog, indexes, seed, plan.seated)
    pins = [(g.tiles[0], g.zones) for g in plan.planned]
    anchors = gate_anchors((_side(idx0), _side(idx1)), (plan.stats, pins), size, seed, placer.place)
    kept = sum(placer.zones_at(a) in {z for _, z in pins} for a in anchors)
    print(
        f"  gates: {len(anchors)} Subterranean Gate pair(s) placed"
        + (f", {kept} of {len(pins)} planned" if pins else "")
    )
    return GateResult(
        gate_objs=placer.objs,
        gate_blk={lvl: frozenset(blk) for lvl, blk in placer.blk.items()},
    )


@dataclass(frozen=True, slots=True)
class GateSide:
    ts: AbstractSet[Tile]
    occ: Iterable[Tile]
    appr: Iterable[Tile] = NO_TILES
    zone_of: Mapping[Tile, int] = field(default_factory=dict[Tile, int])


@dataclass
class Spread:
    side0: GateSide
    side1: GateSide
    min_gap: float
    used0: set[int] = field(default_factory=set)
    used1: set[int] = field(default_factory=set)
    anchors: list[Tile] = field(default_factory=list)

    def admits(self, c: Tile) -> bool:
        if self.side0.zone_of.get(c, -1) in self.used0:
            return False
        if self.side1.zone_of.get(c, -1) in self.used1:
            return False
        return all(math.dist(c, a) >= self.min_gap for a in self.anchors)

    def take(self, c: Tile) -> None:
        self.anchors.append(c)
        for zone_of, used in ((self.side0.zone_of, self.used0), (self.side1.zone_of, self.used1)):
            if c in zone_of:
                used.add(zone_of[c])


def gate_anchors(
    sides: tuple[GateSide, GateSide],
    plan: tuple[GateStats, Sequence[Pin]],
    size: int,
    seed: int,
    place: Callable[[Pin, Spread], Tile | None],
) -> list[Tile]:
    """Walk the planned pins of ``plan``, then the tiles land on both levels in a seeded
    order, and let ``place`` put a gate pair near each one the spread admits. A pin holds
    its tile and the zones the gate keeps to on both levels, None for any. ``place``
    returns the anchor it used, or None. The count is one per planned pin, or drawn from
    the stats at the map width without a plan, and is an upper bound. Each zone on either
    level hosts at most one gate, and no two gates sit closer than the corpus spacing
    floor."""
    side0, side1 = sides
    stats, planned = plan
    rng = random.Random(seed ^ 0x6A7E)
    ts_both = side0.ts & side1.ts
    if not ts_both:
        return []
    target = stats.draw_count(size, rng)
    target = len(planned) or target
    spread = Spread(side0, side1, stats.min_gap(size))
    cands = sorted(ts_both)
    rng.shuffle(cands)
    pins: list[Pin] = [*planned, *((c, None) for c in cands)]
    out: list[Tile] = []
    for pin in pins:
        if len(out) >= target:
            break
        if not spread.admits(pin[0]):
            continue
        anchor = place(pin, spread)
        if anchor is None:
            continue
        spread.take(anchor)
        out.append(anchor)
    return out
