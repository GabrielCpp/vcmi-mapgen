"""LootStep: seer-hut quests and guarded pocket caches over the finished level."""

from __future__ import annotations

import collections
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import final, override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.pockets import Pockets, find_pockets, find_rooms
from vcmi_mapgen.core.model import CoverIndex, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.placement.ways import kept_rules
from vcmi_mapgen.core.planning.content import ContentPlan
from vcmi_mapgen.core.planning.guarding import prize_guard
from vcmi_mapgen.core.planning.pricing import held_of
from vcmi_mapgen.core.planning.seat_plan import (
    Forecast,
    SeatPlan,
    deal_piles,
    forecast_zones,
    seat_plan,
)
from vcmi_mapgen.core.planning.zone_index import ZoneIndex, ZoneRecord
from vcmi_mapgen.core.planning.zone_plan import ZonePlan
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.priors.pocket_masks import PocketMask
from vcmi_mapgen.core.reading.promise import player_maps
from vcmi_mapgen.core.steps.gameplay.result import PromisedWays, TownsIndex
from vcmi_mapgen.core.steps.loot import pickups as PK
from vcmi_mapgen.core.steps.loot import pocket_plan as PP
from vcmi_mapgen.core.steps.loot import quests as QU
from vcmi_mapgen.core.steps.loot.army import SeatArmy, place_seat_army
from vcmi_mapgen.core.steps.loot.home import PayDecision, Reach, pay_home_towns
from vcmi_mapgen.core.steps.loot.lands import SeatContext, SeatLand
from vcmi_mapgen.core.steps.loot.pockets import access_tiles, occupied_tiles
from vcmi_mapgen.core.steps.loot.result import LootResult, PocketDecision, QuestDecision
from vcmi_mapgen.core.steps.portal.result import PortalResult
from vcmi_mapgen.core.steps.treasure.result import TreasureResult


def _precompute_pockets(
    zone_records: list[ZoneRecord],
    masks: Sequence[PocketMask],
    occupied: AbstractSet[Tile],
) -> tuple[dict[Tile, tuple[frozenset[Tile], frozenset[Tile]]], set[Tile]]:
    _global_true_pkt: set[Tile] = set()
    for _zr_pkt in zone_records:
        _global_true_pkt |= _zr_pkt.passable
    _raw_pkt = find_pockets(_global_true_pkt, masks, occupied)
    _pocket_tiles_pkt: set[Tile] = set()
    for _g_pkt, (_pt_pkt, _mf_pkt) in _raw_pkt.items():
        if len(_pt_pkt) >= 3:
            _pocket_tiles_pkt |= set(_pt_pkt)
    return _raw_pkt, _pocket_tiles_pkt


def _sea(grid: Sequence[Sequence[Terrain]]) -> frozenset[Tile]:
    return frozenset((x, y) for y, row in enumerate(grid) for x, t in enumerate(row) if t.is_water)


def _with_rooms(
    raw: dict[Tile, tuple[frozenset[Tile], frozenset[Tile]]],
    zone_records: Sequence[ZoneRecord],
    barred: AbstractSet[Tile],
) -> dict[Tile, tuple[frozenset[Tile], frozenset[Tile]]]:
    passable = frozenset(t for zr in zone_records for t in zr.passable)
    loot = {t for zr in zone_records if zr.loot_zone for t in zr.ts}
    merged = dict(raw)
    for g, room in find_rooms(passable, barred | loot).items():
        if g not in merged or len(room[0]) > len(merged[g][0]):
            merged[g] = room
    return merged


