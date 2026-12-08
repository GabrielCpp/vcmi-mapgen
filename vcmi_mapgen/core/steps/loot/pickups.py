"""Guarded pocket caches: a guard at each pocket mouth, an artifact at the deepest tile
and pickups in between, placed once per level over the finished walkable field. The
guard's level comes from the corpus spread at the place's hop, and the artifact's tier
follows that level through `ART_TIER_BY_GUARD_LEVEL`, so the prize matches the guard in
front of it."""

import random
from collections.abc import Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import final

from vcmi_mapgen.core.catalog import Catalog, PlacementContext, Trait
from vcmi_mapgen.core.grid.pockets import dedupe_pockets, pocket_depths, sealed_by
from vcmi_mapgen.core.model import CoverIndex, Identity, PlacedObject, Tile
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.ground import Ground
from vcmi_mapgen.core.placement.guards import guard_spaced
from vcmi_mapgen.core.placement.identity import solo_visit_pool
from vcmi_mapgen.core.placement.keeper import Keepers
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.power import ARTIFACT_POWER, front_floor
from vcmi_mapgen.core.placement.prizes import UNTIERED_RELIC_SHARE, HeldPrize, hold_prize
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.planning.guarding import ART_TIER_BY_GUARD_LEVEL, PrizeGuard, ward_tier
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.priors.gameplay import GameplayStats, TerrainStats
from vcmi_mapgen.core.steps.loot import pocket_plan as PP
from vcmi_mapgen.core.steps.loot.pocket_plan import PocketPlan
from vcmi_mapgen.core.steps.loot.pockets import (
    guard_stand,
    home_mine_protect_pairs,
    reach8,
    reachable,
)
from vcmi_mapgen.core.steps.loot.result import PocketDecision, PocketOutcome, QuestDecision


@dataclass(frozen=True, slots=True)
class PocketContext:
    gameplay: GameplayStats
    pockets: Mapping[Tile, tuple[frozenset[Tile], frozenset[Tile]]]
    existing_objs: Sequence[PlacedObject] = ()
    home_zids: Collection[int] = ()
    cover: CoverIndex | None = None
    plan: PocketPlan | None = None
    guard: PrizeGuard = field(default_factory=PrizeGuard)
    level: int = 0
    approach: frozenset[Tile] = frozenset()
    stacks: Stacks | None = None
    sea: frozenset[Tile] = frozenset()
    ground: Ground = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class PocketFill:
    """What the pocket pass left: the new objects, the pockets found, each accepted pocket
    tile's normalized depth, and the artifact slots the guarded pockets held back."""

    objs: list[PlacedObject]
    n_pockets: int
    depth: dict[Tile, float]
    held: list[HeldPrize]
    decisions: list[PocketDecision] = field(default_factory=list[PocketDecision])
    quests: list[QuestDecision] = field(default_factory=list[QuestDecision])


