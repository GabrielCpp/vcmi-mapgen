"""GameplayStep: the player-zone pick, the sea objects, then every gameplay object placed
against the vegetated field, in order: gate pairs, player towns, shipyards, each player
town's own sawmill and ore pit, the accent landmarks, the promised mines, then one map-wide
pass over the neutral towns with their own sawmill and ore pit, mines, dwellings, banks and
visitables. The pass holds each family at the corpus rate per tile, and
the objects already standing count inside it. A town may cover the zone's entrance bands and
spill onto vegetation beyond it. Every player town is protected from then on, so no later
object guards its entrance or walls in its start, and no guard stands on its way out of
its home zone."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import final, override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.guard_draw import GuardDraw
from vcmi_mapgen.core.placement.guards import inflate_gap
from vcmi_mapgen.core.placement.keep_out import KeepOutRule
from vcmi_mapgen.core.placement.site import (
    HOME_FOOTING,
    LevelField,
    PlacedZone,
    SiteIndex,
    SiteZone,
    ZoneSite,
)
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.placement.start_room import StartRoomRule, Walk
from vcmi_mapgen.core.placement.ways import WayRule, home_ways
from vcmi_mapgen.core.planning import zone_plan as ZPL
from vcmi_mapgen.core.planning.conditions import read_conditions
from vcmi_mapgen.core.planning.content import ContentPlan
from vcmi_mapgen.core.planning.pricing import effort_with
from vcmi_mapgen.core.planning.rooms import Room
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.contest import enemy_pairs, gold_mines
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.families import Families, unguarded
from vcmi_mapgen.core.reading.homes import town_homes
from vcmi_mapgen.core.reading.mines import BASIC_MINE_RES, MapMeasure, land_area
from vcmi_mapgen.core.reading.paint import Accent
from vcmi_mapgen.core.reading.promise import (
    player_maps,
    promise_from,
    promise_ways,
)
from vcmi_mapgen.core.reading.repeats import level_land
from vcmi_mapgen.core.reading.routes import Spot, route_map
from vcmi_mapgen.core.reading.supply import entrance, supply_gaps
from vcmi_mapgen.core.steps.doors.result import DoorGuards
from vcmi_mapgen.core.steps.gameplay.allocate import (
    Guarding,
    Kept,
    Pricer,
    drawn_guard,
    keep_promise,
    promised_guard,
    site_variants,
)
from vcmi_mapgen.core.steps.gameplay.economy import assign_prisons, tie_dwellings
from vcmi_mapgen.core.steps.gameplay.exclusion import SpacingRule
from vcmi_mapgen.core.steps.gameplay.gate_pairs import GatePlan, place_gate_pairs
from vcmi_mapgen.core.steps.gameplay.gold import GoldSpot
from vcmi_mapgen.core.steps.gameplay.home_rooms import HomeRooms, stand_home_rooms, waiting_walls
from vcmi_mapgen.core.steps.gameplay.homes import player_towns
from vcmi_mapgen.core.steps.gameplay.landmark import (
    LANDMARK_FLOOR,
    dragon_order,
    is_bare,
    place_bare,
    place_dragon,
    place_landmarks,
)
from vcmi_mapgen.core.steps.gameplay.pick import Picker
from vcmi_mapgen.core.steps.gameplay.placer import Demand, Placement
from vcmi_mapgen.core.steps.gameplay.quota import CORPUS_ABUNDANCE, Abundance
from vcmi_mapgen.core.steps.gameplay.result import (
    GameplayResult,
    GateResult,
    PromisedWays,
    Shortfall,
    SlotRanking,
    TownsIndex,
)
from vcmi_mapgen.core.steps.gameplay.sea_links import SeaLinks, sea_way
from vcmi_mapgen.core.steps.gameplay.shipyards import Link, Shore, place_link, place_shipyards
from vcmi_mapgen.core.steps.gameplay.supply import HomeLands, stand_pairs
from vcmi_mapgen.core.steps.terrain_gen.result import Accents, PlaceMap, Segmentation
from vcmi_mapgen.core.steps.vegetation.result import LootZones, VegetationResult

NO_TILES: frozenset[Tile] = frozenset()
PLACER_SALT = 0x61A7
PROMISE_SALT = 0x9B0D
PRISON_SALT = 0x51C3
TOWN_MIN_AREA = 150


def _sites(indexes: dict[int, SiteIndex], loot: LootZones) -> list[ZoneSite]:
    return [
        s
        for level, idx in sorted(indexes.items())
        for zid, s in sorted(idx.sites.items())
        if zid not in loot.on(level)
    ]


def _town_hosts(sites: Sequence[ZoneSite]) -> list[ZoneSite]:
    free = [s for s in sites if s.town_center is None and len(s.zone.ts) >= TOWN_MIN_AREA]
    shared = [s for s in sites if s.town_center is not None and len(s.zone.ts) >= 4 * TOWN_MIN_AREA]
    return [
        *sorted(free, key=lambda s: -len(s.zone.ts)),
        *sorted(shared, key=lambda s: -len(s.zone.ts)),
    ]


def _town_order(site: ZoneSite, ident: Identity) -> list[Tile]:
    if site.town_center is None:
        return site.centroid_order(ident)
    cx, cy = site.town_center
    return sorted(site.ts, key=lambda t: (-((t[0] - cx) ** 2 + (t[1] - cy) ** 2), t))


@final
class GameplayStep(PipelineStep):
    """Place every gameplay object once vegetation has grown.

    Config:
        priors      The corpus priors; the step reads the gameplay statistics and the gate
                    estimator.
        seed        RNG seed.
        players     Number of player zones to designate (0 = neutral map).
        subterrain  Whether a second underground level is active.
        abundance   How rich the map is: the multiplier on the corpus count of gameplay
                    objects, on its spread between maps, and the spread of each zone's
                    share.

    inject(ctx): ``ZonePlan`` (each zone's plan, the player zones and the sea objects),
    ``VegetationResult`` (each zone's open and walkable tiles), ``Segmentation`` (the surface
    zones), and the ``ContentPlan`` when present: a planned home's town may lay its overlay
    outside the zone. The ``Accents`` when present: each accent patch of ``LANDMARK_FLOOR``
    tiles or more takes a landmark right after the towns, and the map-wide pass counts it.
    The patch the homes reach last takes a dragon dwelling behind a level-7 guard instead.
    The ``LootZones`` when present: no object stands in a zone chosen to be sealed.
    The ``DoorGuards`` when present: their enemy pairs set the contest each gold mine stands
    in. Without them every pair of players is enemies.
    The ``PlaceMap`` when present: its planned gates go first, each in its planned zones.
    The step publishes the player zones the zone plan picked, then commits the sea objects
    the zone plan drew. Gates stay off each player town's kept room.
    A player town that finds no spot in its zone moves to the largest zone with room for it.
    From then on no object closes the tiles each player town walks out of its home zone to
    each zone around it, and ``PromisedWays`` carries them on.

    A player apart from a rival by land gets a shipyard whose sea lands on that rival's land,
    right after the shipyards of the zone plan, and the step warns when none fits. From then
    on no object closes the land tiles of its way to the rival town.

    Every town owns a sawmill and an ore pit within ``NEAR`` tiles, stood right after the
    towns and before any other mine near them, and the step warns about a town left short.

    No gold mine stands within ``FAR_FLOOR`` hero-days of a home, and each stands on land
    the first player to reach it holds by at most ``CONTEST`` days over its nearest enemy.
    The step warns about each gold mine the final map breaks either rule for.

    Each player should reach a mine of each basic resource within ``PROMISE_DAYS``
    hero-days, and the step warns when one does not: the promised mines stand before the
    map-wide pass, and a repair pass after it adds any mine a player lost. The pass spreads
    each family evenly between the players band by band, and the abundance's density
    multiplies its corpus rate. From the promised mines on, no object closes a player's way
    to its nearest mine of each resource.

    Produces: lifts the trees its objects took the place of off ``map_state.objs`` and
    appends the objects, sets ``map_state.gate_blk`` and
    ``map_state.player_towns``. Into ctx: ``TownsIndex``, ``GateResult``, ``GameplayResult``
    and ``PromisedWays``.
    """

    def __init__(
        self,
        priors: Priors,
        seed: int = 3,
        players: int = 0,
        subterrain: bool = False,
        abundance: Abundance = CORPUS_ABUNDANCE,
    ) -> None:
        self.priors = priors
        self.seed = seed
        self.players = players
        self.subterrain = subterrain
        self.abundance = abundance
        self.objs: list[PlacedObject] = []
        self._log: list[str] = []
        self._short = Shortfall({}, {})
        self._ranking: tuple[SlotRanking, ...] = ()
        self._ctx = ProviderRegistry()
        self._plan = ZPL.ZonePlan({}, ())
        self._veg = VegetationResult()
        self._grids: dict[int, list[list[Terrain]]] = {}
        self._segmentation = Segmentation({}, {})
        self._player_zids: list[tuple[int, int]] = []
        self._starts: dict[int, StartRoomRule] = {}
        self._homes: dict[tuple[int, int], PlacedObject] = {}
        self._moved: list[PlacedObject] = []
        self._ways: dict[int, WayRule] = {}
        self._spacing: dict[int, SpacingRule] = {}
        self._content = ContentPlan()
        self._accents = Accents()
        self._loot = LootZones()
        self._guarding: Guarding = promised_guard
        self._sea_ways: dict[int, frozenset[Tile]] = {}
        self._home_ways: dict[int, frozenset[Tile]] = {}
        self._doors: DoorGuards | None = None
        self._places = PlaceMap({})

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx
        self._plan = ctx.require(ZPL.ZonePlan)
        self._veg = ctx.require(VegetationResult)
        self._segmentation = ctx.require(Segmentation)
        self._content = ctx.get(ContentPlan, ContentPlan())
        self._accents = ctx.get(Accents, Accents())
        self._loot = ctx.get(LootZones, LootZones())
        self._doors = ctx.get(DoorGuards)
        self._places = ctx.get(PlaceMap, PlaceMap({}))

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        self._grids = map_state.terrain
        self._guarding = drawn_guard(
            GuardDraw(self.priors.families, len(self.priors.effort.toll) - 1),
            random.Random(self.seed ^ PROMISE_SALT),
        )
        self._pick_player_zones()
        for _level, pl in sorted(self._plan.levels.items()):
            map_state.add_objs(list(pl.sea))
        indexes = {
            level: self._index(catalog, level, map_state) for level in sorted(self._plan.levels)
        }
        gates = self._place_gates(catalog, indexes, map_state)
        homes = self._place_homes(catalog, indexes)
        self._keep_home_ways(indexes, map_state)
        if 0 in indexes:
            self._place_shipyards(indexes[0], map_state, catalog)
            self._link_starts(catalog, indexes, map_state)
        sites = _sites(indexes, self._loot)
        towns = [o for s in sites for o in s.objs if o.purpose == Purpose.TOWN]
        _ = stand_pairs(sites, site_variants(catalog), towns, self._guarding, homes)
        self._place_landmarks(catalog, indexes, map_state)
        first = self._keep_promise(catalog, indexes, map_state)
        for line in first.warnings:
            print(f"  WARNING: mine promise: {line}")
        print(f"  rare cover: {', '.join(f'{r} {n}' for r, n in first.cover)}")
        if 0 in indexes:
            indexes[0].lf.avoid = NO_TILES
        self._place_all(catalog, indexes, map_state)
        self._place_bare(indexes, map_state)
        for line in self._keep_promise(catalog, indexes, map_state).warnings:
            print(f"  WARNING: mine promise repair: {line}")
        self._finish(catalog, indexes, map_state)
        for line in supply_gaps(catalog, map_state.objs):
            print(f"  WARNING: town supply: {line}")
        maps = player_maps(catalog, map_state, self.priors.effort.toll)
        enemies = self._enemies(len(maps))
        for gold in gold_mines(catalog, map_state.objs, maps, enemies):
            for line in gold.misses(bool(enemies)):
                print(f"  WARNING: gold: {line}")
        self._read_promise(catalog, map_state, maps)
        self._ctx.provide(gates)

    def _enemies(self, players: int) -> tuple[tuple[int, int], ...]:
        if self._doors is None:
            return tuple(enemy_pairs(players))
        return self._doors.enemies

    def _gold_rule(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> Callable[[Spot], bool]:
        maps: list[EffortMap] = []
        spot: list[GoldSpot] = []

        def admits(at: Spot) -> bool:
            if not spot:
                view = self._view(indexes, map_state)
                maps.extend(player_maps(catalog, view, self.priors.effort.toll))
                spot.append(GoldSpot.of(self._enemies(len(maps)), self.priors.effort.toll))
            if not maps:
                return True
            return spot[0].admits([None if (e := em.visit(at)) is None else e.total for em in maps])

        return admits

    def _read_promise(
        self, catalog: Catalog, map_state: MapState, maps: Sequence[EffortMap]
    ) -> None:
        for line in promise_from(catalog, map_state.objs, maps, BASIC_MINE_RES).broken():
            print(f"  WARNING: mine promise broken: {line}")
        ways = promise_ways(catalog, map_state.objs, maps, BASIC_MINE_RES)
        sea, home = self._sea_ways, self._home_ways
        kept = {
            lv: ways.get(lv, NO_TILES) | sea.get(lv, NO_TILES) | home.get(lv, NO_TILES)
            for lv in {*ways, *sea, *home}
        }
        self._ctx.provide(PromisedWays(kept))

    def _place_landmarks(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> None:
        dragon = self._place_dragon(catalog, indexes, map_state)
        gold = self._gold_rule(catalog, indexes, map_state)
        for level, idx in sorted(indexes.items()):
            patches = self._accents.levels.get(level, ())
            skip = dragon[1] if dragon is not None and dragon[0] == level else None
            for _zid, site in sorted(idx.sites.items()):
                _ = place_landmarks(site, patches, self.seed, skip, gold)

    def _place_bare(self, indexes: dict[int, SiteIndex], map_state: MapState) -> None:
        for level, idx in sorted(indexes.items()):
            for _zid, site in sorted(idx.sites.items()):
                objs = [*map_state.objs, *(o for s in idx.sites.values() for o in s.objs)]
                if is_bare(site, objs):
                    _ = place_bare(site, map_state.terrain[level], self.seed)

    def _place_all(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> None:
        sites = _sites(indexes, self._loot)
        homes = self._view(indexes, map_state).player_towns
        measure = MapMeasure(land_area(map_state), len(homes))
        enemies = self._enemies(len(homes))
        conditions = read_conditions(map_state, self._plan)
        self._ctx.provide(conditions)
        demand = Demand(
            measure,
            self.priors.mines,
            self.priors.towns,
            self.abundance,
            enemies,
            self.priors.families,
            self.priors.spacing,
            level_land(map_state),
            conditions,
        )
        rng = random.Random(self.seed ^ PLACER_SALT)
        toll = self.priors.effort.toll
        families = Families.of(catalog)

        def price() -> list[EffortMap]:
            view = self._view(indexes, map_state)
            objs = [o for o in view.objs if families.family(catalog, o) is not None]
            return player_maps(catalog, unguarded(catalog, view, objs), toll)

        placement = Placement(
            catalog,
            sites,
            self.priors.effort,
            demand,
            rng,
            spacing_rules=tuple(self._spacing[lv] for lv in sorted(self._spacing)),
        )
        sea = [o for _level, pl in sorted(self._plan.levels.items()) for o in pl.sea]
        plan = placement.plan(homes, sea, price())
        has_water = any(Terrain.WATER in row for grid in self._grids.values() for row in grid)
        picker = Picker(catalog, rng, has_water, self.subterrain)
        variants = site_variants(catalog)
        short, self._ranking = placement.place(
            plan,
            picker,
            price,
            lambda new: stand_pairs(sites, variants, new, self._guarding, HomeLands(self._lands())),
        )
        self._log += [f"WARNING: gameplay shortfall: {line}" for line in short.lines()]
        self._short = short

    def _keep_promise(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> Kept:
        sites = _sites(indexes, self._loot)
        kept = keep_promise(
            sites,
            site_variants(catalog),
            lambda: self._survey(catalog, indexes, map_state),
            self._guarding,
        )
        if kept.stood:
            _ = self._survey(catalog, indexes, map_state)
        return kept

    def _survey(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> tuple[Pricer, dict[str, tuple[int | None, ...]]]:
        view = self._view(indexes, map_state)
        maps = player_maps(catalog, view, self.priors.effort.toll)
        for level, tiles in promise_ways(catalog, view.objs, maps, BASIC_MINE_RES).items():
            if level in self._ways:
                self._ways[level].keep(tiles)
        have = promise_from(catalog, view.objs, maps, BASIC_MINE_RES)
        return Pricer(maps), {r: tuple(d[r] for d in have.days) for r in BASIC_MINE_RES}

    def _view(self, indexes: dict[int, SiteIndex], map_state: MapState) -> MapState:
        objs = [o for idx in indexes.values() for site in idx.sites.values() for o in site.objs]
        towns: dict[tuple[int, int], list[PlacedObject]] = {}
        for level, idx in sorted(indexes.items()):
            for zid, site in sorted(idx.sites.items()):
                zone_towns = [o for o in site.objs if o.purpose == Purpose.TOWN]
                if zone_towns:
                    towns[level, zid] = zone_towns
        return MapState(
            size=map_state.size,
            terrain=map_state.terrain,
            gate_blk=map_state.gate_blk,
            objs=[*map_state.objs, *objs],
            player_towns=self._player_towns(towns),
        )

    def _lands(self) -> dict[tuple[int, int], int]:
        return {
            (level, zid): land
            for level, lp in self._places.levels.items()
            for zid, land in lp.territories.zones.items()
        }

    def _pick_player_zones(self) -> None:
        self._player_zids = list(self._plan.player_zids)
        self._ctx.provide(TownsIndex(player_zids=self._player_zids))

    def _place_gates(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> GateResult:
        self._hold(indexes, lambda zone: zone.rooms)
        gates = GateResult()
        if self.subterrain and 0 in indexes and 1 in indexes:
            pair = (indexes[0], indexes[1])
            seated = any(level == 1 for level, _ in self._content.homes)
            plan = GatePlan(self.priors.gates, self._places.gates, seated)
            gates = place_gate_pairs(catalog, pair, plan, map_state.size, self.seed)
        map_state.gate_blk = gates.gate_blk
        return gates

    def _hold(
        self, indexes: Mapping[int, SiteIndex], rooms: Callable[[ZPL.PlanZone], Iterable[Room]]
    ) -> None:
        """Keep every object off the landings and off the ``rooms`` of each zone, and off
        nothing else."""
        for level, idx in indexes.items():
            held = self._landings() if level == 0 else set[Tile]()
            zones = self._plan.levels[level].zones.values()
            idx.lf.avoid = held.union(*(r.cells for zone in zones for r in rooms(zone)))

    def _place_homes(self, catalog: Catalog, indexes: dict[int, SiteIndex]) -> HomeLands:
        self._hold(indexes, lambda zone: [k.room for k in zone.kept])
        self._place_player_towns(catalog, indexes)
        stood = stand_home_rooms(self._home_rooms(indexes), self._guarding)
        self._hold(indexes, lambda _zone: ())
        self._move_player_towns(catalog, indexes)
        return HomeLands(self._lands(), stood)

    def _place_player_towns(self, catalog: Catalog, indexes: dict[int, SiteIndex]) -> None:
        self._homes, self._moved = {}, []
        for level, zid in sorted(self._player_zids):
            idx = indexes.get(level)
            site = idx.sites.get(zid) if idx is not None else None
            if site is None:
                continue
            ident = catalog.random_town()
            footing = HOME_FOOTING if (level, zid) in self._content.homes else None
            zone = self._plan.levels[level].zones[zid]
            kept = zone.town.anchor
            site.waiting = waiting_walls(zone.kept)
            town = site.stand(Purpose.TOWN, ident, kept, HOME_FOOTING) if kept else None
            if town is None:
                town = site.place(Purpose.TOWN, ident, site.centroid_order(ident), footing)
            if town is None:
                print(f"  WARNING: player zone {zid} (level {level}) could not fit its town")
            else:
                self._homes[level, zid] = town
                self._starts[level].protect(town)

    def _home_rooms(self, indexes: Mapping[int, SiteIndex]) -> HomeRooms:
        return {
            (level, entrance(town)): (
                indexes[level].sites[zid],
                self._plan.levels[level].zones[zid].kept,
            )
            for (level, zid), town in self._homes.items()
        }

    def _move_player_towns(self, catalog: Catalog, indexes: dict[int, SiteIndex]) -> None:
        sites = _sites(indexes, self._loot)
        need = self.players - sum(1 for s in sites if s.town_center is not None)
        ident = catalog.random_town()
        for site in _town_hosts(sites):
            if need <= 0:
                return
            town = site.place(Purpose.TOWN, ident, _town_order(site, ident))
            if town is not None:
                self._moved.append(town)
                self._starts[site.lf.level].protect(town)
                need -= 1
                print(f"  player town moved to zone {site.zid} (level {site.lf.level})")
        if need > 0:
            print(f"  WARNING: {need} player town(s) found no zone with room")

    def _keep_home_ways(self, indexes: dict[int, SiteIndex], map_state: MapState) -> None:
        for level, idx in sorted(indexes.items()):
            walk = Walk(map_state, level, idx.lf.covers)
            tiles: set[Tile] = set()
            for site in _sites({level: idx}, self._loot):
                for town in site.objs:
                    start = FP.footprint_cells(town.footprint, town.x, town.y)[2]
                    if town.purpose == Purpose.TOWN and start is not None:
                        tiles |= home_ways(start, idx.zone_of, walk.passable, walk.threatened)
            self._ways[level].keep(tiles)
            self._home_ways[level] = frozenset(tiles)

    def _place_dragon(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> tuple[int, Accent] | None:
        if not any(p.size >= LANDMARK_FLOOR for ps in self._accents.levels.values() for p in ps):
            return None
        view = self._view(indexes, map_state)
        em = effort_with(catalog, view, self.priors.effort.toll)
        sites = {(lv, z): s for lv, idx in indexes.items() for z, s in idx.sites.items()}
        return place_dragon(sites, dragon_order(self._accents.levels, em.at), self.seed)

    def _landings(self) -> set[Tile]:
        planned = self._plan.levels[0].landings
        landing: set[Tile] = set()
        inflate_gap(landing, planned.blk | planned.appr)
        return landing

    def _index(
        self,
        catalog: Catalog,
        level: int,
        map_state: MapState,
    ) -> SiteIndex:
        self._starts[level] = StartRoomRule(map_state, level)
        self._ways[level] = WayRule()
        self._spacing[level] = SpacingRule(catalog, level)
        lf = LevelField.build(
            level,
            self._grids[level],
            [o for o in map_state.objs if o.level == level],
            rules=(
                self._starts[level],
                self._ways[level],
                KeepOutRule(self._loot_tiles(level)),
                self._spacing[level],
            ),
        )
        idx = SiteIndex(lf)
        stacks = Stacks.of(self.priors, self.seed)
        vegetated = self._veg.zones[level]
        for zid, zone in sorted(self._plan.levels[level].zones.items()):
            v = vegetated[zid]
            st = self.priors.gameplay[level][zone.terrain]
            site = SiteZone(
                zone.terrain, st, zone.ts, zone.ent_bands, zone.prot, v.open_set, v.passable
            )
            idx.sites[zid] = ZoneSite(catalog, zid, site, lf, self.seed)
            idx.sites[zid].stacks = stacks
            idx.zone_of.update(dict.fromkeys(zone.ts, zid))
        return idx

    def _loot_tiles(self, level: int) -> frozenset[Tile]:
        zones = self._plan.levels[level].zones
        return frozenset[Tile]().union(*(zones[zid].ts for zid in self._loot.on(level)))

    def _shore(self, idx: SiteIndex, map_state: MapState) -> Shore:
        objs = [o for o in map_state.objs if o.level == 0 and o.purpose]
        objs += [o for site in idx.sites.values() for o in site.objs]
        return Shore(self._grids[0], self._segmentation.zones[0], objs)

    def _place_shipyards(self, idx: SiteIndex, map_state: MapState, catalog: Catalog) -> None:
        avoid, idx.lf.avoid = idx.lf.avoid, NO_TILES
        n = place_shipyards(idx, self._shore(idx, map_state), self.seed, catalog)
        idx.lf.avoid = avoid
        print(f"  L0 seaport guarantee: {n} shipyard(s) added")

    def _link_starts(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> None:
        idx = indexes[0]
        links = self._sea_links(catalog, indexes, map_state)
        for a, b in links.unlinked():
            if links.joined(a, b) or links.linked(a, b):
                continue
            if self._link(catalog, idx, map_state, links, (a, b)) is None:
                print(f"  WARNING: player {a} has no shipyard that sails to player {b}")
                continue
            links = self._sea_links(catalog, indexes, map_state)
        self._keep_sea_ways(catalog, indexes, map_state, links)

    def _sea_links(
        self, catalog: Catalog, indexes: dict[int, SiteIndex], map_state: MapState
    ) -> SeaLinks:
        view = self._view(indexes, map_state)
        return SeaLinks(route_map(catalog, view), town_homes(view))

    def _link(
        self,
        catalog: Catalog,
        idx: SiteIndex,
        map_state: MapState,
        links: SeaLinks,
        pair: tuple[int, int],
    ) -> PlacedObject | None:
        a, b = pair
        avoid, idx.lf.avoid = idx.lf.avoid, NO_TILES
        placed = None
        for ceiling in (0, None):
            home = links.land(a, ceiling)
            tiles = {(s.x, s.y) for s in home if s.level == 0}
            shore = self._shore(idx, map_state)
            placed = place_link(idx, shore, self.seed, catalog, Link(tiles, links.fit(b, home)))
            if placed is not None:
                break
        idx.lf.avoid = avoid
        return placed

    def _keep_sea_ways(
        self,
        catalog: Catalog,
        indexes: dict[int, SiteIndex],
        map_state: MapState,
        links: SeaLinks,
    ) -> None:
        apart = links.apart()
        if not apart:
            return
        view = self._view(indexes, map_state)
        maps = player_maps(catalog, view, self.priors.effort.toll)
        route = links.route
        ways: dict[int, set[Tile]] = {}
        for a, b in apart:
            for s in sea_way(maps[a], links.homes[b]):
                if not route.water[s.level][s.y][s.x]:
                    ways.setdefault(s.level, set()).add((s.x, s.y))
        for level, tiles in ways.items():
            if level in self._ways:
                self._ways[level].keep(tiles)
        self._sea_ways = {level: frozenset(tiles) for level, tiles in ways.items()}

    def _finish(
        self,
        catalog: Catalog,
        indexes: dict[int, SiteIndex],
        map_state: MapState,
    ) -> None:
        towns: dict[tuple[int, int], list[PlacedObject]] = {}
        zones: dict[int, dict[int, PlacedZone]] = {}
        landings: dict[int, ZPL.Landings] = {}
        town_of_zone: dict[int, dict[int, PlacedObject]] = {}
        for level, idx in sorted(indexes.items()):
            zones[level] = {}
            town_of_zone[level] = {}
            for zid, site in sorted(idx.sites.items()):
                zones[level][zid] = site.placed()
                self.objs.extend(site.objs)
                zone_towns = [o for o in site.objs if o.purpose == Purpose.TOWN]
                if zone_towns:
                    town_of_zone[level][zid] = zone_towns[0]
                    towns[level, zid] = zone_towns
            blk, appr = ZPL.seaport_cells(
                catalog,
                [o for o in [*map_state.objs, *self.objs] if o.level == level],
            )
            landings[level] = ZPL.Landings(frozenset(blk), frozenset(appr))
        lifted = {
            id(t) for idx in indexes.values() for site in idx.sites.values() for t in site.lifted
        }
        self.objs = [o for o in self.objs if id(o) not in lifted]
        map_state.lift(o for o in map_state.objs if id(o) in lifted)
        map_state.add_objs(self.objs)
        map_state.player_towns = self._player_towns(towns)
        tie_dwellings(catalog, map_state, self.priors.effort.toll)
        dropped = {
            id(o)
            for o in assign_prisons(catalog, map_state, random.Random(self.seed ^ PRISON_SALT))
        }
        if dropped:
            self.objs = [o for o in self.objs if id(o) not in dropped]
        self._ctx.provide(
            GameplayResult(
                zones, landings, town_of_zone, tuple(self._log), self._short, self._ranking
            )
        )

    def _player_towns(self, towns: dict[tuple[int, int], list[PlacedObject]]) -> list[PlacedObject]:
        return player_towns(self._homes, self._player_zids, self._moved, towns, self.players)