@final
class LootStep(PipelineStep):
    """Content that depends on the finished walkable field: seer-hut quests and guarded
    pocket caches.

    Config:
        priors      The corpus priors; the step reads the level-0 gameplay statistics and
                    each level's place content.
        seed        RNG seed.
        size        Map side length in tiles (square).

    inject(ctx): ``ZoneIndex`` (targets/zone_records), ``TownsIndex`` (player_zids),
    ``ZonePlan`` and ``ContentPlan``, whose intents turn on the planned pockets of a level and
    whose hops pick each pocket guard's level from the corpus spread.

    Produces: appends its objects to ``map_state.objs`` and provides ``LootResult``
    and the ``SeatPlan``, made once its guards stand.
    """

    def __init__(self, priors: Priors, seed: int = 3, size: int = 72) -> None:
        self.priors = priors
        self.seed = seed
        self.size = size
        self.objs: list[PlacedObject] = []
        self._ctx = ProviderRegistry()
        self._targets: dict[int, list[Tile]] = {}
        self._zone_records: dict[int, list[ZoneRecord]] = {}
        self._claims: dict[int, frozenset[Tile]] = {}
        self._player_zids: list[tuple[int, int]] = []
        self._plan = ContentPlan()
        self._ways = PromisedWays()
        self._sea: dict[int, frozenset[Tile]] = {}
        self._zone_plan = ZonePlan({}, ())
        self._cutoff: list[HeldPrize] = []

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx
        self._ways = ctx.get(PromisedWays, PromisedWays())
        zones = ctx.require(ZoneIndex)
        self._targets = zones.targets
        self._zone_records = zones.zone_records
        self._claims = zones.claims
        self._player_zids = ctx.require(TownsIndex).player_zids
        self._plan = ctx.get(ContentPlan, ContentPlan())
        self._zone_plan = ctx.require(ZonePlan)
        treasure = ctx.get(TreasureResult, TreasureResult()).places
        portal = ctx.get(PortalResult, PortalResult()).places
        self._cutoff = held_of(treasure, portal)

    def _place_level_loot(
        self,
        catalog: Catalog,
        level: int,
        objs: list[PlacedObject],
        seerhut_artifacts: set[str],
        map_state: MapState,
    ) -> PK.PocketFill:
        """Seer-hut quests and guarded pocket caches for ONE level. ``objs`` is the level's
        existing objects, read only. Returns the new objects, the pocket depths and the
        prize slots the pockets hold open."""
        size, seed = self.size, self.seed
        home_zids = {zid for lvl, zid in self._player_zids if lvl == level}
        targets = self._targets[level]
        zone_records = self._zone_records[level]
        access, occupied = access_tiles(objs), occupied_tiles(objs)
        _raw_pkt, _pocket_tiles_pkt = _precompute_pockets(
            zone_records, self.priors.pocket_masks, occupied
        )
        intents = {z: i for (lvl, z), i in self._plan.intents.items() if lvl == level}
        plan = PP.level_plan(intents, zone_records)
        if plan is not None:
            _raw_pkt = _with_rooms(_raw_pkt, zone_records, occupied)
        rules = kept_rules(map_state, level, self._ways.on(level))
        cover = CoverIndex(objs, self._claims.get(level, ()), rules)
        qobjs, quests = QU.place_seer_hut_quests(
            catalog,
            zone_records,
            seed=seed,
            bounds=(size, size),
            context=QU.SeerHutContext(
                self.priors.gameplay[0],
                pocket_tiles=_pocket_tiles_pkt,
                ground=map_state.terrain[level],
                existing_objs=objs,
                used_artifacts=seerhut_artifacts,
                cover=cover,
                level=level,
                stacks=Stacks.of(self.priors, self.seed),
            ),
        )
        targets.extend((o.x, o.y) for o in qobjs)
        if quests:
            print(f"  L{level} seer hut quests: {len(quests)}")

        fill = PK.place_pocket_caches(
            catalog,
            zone_records,
            seed=seed,
            bounds=(size, size),
            context=PK.PocketContext(
                self.priors.gameplay[0],
                pockets=_raw_pkt,
                existing_objs=[*objs, *qobjs],
                home_zids=home_zids,
                cover=cover,
                plan=plan,
                guard=prize_guard(self.priors.places, self._plan, level),
                level=level,
                approach=access,
                stacks=Stacks.of(self.priors, self.seed),
                sea=self._sea.get(level, frozenset()),
                ground=map_state.terrain[level],
            ),
        )
        cobjs = fill.objs
        targets.extend((o.x, o.y) for o in cobjs)
        targets.extend(h.tile for h in fill.held)
        self._claims[level] = frozenset(cover.claims)
        ck = collections.Counter(o.purpose for o in cobjs)
        res, art = ck.get(Purpose.RESOURCE_PILE, 0), ck.get(Purpose.REWARD_PICKUP, 0)
        print(
            f"  L{level} pockets: {fill.n_pockets} found, cache res={res} "
            + f"art={art} held={len(fill.held)} guard={ck.get(Purpose.GUARD, 0)}"
        )
        return PK.PocketFill(
            [*qobjs, *cobjs], fill.n_pockets, fill.depth, fill.held, fill.decisions, quests
        )

    def _seat_plan(
        self, catalog: Catalog, map_state: MapState, held: Sequence[HeldPrize]
    ) -> tuple[SeatPlan, Reach]:
        view = MapState(
            size=map_state.size,
            terrain=map_state.terrain,
            gate_blk=map_state.gate_blk,
            objs=[*map_state.objs, *self.objs],
            player_towns=map_state.player_towns,
        )
        maps = player_maps(catalog, view, self.priors.effort.toll)
        ladder = Ladder(self.priors.effort.toll, self.priors.army)
        zones = tuple(forecast_zones(self._zone_plan.levels, self.priors.gameplay[0]))
        forecast = Forecast(zones, (*self._cutoff, *held))
        return seat_plan(catalog, view, maps, ladder, forecast), Reach(maps, ladder)

    def _lands(self, map_state: MapState) -> list[SeatLand]:
        by_level = map_state.objs_by_level(self._zone_records)
        return [
            SeatLand(
                level,
                records,
                CoverIndex(
                    [*by_level.get(level, ()), *self._objs_on(level)],
                    self._claims.get(level, ()),
                    kept_rules(map_state, level, self._ways.on(level)),
                ),
                map_state.terrain[level],
            )
            for level, records in sorted(self._zone_records.items())
        ]

    def _objs_on(self, level: int) -> list[PlacedObject]:
        return [o for o in self.objs if o.level == level]

    def _deal(
        self,
        catalog: Catalog,
        map_state: MapState,
        held: Sequence[HeldPrize],
        used_artifacts: set[str],
    ) -> tuple[QU.SeatHuts, SeatArmy, SeatPlan, tuple[PayDecision, ...]]:
        """Make the seat plan, stand each owed seat's hut, boxes and joining stack, deal the
        piles by the plan, add the step's objects to the map and set the pay of each seat's home
        town."""
        plan, reach = self._seat_plan(catalog, map_state, held)
        self._ctx.provide(plan)
        lands = self._lands(map_state)
        stacks = Stacks.of(self.priors, self.seed)
        bounds = (self.size, self.size)
        context = QU.SeatHutContext(self.priors.gameplay[0], used_artifacts, stacks, bounds)
        huts = QU.place_seat_huts(catalog, plan, lands, context, self.seed)
        self.objs.extend(huts.objs)
        army_context = SeatContext(self.priors.gameplay[0], stacks, bounds)
        army = place_seat_army(catalog, plan, lands, army_context, self.seed)
        self.objs.extend(army.objs)
        pool = catalog.candidates(Purpose.RESOURCE_PILE, Terrain.GRASS)
        deal_piles(catalog, plan, self.objs, pool, self.seed)
        map_state.add_objs(self.objs)
        pays = pay_home_towns(catalog, map_state, plan, reach, (*self._cutoff, *held))
        return huts, army, plan, pays

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        objs_by_level = map_state.objs_by_level(self._zone_records)
        self._sea = {level: _sea(grid) for level, grid in map_state.terrain.items()}

        seerhut_artifacts = QU.set_artifacts(catalog)
        pockets_by_level: Pockets = {}
        held: list[HeldPrize] = []
        quests: list[QuestDecision] = []
        decisions: list[PocketDecision] = []
        for level in sorted(objs_by_level):
            fill = self._place_level_loot(
                catalog,
                level,
                objs_by_level[level],
                seerhut_artifacts,
                map_state,
            )
            for o in fill.objs:
                o.level = level
            self.objs.extend(fill.objs)
            pockets_by_level[level] = fill.depth
            held.extend(fill.held)
            quests.extend(fill.quests)
            decisions.extend(fill.decisions)

        huts, army, plan, pays = self._deal(catalog, map_state, held, seerhut_artifacts)
        quests.extend(huts.quests)
        short = tuple(army.short.get(seat, 0) for seat in range(len(plan.army_owed)))
        self._ctx.provide(
            LootResult(
                pockets_by_level,
                tuple(held),
                tuple(quests),
                tuple(decisions),
                tuple(huts.no_room),
                tuple(army.decisions),
                short,
                pays,
            )
        )
