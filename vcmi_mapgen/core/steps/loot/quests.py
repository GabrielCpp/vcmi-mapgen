"""Seer hut quests: each links a named artifact in one zone to the seer hut that asks
for it in another."""

from __future__ import annotations

import random
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.grid.snug import sided, snug, solid_cells
from vcmi_mapgen.core.grid.splits import splits
from vcmi_mapgen.core.model import CoverIndex, Identity, PlacedObject, Quest, Reward, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.ground import Ground
from vcmi_mapgen.core.placement.keeper import Keepers
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.power import power
from vcmi_mapgen.core.placement.rewards import creatures_of, hut_pay, seerhut_quest
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.priors.gameplay import GameplayStats
from vcmi_mapgen.core.steps.loot.lands import SeatLand, mostly
from vcmi_mapgen.core.steps.loot.result import QuestDecision

SEERHUT_ZONE_RATIO = 4  # ~1 seer-hut quest per 4 eligible zones -- zone_engine.py's own
# corpus-replay convention for the same object
MAX_SEER_HUTS = 6
SEERHUT_MIN_REACH = 8  # a zone needs at least this many free reachable tiles to be worth
# drawing into a quest (host EITHER the hut or its artifact)


@dataclass(frozen=True, slots=True)
class SeerHutContext:
    gameplay: GameplayStats
    pocket_tiles: AbstractSet[Tile]
    existing_objs: Sequence[PlacedObject] = ()
    used_artifacts: set[str] | None = None
    cover: CoverIndex | None = None
    level: int = 0
    stacks: Stacks | None = None
    ground: Ground = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class _Bound:
    """The seat a hut serves, what it pays and the plan that says whose land a tile is."""

    seat: int
    pay: Reward
    plan: SeatPlan

    def holds(self, level: int, tile: Tile) -> bool:
        return self.plan.seat_at(level, tile[0], tile[1]) == self.seat


@dataclass(frozen=True, slots=True)
class _QuestEnv:
    catalog: Catalog
    eligible: Sequence[ZoneRecord]
    ptiles: AbstractSet[Tile]
    used_artifacts: set[str]
    objs: list[PlacedObject]
    bounds: tuple[int, int] | None
    cover: CoverIndex
    gameplay: GameplayStats
    stacks: Stacks
    ground: Ground
    level: int = 0
    bound: _Bound | None = None
    walk: AbstractSet[Tile] = field(kw_only=True)

    def closed(self, t: Tile) -> bool:
        """Whether a hero cannot stand on ``t``: off every zone's walkable land, or under a
        blocking cell."""
        return t not in self.walk or any(c.role.blocks for c in self.cover.covers_at(t))

    def on_land(self, tiles: AbstractSet[Tile]) -> list[Tile]:
        """The tiles of ``tiles`` the quest may use, sorted: every one for an unbound hut,
        the bound seat's own land for a bound one."""
        return sorted(t for t in tiles if self.bound is None or self.bound.holds(self.level, t))