def place_pocket_caches(
    catalog: Catalog,
    zone_records: Sequence[ZoneRecord],
    context: PocketContext,
    seed: int = 1,
    bounds: tuple[int, int] | None = None,
) -> PocketFill:
    """Guarded caches in genuine geometric pockets — found in ONE global, zone-independent
    pass over the WHOLE map's TRUE physical passability, run once after every zone's
    terrain, vegetation and scatter is finalized. `zone_records` is a list of
    {"zid", "terrain", "ts", "open_set", "passable", "reach"}: `open_set` is that
    zone's PLACEMENT-ELIGIBLE tiles (terrain minus vegetation-blocked/gameplay-occupied/
    approach cells — nothing new may stack there); `passable` is that zone's TRUE physical
    passability (terrain minus only the tiles that are actually impassable — approach tiles
    and non-blocking occupied footprint cells stay in it, since a hero can walk over them
    even though nothing new can be placed there); `reach` as returned by
    `place_scatter` (a 4-connected BFS subset of `open_set` reachable from the zone's
    protected web).

    User-mandated fix (2026-07-04): pocket detection must not run per zone against that
    zone's own `reach` alone — a tile absent from one zone's reach is NOT necessarily
    blocking, it may just be a NEIGHBOURING zone's open ground, and zone borders are wide
    gate bands, not walls (see `core.planning.entrances.zone_gate_bands`). Fix #1: build one GLOBAL
    reachable set (union of every zone's remaining reach) instead of a per-zone one.

    Third fix, same day (user: "there is something wrong in the way you classify open tile,
    block tile and visitable tile... The region shown is clearly not a pocket" — rejecting
    the second fix below). The second fix fed `find_pockets` the union of every zone's
    `open_set` (`global_open`). That is WRONG for geometry: `open_set` is a
    placement-eligibility layer — it also excludes approach tiles and non-blocking occupied
    cells, which ARE physically walkable. Feeding it to `find_pockets` made every such
    reserved-but-walkable tile look like a wall, fabricating a "pocket" wherever one happened
    to sit near a corner. Confirmed empirically: of 338 raw candidates found via
    `global_open`, only 116 survive once true passability is used instead — 271 (~80%) were
    false positives, including the exact mouth (11,48) example proven and sent as "fixed" in
    the prior turn. Fix: geometry now runs on `global_true` (union of every zone's
    `passable`, the tiles still walkable after vegetation and gameplay), the ACTUAL
    per-tile open/blocked layer.
    `open_set`/`global_open` still exists and still matters — but only downstream, to gate
    where a NEW object may physically land (see `global_place` below).

    Second fix, same day, superseded above but kept for the diagonal-neck rationale ("add the
    open block tile layer" — `reach` alone is still the wrong universe for pocket GEOMETRY):
    `_web_dist` is a 4-connected BFS, but pocket detection probes neighbours with
    `NB8` (H3 heroes move diagonally). A pocket whose only neck is a diagonal squeeze — or
    whose interior simply isn't 4-connected back to the web — never enters `reach` at all, so
    `find_pockets` silently skips it, neither detecting it as a pocket nor as open ground,
    even though it's physically walkable and 8-connected-reachable in-game. This diagonal
    argument is still correct; only the layer it was applied to (`global_open` instead of
    `global_true`) was wrong.

    `global_reach` (4-connected) is too narrow to gate commitment: a genuine diagonal-neck
    mouth is, by construction, passable (in `global_true`) yet absent from any zone's
    4-connected `reach`. `global_reach8` closes this: an 8-connected BFS over `global_true`,
    seeded from `global_reach`, giving the tiles a hero can ACTUALLY stand on using real H3
    movement. But standing-on and building-on are different questions — a hero can stand on
    an approach tile, yet nothing new may be placed there (it's already claimed). So actual
    commitment (guard precheck, every cache tile) gates on `global_place = global_reach8 &
    global_open`: truly reachable AND placement-eligible.

    Returns a ``PocketFill``. Each guarded pocket holds its artifact slot back for the set
    dealer instead of placing it. Its ``depth`` maps every
    tile of every ACCEPTED pocket (one that passed the size/guardability gates below) to
    its normalized depth (0 = at the mouth, 1 = deepest tile) -- the one piece of pocket
    geometry a renderer needs, computed once here so nothing downstream (the debug
    overlay) has to re-derive pocket membership from placed guard objects to draw it."""
    return _PocketCachePass(catalog, zone_records, seed, bounds, context).run()


@dataclass(frozen=True, slots=True)
class _PocketPick:
    guard_tile: Tile | None
    pocket: frozenset[Tile]
    zid: int
    mouth: frozenset[Tile]
    ref_g: Tile  # ZoC-centre (reference for sorting / unguarded fallback)


@dataclass(frozen=True, slots=True)
class _PocketDraw:
    rng: random.Random
    st: TerrainStats
    pool_res: Sequence[Identity]
    pool_art: Sequence[Identity]
    pool_chest: Sequence[Identity]
    pool_vis: Sequence[Identity]
    pool_box: Sequence[Identity] = ()
    terrain: str = ""


def _cache_spec(
    purpose: str, pool: Sequence[Identity] | None, ident: Identity | None = None
) -> PlaceSpec:
    return PlaceSpec(purpose, pool, ident=ident, cache=True, interactive_only=True)


