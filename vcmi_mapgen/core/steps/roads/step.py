"""RoadsStep: the roads, laid over the tiles every object has left walkable, then the gift a
seat with no room for its hut is owed."""

from __future__ import annotations

import random
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import replace
from typing import override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import CoverIndex, Gift, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.placement.power import hero_power
from vcmi_mapgen.core.placement.rewards import teach_pay
from vcmi_mapgen.core.placement.ways import kept_rules
from vcmi_mapgen.core.planning.overlays import place_ground_holes
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.ground import read_ground
from vcmi_mapgen.core.steps.gameplay.result import PromisedWays
from vcmi_mapgen.core.steps.loot.result import LootResult
from vcmi_mapgen.core.steps.roads.gift import gift_tile
from vcmi_mapgen.core.steps.roads.layer import RoadLayer
from vcmi_mapgen.core.steps.roads.result import RoadsResult, SeatGift
from vcmi_mapgen.core.steps.roads.sites import map_surface, road_level, visit_tile
from vcmi_mapgen.core.steps.roads.straight import liftable, straighten
from vcmi_mapgen.core.steps.terrain_gen.result import PlaceMap

SALT = 0x40AD
GIFT_SALT = 0x61F7


class RoadsStep(PipelineStep):
    """The roads of every level, laid by the ``RoadLayer`` it is given once every object
    stands, so every road tile stays walkable but the entrance a road ends on. A road may cross
    a tile decorations alone cover, and the step lifts them off it. Every road of the map takes
    one surface, drawn from the corpus surface counts. Where a road steps by a corner alone,
    the step lifts the decorations off a tile beside the step and lays the road there. Then
    each seat the loot step found no room for its hut, and the plan still owes hero power, gets
    one map event on a road tile of its own land, the first the cover accepts counted from its
    town. The event is walk-on and the tile stays walkable.

        Config:
            priors  The corpus priors; the step reads each level's road statistics.
            layer   The algorithm that lays one level's roads.
            seed    RNG seed.

        inject(ctx): ``PlaceMap`` (each level's places and passages), and when present
        ``LootResult``, ``SeatPlan`` and ``PromisedWays``.

        Produces: ``map_state.roads`` for every level the place map holds, and ``RoadsResult``.
    """

    def __init__(self, priors: Priors, layer: RoadLayer, seed: int = 3) -> None:
        self.priors: Priors = priors
        self.layer: RoadLayer = layer
        self.seed: int = seed
        self._ctx: ProviderRegistry = ProviderRegistry()
        self._places: PlaceMap = PlaceMap({})

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx
        self._places = ctx.require(PlaceMap)

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        stats_by_level = self.priors.places.values()
        surface = map_surface((s.roads for s in stats_by_level), random.Random(self.seed ^ SALT))
        walks: dict[int, AbstractSet[Tile]] = {}
        for level, places in sorted(self._places.levels.items()):
            ground = read_ground(catalog, map_state, level)
            stats = self.priors.places.get(level)
            if ground is None or stats is None:
                continue
            open_land = ground.land - map_state.gate_blk.get(level, frozenset())
            objs = map_state.objs_by_level([level])[level]
            fought = ground.zoc | ground.passages
            base = replace(
                road_level(catalog, ground, places, map_state, level),
                surface=surface,
            )
            lift = liftable(ground.walk, fought, open_land, objs)
            while True:
                laid = self.layer.lay(stats.roads, replace(base, lift=lift))
                straight = straighten(laid, ground.walk, fought, open_land, objs)
                refused = (laid.keys() & lift) - straight.walk
                if not refused:
                    break
                lift -= refused
            map_state.lift(straight.lifted)
            map_state.roads[level] = straight.roads
            walks[level] = straight.walk
        self._ctx.provide(self.gifts(catalog, map_state, walks))
        overlays = place_ground_holes(catalog, map_state, self.seed)
        if overlays:
            map_state.add_objs(overlays)

    def gifts(
        self, catalog: Catalog, map_state: MapState, walks: Mapping[int, AbstractSet[Tile]]
    ) -> RoadsResult:
        """Stand one gift for each seat of the loot step's ``no_room`` the plan still owes hero
        power, on ``map_state``, and return where each stands and which seats stay without.
        ``walks`` holds each level's walkable tiles."""
        plan = self._ctx.get(SeatPlan, SeatPlan())
        ways = self._ctx.get(PromisedWays, PromisedWays())
        covers: dict[int, CoverIndex] = {}
        gifts: list[SeatGift] = []
        none: list[int] = []
        for seat in self._ctx.get(LootResult, LootResult()).no_room:
            owed = plan.owed[seat] if seat < len(plan.owed) else 0
            if owed <= 0 or seat >= len(map_state.player_towns):
                continue
            level = map_state.player_towns[seat].level
            if level not in covers:
                rules = kept_rules(map_state, level, ways.on(level))
                covers[level] = CoverIndex(
                    [o for o in map_state.objs if o.level == level], (), rules
                )
            found = self._stand(catalog, map_state, (seat, owed), walks, covers[level])
            if found is None:
                none.append(seat)
            else:
                gifts.append(found)
        return RoadsResult(tuple(gifts), tuple(none))

    def _stand(
        self,
        catalog: Catalog,
        map_state: MapState,
        due: tuple[int, int],
        walks: Mapping[int, AbstractSet[Tile]],
        cover: CoverIndex,
    ) -> SeatGift | None:
        seat, owed = due
        town = map_state.player_towns[seat]
        walk = walks.get(town.level, frozenset())
        start = visit_tile(town, walk)
        if start is None:
            return None
        plan = self._ctx.get(SeatPlan, SeatPlan())
        reward = teach_pay(random.Random(self.seed ^ GIFT_SALT ^ seat), owed)
        marker = catalog.seat_gift()

        def made(tile: Tile) -> PlacedObject:
            return PlacedObject.at(
                marker, tile, level=town.level, purpose=Purpose.SPECIAL, payload=Gift(reward, seat)
            )

        tile = gift_tile(
            map_state.roads.get(town.level, {}).keys() & walk,
            start,
            lambda t: plan.seat_at(town.level, t[0], t[1]) == seat,
            lambda t: cover.accepts(made(t)),
        )
        if tile is None:
            return None
        gift = made(tile)
        cover.add(gift)
        map_state.add_objs([gift])
        return SeatGift(seat, town.level, tile, hero_power(catalog, reward))