def place_seer_hut_quests(
    catalog: Catalog,
    zone_records: Sequence[ZoneRecord],
    context: SeerHutContext,
    seed: int = 1,
    bounds: tuple[int, int] | None = None,
) -> tuple[list[PlacedObject], list[QuestDecision]]:
    """One or more Seer Hut quests for the WHOLE level (VCMI RMG convention: a seer hut's
    mission gates on a single named artifact the hero must find and hand-carry to it). Each
    quest links two placements in DIFFERENT zones -- the quest's target artifact (an
    unguarded findable pickup, same "always free in open ground" doctrine as scatter loot --
    see the module docstring) and the seer hut itself (a rigid visitable building) -- with the
    hut's `options.quest.limiter.artifacts` naming the exact artifact identity placed for it.

    Runs once per level, after every zone's own gameplay/vegetation/scatter is finalized and
    the map-level G2/island repair has run (so both placements land on truly reachable
    ground), and BEFORE the pocket-cache pass claims the remaining nooks -- `zone_records`'
    `open_set`/`reach` and the cover are shared with that pass, so tiles this function spends are
    already excluded when pockets are judged.

    `context.used_artifacts`, when passed, is a set MUTATED in place and shared across every level's
    call for the same map (see `pp_map.build`) -- a named artifact is a map-unique relic in
    vanilla H3, so one quest's target must never double as another level's target too.

    `zone_records` is a list of {"zid", "terrain", "ts", "open_set", "passable", "reach"}
    (see `pp_map._run_level`/`place_pocket_caches`). Returns (objs, quests), one
    ``QuestDecision`` per quest placed."""
    cover = context.cover if context.cover is not None else CoverIndex(context.existing_objs)
    eligible = [zr for zr in zone_records if len(zr.reach - cover.claims) >= SEERHUT_MIN_REACH]
    if len(eligible) < 2:
        return [], []
    n = min(MAX_SEER_HUTS, max(1, len(eligible) // SEERHUT_ZONE_RATIO))

    rng_pair = random.Random(seed ^ 0xEE47)
    objs: list[PlacedObject] = []
    used_artifacts = context.used_artifacts if context.used_artifacts is not None else set[str]()
    decisions: list[QuestDecision] = []
    # Pre-compute which zones have pocket tiles so the per-attempt loop can skip quickly.
    _ptiles_global = context.pocket_tiles
    env = _QuestEnv(
        catalog,
        eligible,
        _ptiles_global,
        used_artifacts,
        objs,
        bounds,
        cover,
        context.gameplay,
        Stacks.default(seed) if context.stacks is None else context.stacks,
        context.ground,
        context.level,
        walk=frozenset[Tile]().union(*(zr.passable for zr in zone_records)),
    )

    for i in range(n):
        idx_hut, idx_art = rng_pair.sample(range(len(eligible)), 2)
        rng = random.Random(seed ^ (i * 92821) ^ 0xEE47)
        decision = _place_quest(env, rng, idx_hut, idx_art)
        if decision is not None:
            decisions.append(decision)
    return objs, decisions


def _place_quest(
    env: _QuestEnv, rng: random.Random, idx_hut: int, idx_art: int
) -> QuestDecision | None:
    eligible = env.eligible
    hut_zr = eligible[idx_hut]

    pool_hut = env.catalog.quest_givers(hut_zr.terrain)
    if not pool_hut:
        return None
    hut_ident = rng.choice(pool_hut)

    # Find an art zone with a ≥3-tile pocket; start with the random pick then
    # try other eligible zones to avoid getting 0 quests when the chosen zone
    # has no pocket tiles available.
    art_zr_order = [eligible[idx_art]] + [
        zr for j, zr in enumerate(eligible) if j not in (idx_art, idx_hut)
    ]
    art_zr, art_ident = _pick_art_zone(env, rng, art_zr_order)
    if art_zr is None or art_ident is None or art_ident.subtype is None:
        return None  # no eligible art zone with a ≥3-tile pocket

    mark = env.cover.mark()
    art_at = len(env.objs)
    art_tile = _place_art(env, rng, art_zr, art_ident)
    if art_tile is None:
        return None

    if not _place_hut(env, rng, hut_zr, hut_ident, art_ident.subtype):
        # no room for the hut => a dangling quest artifact nobody asked for; drop it
        # rather than leave an orphaned reference
        _ = env.objs.pop()
        env.cover.rollback(mark)
        return None

    env.used_artifacts.add(art_ident.subtype)
    return _decision(env, env.objs[-1], env.objs[art_at], (hut_zr.zid, art_zr.zid))


def _decision(
    env: _QuestEnv, hut: PlacedObject, art: PlacedObject, zones: tuple[int, int]
) -> QuestDecision:
    """Record the quest of ``hut`` and what it pays."""
    quest = hut.payload
    assert isinstance(quest, Quest)
    pay = power(env.catalog, hut.kind, quest.reward)
    seat = quest.seat
    return QuestDecision(
        env.level, (hut.x, hut.y), zones[0], (art.x, art.y), zones[1], quest.artifact, seat, pay
    )


def set_artifacts(catalog: Catalog) -> set[str]:
    """Every combined artifact and every part of one. The sets step deals them whole, so no
    quest asks for one."""
    return {n for s in catalog.artifact_sets() for n in (s.name, *s.parts)}


def _pick_art_zone(
    env: _QuestEnv, rng: random.Random, art_zr_order: Sequence[ZoneRecord]
) -> tuple[ZoneRecord, Identity] | tuple[None, None]:
    for cand_art_zr in art_zr_order:
        art_eligible = env.ptiles & (cand_art_zr.reach - env.cover.claims)
        if not art_eligible:
            continue
        cand_pool_art = sorted(
            (
                a
                for a in env.catalog.candidates(Purpose.REWARD_PICKUP, cand_art_zr.terrain)
                if a.type in env.catalog.types_with(Trait.ARTIFACT)
                and a.subtype not in env.used_artifacts
            ),
            key=lambda a: a.kind,
        )
        if not cand_pool_art:
            continue
        return cand_art_zr, rng.choice(cand_pool_art)
    return None, None


def _place_art(
    env: _QuestEnv, rng: random.Random, art_zr: ZoneRecord, art_ident: Identity
) -> Tile | None:
    st_art = env.gameplay[art_zr.terrain]
    art_cands = env.on_land(env.ptiles & (art_zr.reach - env.cover.claims))
    rng.shuffle(art_cands)
    target = PlaceTarget(
        env.catalog,
        env.objs,
        env.cover,
        art_zr.reach,
        rng,
        st_art,
        bounds=env.bounds,
        keepers=Keepers(env.stacks),
        ground=env.ground,
    )
    spec = PlaceSpec(Purpose.REWARD_PICKUP, None, ident=art_ident)
    for t in art_cands:
        if place_one(target, spec, t[0], t[1]):
            return t
    return None


def _place_hut(
    env: _QuestEnv, rng: random.Random, hut_zr: ZoneRecord, hut_ident: Identity, art_subtype: str
) -> bool:
    st_hut = env.gameplay[hut_zr.terrain]
    hut_cands = env.on_land(hut_zr.reach - env.cover.claims)
    rng.shuffle(hut_cands)
    hut_cands = _tucked_first(env, hut_ident, hut_cands)
    quest = (
        seerhut_quest(rng, art_subtype, creatures_of(env.catalog))
        if env.bound is None
        else Quest(art_subtype, env.bound.pay, env.bound.seat)
    )
    target = PlaceTarget(
        env.catalog,
        env.objs,
        env.cover,
        hut_zr.reach,
        rng,
        st_hut,
        bounds=env.bounds,
        ground=env.ground,
    )
    spec = PlaceSpec(
        Purpose.QUEST_GATE, None, ident=hut_ident, payload=quest, interactive_only=True
    )
    return any(place_one(target, spec, t[0], t[1]) for t in hut_cands)


def _tucked_first(env: _QuestEnv, ident: Identity, cands: Sequence[Tile]) -> list[Tile]:
    """``cands`` in their order within three tiers: the anchors where the hut sits snug with its
    front open and closes off no land, then those where it rests against a closed tile, then
    the rest."""
    tucked: list[Tile] = []
    beside: list[Tile] = []
    rest: list[Tile] = []
    for t in cands:
        if _tucked(env, ident, t):
            tucked.append(t)
        elif sided(ident.footprint, t, env.closed):
            beside.append(t)
        else:
            rest.append(t)
    return tucked + beside + rest


def _tucked(env: _QuestEnv, ident: Identity, anchor: Tile) -> bool:
    if not snug(ident.footprint, anchor, env.closed):
        return False
    approach = FP.footprint_cells(ident.footprint, *anchor)[2]
    if approach is None or env.closed(approach):
        return False
    body = [t for t, _role in solid_cells(ident.footprint, anchor)]
    return not splits(body, lambda t: not env.closed(t), 1)


@dataclass(frozen=True, slots=True)
class SeatHutContext:
    gameplay: GameplayStats
    used_artifacts: set[str]
    stacks: Stacks
    bounds: tuple[int, int] | None = None


@dataclass(slots=True)
class SeatHuts:
    """What `place_seat_huts` made: the objects, one decision per hut and the seats left with no
    room."""

    objs: list[PlacedObject]
    quests: list[QuestDecision]
    no_room: list[int]


def _treasure_art(env: _QuestEnv, rng: random.Random, zr: ZoneRecord) -> Identity | None:
    treasure = set(env.catalog.artifacts("treasure"))
    pool = sorted(
        (
            a
            for a in env.catalog.candidates(Purpose.REWARD_PICKUP, zr.terrain)
            if a.type in env.catalog.types_with(Trait.ARTIFACT)
            and a.subtype in treasure
            and a.subtype not in env.used_artifacts
        ),
        key=lambda a: a.kind,
    )
    return rng.choice(pool) if pool else None


def _seat_pair(
    env: _QuestEnv, rng: random.Random, zones: Sequence[ZoneRecord]
) -> QuestDecision | None:
    """The first artifact and hut of the bound seat that fit on ``zones``' tiles."""
    for art_zr in zones:
        art_env = replace(env, ptiles=art_zr.reach)
        ident = _treasure_art(env, rng, art_zr)
        if ident is None or ident.subtype is None:
            continue
        mark, art_at = env.cover.mark(), len(env.objs)
        if _place_art(art_env, rng, art_zr, ident) is None:
            continue
        for hut_zr in zones:
            pool = env.catalog.quest_givers(hut_zr.terrain)
            if pool and _place_hut(env, rng, hut_zr, rng.choice(pool), ident.subtype):
                env.used_artifacts.add(ident.subtype)
                return _decision(env, env.objs[-1], env.objs[art_at], (hut_zr.zid, art_zr.zid))
        del env.objs[art_at:]
        env.cover.rollback(mark)
    return None


def place_seat_huts(
    catalog: Catalog,
    plan: SeatPlan,
    lands: Sequence[SeatLand],
    context: SeatHutContext,
    seed: int,
) -> SeatHuts:
    """For each seat the plan owes hero power, in seat order, one hut and the artifact it asks
    for, both on tiles the plan says the seat reaches first. The artifact is a treasure-class
    artifact no quest has used. The hut pays `hut_pay` of what the seat is owed and holds the
    seat's colour. The zones that serve the seat are those where it is first on at least half
    of the passable tiles, drawn in an order from the seed and the seat, and the hut and its
    artifact may share one. A seat with no pair of tiles is recorded in ``no_room``."""
    made = SeatHuts([], [], [])
    for seat, owed in enumerate(plan.owed):
        if owed <= 0:
            continue
        rng = random.Random(seed ^ 0x5EA7 ^ seat)
        taken = set(context.used_artifacts)
        pay = hut_pay(catalog, rng, owed, taken)
        found = None
        order = [
            land for land in lands if any(mostly(plan, land.level, z, seat) for z in land.records)
        ]
        rng.shuffle(order)
        for land in order:
            zones = [z for z in land.records if mostly(plan, land.level, z, seat)]
            rng.shuffle(zones)
            env = _QuestEnv(
                catalog,
                land.records,
                frozenset(),
                taken,
                made.objs,
                context.bounds,
                land.cover,
                context.gameplay,
                context.stacks,
                land.ground,
                land.level,
                _Bound(seat, pay, plan),
                walk=frozenset[Tile]().union(*(zr.passable for zr in land.records)),
            )
            start = len(made.objs)
            found = _seat_pair(env, rng, zones)
            if found is not None:
                for o in made.objs[start:]:
                    o.level = land.level
                break
        if found is None:
            made.no_room.append(seat)
            continue
        context.used_artifacts.update(taken)
        made.quests.append(found)
    return made