@final
class _PocketCachePass:
    def __init__(
        self,
        catalog: Catalog,
        zone_records: Sequence[ZoneRecord],
        seed: int,
        bounds: tuple[int, int] | None,
        context: PocketContext,
    ) -> None:
        self.catalog = catalog
        self.seed = seed
        self.stacks = Stacks.default(seed) if context.stacks is None else context.stacks
        self.bounds = bounds
        self.gameplay = context.gameplay
        self.zone_of: dict[Tile, int] = {}
        self.terrain_of: dict[int, str] = {}
        self.global_open: set[Tile] = set()
        self.global_true: set[Tile] = set()
        self.global_reach: set[Tile] = set()
        self.cover = (
            context.cover if context.cover is not None else CoverIndex(context.existing_objs)
        )
        self.pocket_depth_by_tile: dict[Tile, float] = {}
        self._sep_sq = (bounds[0] / 5.0) ** 2 if bounds else 0.0
        self._spaced: dict[
            str, list[Tile]
        ] = {}  # type -> [(x, y)] of placed instances of spaced types

        for zr in zone_records:
            self._absorb(zr)
        self.global_reach8 = reach8(self.global_true, self.global_reach)
        self.global_place = self.global_reach8 & self.global_open

        # A NEW pocket guard must never cut a player's town off from its own force_town
        # mines (s2-z1 diagnosis, 2026-09) -- see home_mine_protect_pairs. `protect_blocked`
        # starts at every EXISTING non-mine guard's standing tile and grows as this function accepts
        # its own new pocket guards, so two pocket guards can't jointly seal a corridor
        # either even if neither would alone.
        protect_pairs, self.protect_blocked = home_mine_protect_pairs(
            catalog, context.existing_objs, zone_records, context.home_zids, self.global_true
        )
        self.protect_pairs = [
            (src, dst)
            for src, dst in protect_pairs
            if reachable(self.global_true, self.protect_blocked, src, dst)
        ]

        self.decor_blk = FP.decor_blocking_cells(context.existing_objs)
        self.blobs = dedupe_pockets(context.pockets, self.global_true)
        self.guard_ident = catalog.guard(1)  # mask uniform across levels 1-7; used to pre-check fit
        self.guard_mask = self.guard_ident.footprint
        self.pickup_ident = catalog.random_artifact(ART_TIER_BY_GUARD_LEVEL[0])
        self.objs: list[PlacedObject] = []
        self.held: list[HeldPrize] = []
        self.level = context.level
        self.guards: list[Tile] = [
            (o.x, o.y) for o in context.existing_objs if o.purpose == Purpose.GUARD
        ]
        self.plan = context.plan
        self.prize_guard = context.guard
        self.approach = context.approach
        self.sea = context.sea
        self.ground = context.ground
        self.filled = 0
        self.decisions: list[PocketDecision] = []
        self._reset()

    def _reset(self) -> None:
        self._why: PocketOutcome | None = None
        self._zone: int | None = None
        self._planned = False
        self._used: PP.Candidate | None = None
        self._guard: tuple[Tile, int] | None = None
        self._ward: tuple[Tile, ArtifactTier] | None = None

    def _absorb(self, zr: ZoneRecord) -> None:
        zid = zr.zid
        for t in zr.ts:
            self.zone_of[t] = zid
        self.terrain_of[zid] = zr.terrain
        if zr.loot_zone:
            # Include in geometry (global_true) so external tiles adjacent to the loot
            # zone see passable neighbours and don't form false pockets against its wall.
            # Exclude from open/reach so no guard or cache can be placed inside.
            self.global_true |= zr.passable
            return
        self.global_open |= zr.open_set
        self.global_true |= zr.passable
        self.global_reach |= zr.reach - self.cover.claims

    def _spaced_ok(self, typ: str | None, tx: int, ty: int) -> bool:
        """True if (tx, ty) is far enough from all prior same-type instances."""
        return (
            not self._sep_sq
            or typ is None
            or typ not in self.catalog.types_with(Trait.SPACED)
            or not any(
                (tx - px) ** 2 + (ty - py) ** 2 < self._sep_sq
                for px, py in self._spaced.get(typ, ())
            )
        )

    def _register(self, ident: Identity | None, tx: int, ty: int) -> None:
        if ident and ident.type is not None and ident.type in self.catalog.types_with(Trait.SPACED):
            self._spaced.setdefault(ident.type, []).append((tx, ty))

    def _target(
        self, reach: AbstractSet[Tile], draw: _PocketDraw, front: float = 0.0
    ) -> PlaceTarget:
        return PlaceTarget(
            self.catalog,
            self.objs,
            self.cover,
            reach,
            draw.rng,
            draw.st,
            bounds=self.bounds,
            keepers=Keepers(self.stacks, front),
            ground=self.ground,
        )

    def _pick_spaced(
        self, pool: Sequence[Identity], t: Tile, rng: random.Random
    ) -> Identity | None:
        avail = [i for i in pool if self._spaced_ok(i.type, t[0], t[1])]
        return rng.choice(avail) if avail else (rng.choice(pool) if pool else None)

    def _fill_chest(self, target: PlaceTarget, draw: _PocketDraw, t: Tile) -> None:
        ci = self._pick_spaced(draw.pool_chest, t, draw.rng)
        if not (
            ci
            and place_one(target, _cache_spec(Purpose.REWARD_PICKUP, draw.pool_art, ci), t[0], t[1])
        ):
            _ = place_one(target, _cache_spec(Purpose.RESOURCE_PILE, draw.pool_res), t[0], t[1])
        else:
            self._register(ci, t[0], t[1])

    def _fill_visit(self, target: PlaceTarget, draw: _PocketDraw, t: Tile) -> None:
        vi = self._pick_spaced(draw.pool_vis, t, draw.rng)
        if not (vi and place_one(target, _cache_spec(Purpose.BONUS_TEMP, None, vi), t[0], t[1])):
            _ = place_one(target, _cache_spec(Purpose.RESOURCE_PILE, draw.pool_res), t[0], t[1])
        else:
            self._register(vi, t[0], t[1])

    def _pocket_fill(
        self,
        fill_spots: Sequence[Tile],
        draw: _PocketDraw,
        reach: AbstractSet[Tile] | None = None,
        front: float = 0.0,
    ) -> None:
        """50 % resource | 25 % chest (non-artifact) | 25 % hero structure for each fill tile.

        reach: placement eligibility set — defaults to global_place (strict: open_set &
        reachable8), but pocket callers pass global_reach8 so that approach cells of
        adjacent objects (excluded from open_set but physically passable) can still
        receive pickups inside the pocket."""
        _r = reach if reach is not None else self.global_place
        target = self._target(_r, draw, front)
        for t in fill_spots:
            roll = draw.rng.random()
            if roll < 0.50:
                _ = place_one(target, _cache_spec(Purpose.RESOURCE_PILE, draw.pool_res), t[0], t[1])
            elif roll < 0.75:
                self._fill_chest(target, draw, t)
            else:
                self._fill_visit(target, draw, t)

    def run(self) -> PocketFill:
        for candidates in self.blobs:
            n0, h0 = len(self.objs), len(self.held)
            self._reset()
            self._examine(candidates)
            self.decisions.append(self._decision(candidates, n0, h0))
        return PocketFill(
            self.objs, len(self.blobs), self.pocket_depth_by_tile, self.held, self.decisions
        )

    def _examine(self, candidates: Sequence[PP.Candidate]) -> None:
        zid = self._planned_zone(candidates)
        if zid is not None:
            self._planned, self._zone = True, zid
            self._fill_planned(candidates, zid)
            return
        # Find the best guardable candidate (guard fits at the ZoC-centre position
        # whose ZoC seals the pocket and both mouth tiles are within it).
        pick = self._choose(candidates)
        if pick is None:
            self._why = PocketOutcome.NO_ZONE
            return
        self._zone = pick.zid
        self._used = (pick.ref_g, pick.pocket, pick.mouth)
        self._fill_pocket(pick)

    def _decision(self, candidates: Sequence[PP.Candidate], n0: int, h0: int) -> PocketDecision:
        used = self._used if self._used is not None else PP.largest(candidates)
        new = self.objs[n0:]
        ward = self._ward
        held = {h.tile for h in self.held[h0:]}
        if self._why is not None:
            outcome = self._why
        elif self._guard is not None:
            outcome = PocketOutcome.GUARDED
        elif new or held:
            outcome = PocketOutcome.UNGUARDED
        else:
            outcome = PocketOutcome.EMPTY
        return PocketDecision(
            level=self.level,
            zone=self._zone,
            planned=self._planned,
            kind=self._kind(used).value if self._planned else None,
            tiles=tuple(sorted(used[1])),
            mouth=tuple(sorted(used[2])),
            outcome=outcome,
            guard=self._guard,
            ward=None if ward is None else ward[0],
            ward_tier=None if ward is None else ward[1],
            ward_held=ward is not None and ward[0] in held,
            placed=tuple(((o.x, o.y), o.purpose) for o in new),
        )

    def _planned_zone(self, candidates: Sequence[PP.Candidate]) -> int | None:
        for g, _pocket, mouth in sorted(candidates, key=lambda c: -len(c[1])):
            zid = self._zone_for(g, mouth)
            if zid is not None:
                return zid if self.plan and zid in self.plan.zids else None
        return None

    def _fill_planned(self, candidates: Sequence[PP.Candidate], zid: int) -> None:
        big = PP.largest(candidates)
        self._used = big
        if self._kind(big) is PP.PocketKind.DEEP:
            for cand in candidates:
                if self._kind(cand) is not PP.PocketKind.DEEP:
                    continue
                if self._guard_fits(cand[0]) and self._leaves_cache_spot(cand[0], cand[1]):
                    if self._guarded(cand, zid):
                        return
                    break
        self._unguarded(big, zid)

    @staticmethod
    def _kind(cand: PP.Candidate) -> PP.PocketKind:
        depths = pocket_depths(cand[1], cand[2])
        return PP.pocket_kind(len(cand[1]), max(depths.values()) + 1 if depths else 0)

    def _planned_draw(self, zid: int, g: Tile, salt: int) -> _PocketDraw:
        terrain = self.terrain_of[zid]
        pool_res = self.catalog.candidates(Purpose.RESOURCE_PILE, terrain)
        pool_art = self.catalog.candidates(Purpose.REWARD_PICKUP, terrain)
        boxes = self.catalog.types_with(Trait.REWARD_BOX)
        chests = self.catalog.types_with(Trait.CHEST)
        rng = random.Random(self.seed ^ (g[0] * 92821) ^ (g[1] * 131071) ^ salt)
        return _PocketDraw(
            rng,
            self.gameplay[terrain],
            pool_res,
            pool_art,
            [i for i in pool_art if i.type in chests and i.type not in boxes],
            (),
            [i for i in pool_art if i.type in boxes],
            terrain,
        )

    def _spots(self, cand: PP.Candidate, terrain: str, *covers: CoverIndex) -> list[Tile]:
        return [
            t
            for t in cand[1]
            if t != cand[0]
            and self._open_tile(t)
            and t in self.global_place
            and self._on_terrain(t, terrain)
            and self._pickup_fits(t, *covers)
        ]

    def _on_terrain(self, t: Tile, terrain: str) -> bool:
        zid = self.zone_of.get(t)
        return zid is not None and self.terrain_of[zid] == terrain

    def _guarded(self, cand: PP.Candidate, zid: int) -> bool:
        g = cand[0]
        draw = self._planned_draw(zid, g, 0x9C4)
        with_guard = CoverIndex([PlacedObject.at(self.guard_ident, g, purpose=Purpose.GUARD)])
        spots = PP.deepest_spots(self._spots(cand, draw.terrain, with_guard), g, PP.FILL_CAP + 1)
        mark, n0, h0 = self.cover.mark(), len(self.objs), len(self.held)
        level = self.prize_guard.level(draw.rng, zid)
        floor, front = self._front(g, spots, level)
        target = self._target(self.global_place, draw, front)
        if spots and self._place_ward(target, draw, spots[-1], ward_tier(level)):
            self._ward = (spots[-1], ward_tier(level))
            for t in spots[:-1]:
                self._loose_fill(target, draw, t)
            if self._place_guard(g, level, draw, floor):
                self._record_filled(cand, n0)
                self._used = cand
                self._guard = (g, level)
                return True
        self._ward = None
        self.cover.rollback(mark)
        del self.objs[n0:]
        del self.held[h0:]
        return False

    def _front(self, guard: Tile, prizes: Sequence[Tile], level: int) -> tuple[float, float]:
        """The floor the mouth guard is posted with and the strength it counts for in front of
        the pocket's prizes. Both are nothing when a walk or a landing reaches a prize around
        the guard, so each prize then carries its whole price on itself."""
        if not all(sealed_by(self.global_true, self.sea, guard, t) for t in prizes):
            return 0.0, 0.0
        floor = front_floor(ARTIFACT_POWER[ward_tier(level)])
        return floor, self.stacks.ahead(level, floor)

    def _ward_ident(self, terrain: str, tier: ArtifactTier, rng: random.Random) -> Identity:
        if tier == "relic" and rng.random() < UNTIERED_RELIC_SHARE:
            untiered = next(
                (
                    i
                    for i in self.catalog.by_context(PlacementContext.GUARDED_PICKUP, terrain)
                    if self.catalog.artifact_tier(i.kind) is None
                    and self.catalog.can_roll_late(i.kind)
                    and not any(role.blocks for _dx, _dy, role in i.footprint.cells)
                ),
                None,
            )
            if untiered is not None:
                return untiered
        return self.catalog.random_artifact(tier)

    def _place_ward(
        self, target: PlaceTarget, draw: _PocketDraw, t: Tile, tier: ArtifactTier
    ) -> bool:
        art = _cache_spec(
            Purpose.REWARD_PICKUP, draw.pool_art, self._ward_ident(draw.terrain, tier, draw.rng)
        )
        if self._hold(target, art, t, draw.terrain):
            return True
        box = draw.rng.choice(draw.pool_box) if draw.pool_box else None
        return box is not None and place_one(
            target, _cache_spec(Purpose.REWARD_PICKUP, draw.pool_art, box), t[0], t[1]
        )

    def _hold(self, target: PlaceTarget, spec: PlaceSpec, t: Tile, terrain: str) -> bool:
        hold = hold_prize(target, spec, (t,))
        if hold is not None:
            self.held.append(hold.at(self.level, terrain))
        return hold is not None

    def _loose_fill(self, target: PlaceTarget, draw: _PocketDraw, t: Tile) -> None:
        if draw.rng.random() < PP.CHEST_SHARE and draw.pool_chest:
            ci = self._pick_spaced(draw.pool_chest, t, draw.rng)
            spec = _cache_spec(Purpose.REWARD_PICKUP, draw.pool_art, ci)
            if ci is not None and place_one(target, spec, t[0], t[1]):
                self._register(ci, t[0], t[1])
                return
        _ = place_one(target, _cache_spec(Purpose.RESOURCE_PILE, draw.pool_res), t[0], t[1])

    def _unguarded(self, cand: PP.Candidate, zid: int) -> None:
        g = cand[0]
        draw = self._planned_draw(zid, g, 0x5A1)
        n0 = len(self.objs)
        target = self._target(self.global_place, draw)
        for t in PP.deepest_spots(self._spots(cand, draw.terrain), g, PP.FILL_CAP):
            self._loose_fill(target, draw, t)
        self._record_filled(cand, n0)

    def _record_filled(self, cand: PP.Candidate, n0: int) -> None:
        placed = ({(o.x, o.y) for o in self.objs[n0:]} | {h.tile for h in self.held}) & cand[1]
        if not placed:
            return
        self.filled += 1
        depths = pocket_depths(cand[1], cand[2])
        max_d = max(depths.values()) if depths else 0
        for t in placed:
            self.pocket_depth_by_tile[t] = depths.get(t, 0) / max_d if max_d else 0.0

    def _zone_for(self, cand_g: Tile, cand_mouth_fs: frozenset[Tile]) -> int | None:
        cand_zid = self.zone_of.get(cand_g)
        if cand_zid is None:
            for mt in sorted(cand_mouth_fs):
                cand_zid = self.zone_of.get(mt)
                if cand_zid:
                    break
        return cand_zid

    def _guard_fits(self, cand_g: Tile) -> bool:
        guard_mask = self.guard_mask
        if cand_g in self.approach or cand_g in self.cover.claims:
            return False
        if not guard_spaced(cand_g, self.guards):
            return False
        if not all(
            c in self.global_place and c not in self.cover.claims
            for c in FP.interactive_cells(guard_mask, cand_g[0], cand_g[1])
        ):
            return False
        if self.protect_pairs:
            blocked = self.protect_blocked | guard_stand(guard_mask, cand_g[0], cand_g[1])
            if not all(
                reachable(self.global_true, blocked, src, dst) for src, dst in self.protect_pairs
            ):
                return False  # would seal a town off from its own starting mine
        if any(c in self.decor_blk for c in FP.interactive_cells(guard_mask, cand_g[0], cand_g[1])):
            return False
        return self.cover.accepts(PlacedObject.at(self.guard_ident, cand_g, purpose=Purpose.GUARD))

    def _open_tile(self, t: Tile) -> bool:
        return t not in self.cover.claims and t not in self.approach

    def _pickup_fits(self, t: Tile, *covers: CoverIndex) -> bool:
        probe = PlacedObject.at(self.pickup_ident, t, purpose=Purpose.REWARD_PICKUP)
        return all(cover.accepts(probe) for cover in (self.cover, *covers))

    def _leaves_cache_spot(self, cand_g: Tile, cand_pocket: frozenset[Tile]) -> bool:
        with_guard = CoverIndex([PlacedObject.at(self.guard_ident, cand_g, purpose=Purpose.GUARD)])
        return any(
            self._open_tile(t)
            and t in self.global_place
            and t != cand_g
            and self._pickup_fits(t, with_guard)
            for t in cand_pocket
        )

    def _choose(
        self, candidates: Sequence[tuple[Tile, frozenset[Tile], frozenset[Tile]]]
    ) -> _PocketPick | None:
        first: _PocketPick | None = None
        for cand_g, cand_pocket, cand_mouth_fs in candidates:
            cand_zid = self._zone_for(cand_g, cand_mouth_fs)
            if cand_zid is None:
                continue
            if first is None:
                first = _PocketPick(None, cand_pocket, cand_zid, cand_mouth_fs, cand_g)
            if self._guard_fits(cand_g) and self._leaves_cache_spot(cand_g, cand_pocket):
                return _PocketPick(cand_g, cand_pocket, cand_zid, cand_mouth_fs, cand_g)
        return first

    def _fill_pocket(self, pick: _PocketPick) -> None:
        guard_tile, pocket, ref_g = pick.guard_tile, pick.pocket, pick.ref_g

        # Every pocket requires a guard — skip if none could be placed.
        if guard_tile is None:
            self._why = PocketOutcome.NO_GUARD_SPOT
            return

        # Reference point for distance-sorting.
        ref = guard_tile

        terrain = self.terrain_of[pick.zid]
        st = self.gameplay[terrain]
        pool_res = self.catalog.candidates(Purpose.RESOURCE_PILE, terrain)
        pool_art = self.catalog.candidates(Purpose.REWARD_PICKUP, terrain)
        rng = random.Random(self.seed ^ (ref_g[0] * 92821) ^ (ref_g[1] * 131071) ^ 0x9C4)
        # Pocket tiles are passable (in global_true) and reachable (in global_reach8);
        # some may be approach cells of adjacent gameplay objects (excluded from
        # open_set / global_place) -- physically walkable, but nothing NEW may be
        # placed there (2026-09 diagnosis: a cache_spot selected against the looser
        # global_reach8 while the actual `_place_one` calls below gate on the
        # stricter global_place was ALWAYS going to fail placement, yet still got
        # painted magenta by the depth-recording below -- "not all magenta tiles are
        # filled"). Select against global_place, the same set every placement call
        # below actually uses, so a selected cache_spot always CAN receive an object.
        cache_spots = [
            t
            for t in pocket
            if self._open_tile(t) and t in self.global_place and self._on_terrain(t, terrain)
        ]
        if not cache_spots:
            self._why = PocketOutcome.NO_CACHE_SPOT
            return

        # Sort nearest-to-ref (index 0) → deepest (index -1).
        cache_spots.sort(key=lambda t: max(abs(t[0] - ref[0]), abs(t[1] - ref[1])))

        # Chest pool: the same explicit allow-list as loot zones (treasure chest,
        # campfire, pandora's box) -- "entirely filled with chests, pandora boxes,
        # resources, and one-tile hero-strengthening structures" (user-mandated), not
        # "everything but an artifact" (which would let scholar/corpse/spell-scroll/
        # leanTo/wagon/warriorTomb/denOfThieves leak in too).
        pool_chest = [i for i in pool_art if i.type in self.catalog.types_with(Trait.CHEST)]
        luck = self.catalog.types_with(Trait.LUCK)
        pool_vis = solo_visit_pool(self.catalog, terrain, exclude_types=luck)
        draw = _PocketDraw(rng, st, pool_res, pool_art, pool_chest, pool_vis, terrain=terrain)
        self._commit(pick, ref, cache_spots, draw)

    def _commit(
        self, pick: _PocketPick, ref: Tile, cache_spots: list[Tile], draw: _PocketDraw
    ) -> None:
        guard_tile = pick.guard_tile

        # Every pocket (1-10 tiles): guard at the mouth + one artifact at the deepest
        # tile, tier matching the guard's level exactly (user-mandated) -- the rest
        # (if any) filled with chests/resources/hero structures.
        lvl = self.prize_guard.level(draw.rng, pick.zid)
        tier = ward_tier(lvl)
        floor, front = (
            (0.0, 0.0) if guard_tile is None else self._front(guard_tile, cache_spots, lvl)
        )

        if guard_tile is not None and not self._place_guard(guard_tile, lvl, draw, floor):
            self._why = PocketOutcome.GUARD_REFUSED
            return
        self._guard = None if guard_tile is None else (guard_tile, lvl)

        avail = [t for t in cache_spots if self._open_tile(t) and self._pickup_fits(t)]
        avail.sort(key=lambda t: max(abs(t[0] - ref[0]), abs(t[1] - ref[1])))
        if not avail:
            self._why = PocketOutcome.NO_FREE_TILE
            return

        self._record_depths(pick, cache_spots)

        art_spot = avail[-1:]  # deepest tile gets the artifact
        fill_spots = avail[:-1]

        # Artifact at the deepest tile — tier matches guard level. Falls back to a
        # plain resource pile if the tiered identity doesn't land (mirrors
        # `_pocket_fill`'s own per-tile fallback): the tile was already selected via
        # `cache_spots`/`global_place`, so it CAN take something -- it must not stay
        # empty under the tile it was recorded as pocket depth for.
        if art_spot:
            self._ward = (art_spot[0], tier)
            self._place_artifact(
                art_spot[0], self._ward_ident(draw.terrain, tier, draw.rng), draw, front
            )

        # Use global_place so fill and artifact never stack on top of gameplay objects.
        self._pocket_fill(fill_spots, draw, self.global_place, front)

    def _place_guard(self, guard_tile: Tile, lvl: int, draw: _PocketDraw, floor: float) -> bool:
        stack = self.stacks.post(self.catalog, lvl, guard_tile, floor, allow_random=True)
        if not place_one(
            self._target(self.global_place, draw),
            PlaceSpec(
                Purpose.GUARD, None, ident=stack.ident, payload=stack.guard, interactive_only=True
            ),
            guard_tile[0],
            guard_tile[1],
        ):
            return False
        self.objs[-1].pocket_guard = True
        self.guards.append(guard_tile)
        if self.protect_pairs:
            self.protect_blocked |= guard_stand(self.guard_mask, guard_tile[0], guard_tile[1])
        return True

    def _place_artifact(self, t: Tile, ident: Identity, draw: _PocketDraw, front: float) -> None:
        target = self._target(self.global_place, draw, front)
        art = _cache_spec(Purpose.REWARD_PICKUP, draw.pool_art, ident)
        if not self._hold(target, art, t, draw.terrain):
            _ = place_one(target, _cache_spec(Purpose.RESOURCE_PILE, draw.pool_res), t[0], t[1])

    def _record_depths(self, pick: _PocketPick, cache_spots: list[Tile]) -> None:
        pocket = pick.pocket
        # This pocket is genuinely committed now -- a guard is down and at least one cache
        # tile is actually going to receive an object below. Only NOW record its geometric
        # extent + depth gradient for the debug overlay (rendering only; it never re-derives
        # this from objects) -- recording it any earlier (right after the guard-required gate)
        # painted a pocket magenta even when every later gate (`cache_spots`/`avail`
        # empty, guard placement itself failing) still dropped it with zero objects
        # actually placed (2026-09 diagnosis: "not all magenta tiles are filled").
        #
        # Restrict WHICH tiles get recorded to `fillable`: every selected cache_spot
        # (will receive an object below, or already got the guard) plus any pocket
        # tile some earlier pass already claimed. A pocket tile that is neither -- e.g.
        # an approach cell of an adjacent object, walkable but off-limits to new
        # placements -- is not a real fillable part of this pocket; painting it magenta
        # would repeat the same "empty tile with nothing underneath" bug one tile at a
        # time instead of one whole pocket at a time.
        fillable = set(cache_spots) | (pocket & self.cover.claims)
        depths = pocket_depths(pocket, pick.mouth)
        max_d = max(depths.values()) if depths else 0
        for t, d in depths.items():
            if t not in fillable:
                continue
            self.pocket_depth_by_tile[t] = d / max_d if max_d else 0.0
