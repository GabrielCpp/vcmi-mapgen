"""VegetationStep — place terrain-matched decorative vegetation per zone."""

from __future__ import annotations

import random
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from typing import override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.components import open_islands
from vcmi_mapgen.core.grid.reach import HERO_STEPS, reach
from vcmi_mapgen.core.model import MapState, PlacedObject, Tile, Zone
from vcmi_mapgen.core.model.map_state import index_of
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.intensity import stoch_round
from vcmi_mapgen.core.placement.water import ISLAND_MIN_AREA
from vcmi_mapgen.core.planning import zone_plan as ZPL
from vcmi_mapgen.core.planning.content import ContentPlan, ContentPlanner, HopContent
from vcmi_mapgen.core.planning.loot_zones import choose_loot_zones, draw_loot_zones
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.mines import land_area
from vcmi_mapgen.core.steps.terrain_gen.result import PlaceMap, Segmentation, TerrainGrids
from vcmi_mapgen.core.steps.vegetation.border_plan import BorderPlan, seal_borders
from vcmi_mapgen.core.steps.vegetation.grow import (
    GrowLevel,
    ground_patches,
    grow_level,
    vegetation_models,
)
from vcmi_mapgen.core.steps.vegetation.ponds import PondLevel, place_interior_ponds
from vcmi_mapgen.core.steps.vegetation.result import LootZones, VegetatedZone, VegetationResult
from vcmi_mapgen.core.steps.vegetation.sampler import Sampler

NO_TILES: frozenset[Tile] = frozenset()


def _land(zones: Mapping[int, Zone]) -> set[Tile]:
    return {t for z in zones.values() if not z.terrain_type.is_barrier for t in z.tiles_set}


def _unvisited(land: set[Tile], landings: AbstractSet[Tile]) -> set[Tile]:
    """The land pieces too small for a seaport that hold no landing, which no hero reaches."""
    return {
        t
        for piece in open_islands(land, set(), landings, HERO_STEPS)
        if len(piece) < ISLAND_MIN_AREA
        for t in piece
    }


def _check_islands(map_state: MapState, level: int, pl: ZPL.PlanLevel, land: set[Tile]) -> None:
    anchors: set[Tile] = set(pl.landings.blk | pl.landings.appr)
    land = land - _unvisited(land, anchors)
    for zone in pl.zones.values():
        anchors |= zone.prot
    blocking = {
        (cx, cy)
        for o in map_state.objs
        if o.level == level
        for cx, cy, blk in FP.anchored_cells(o.footprint, o.x, o.y)
        if blk
    }
    stranded = {
        t
        for zone in pl.zones.values()
        for t in zone.ts - reach(set(zone.ts), zone.prot & zone.ts, HERO_STEPS)
    }
    unreached = stranded | {
        t for island in open_islands(land - stranded, set(), anchors, HERO_STEPS) for t in island
    }
    islands = open_islands(land - unreached, blocking, anchors, HERO_STEPS)
    if islands:
        first = min(min(c) for c in islands)
        raise ValueError(
            f"VegetationStep: L{level} has {len(islands)} walled-off pocket(s) at {first}"
        )


def _taken(
    map_state: MapState, level: int, pl: ZPL.PlanLevel, doors: frozenset[Tile]
) -> frozenset[Tile]:
    sea = frozenset(t for lvl, t in index_of(list(pl.sea)) if lvl == level)
    return map_state.taken_tiles(level) | sea | doors


def _doors(places: PlaceMap, level: int) -> frozenset[Tile]:
    lp = places.levels.get(level)
    return frozenset(t for d in lp.territories.doors for t in d.tiles) if lp else NO_TILES


def _gates(catalog: Catalog, places: PlaceMap) -> tuple[frozenset[Tile], frozenset[Tile]]:
    """The room each planned gate keeps free of trees on both levels, and the approach
    tiles alone, kept on the web."""
    if not places.gates:
        return NO_TILES, NO_TILES
    fp = catalog.subterranean_gate().footprint
    room = FP.room_offsets(fp)
    held: set[Tile] = set()
    approaches: set[Tile] = set()
    for g in places.gates:
        (ax, ay), approach = g.tiles[0], FP.footprint_cells(fp, *g.tiles[0])[2]
        held.update((ax + dx, ay + dy) for dx, dy in room)
        if approach is not None:
            approaches.add(approach)
    return frozenset(held), frozenset(approaches)


def _depths(places: PlaceMap, level: int) -> Mapping[tuple[int, int], int]:
    lp = places.levels.get(level)
    return lp.depths if lp else {}


def _kept(
    catalog: Catalog, places: PlaceMap, level: int, tunnel: frozenset[Tile]
) -> frozenset[Tile]:
    """The tiles the map keeps open on ``level`` that the passages do not name: the doors, the
    gate rooms and approaches, and the tunnel cells on the lower level."""
    gates = _gates(catalog, places)
    return _doors(places, level) | gates[0] | gates[1] | (tunnel if level == 1 else NO_TILES)


def _sealed(zone: VegetatedZone, mine: frozenset[Tile]) -> VegetatedZone:
    return VegetatedZone(zone.open_set - mine, zone.passable - mine)


def _loot_zones(
    map_state: MapState, plan: ZPL.ZonePlan, priors: Priors, players: int, seed: int
) -> LootZones:
    homes = {lvl: {zid for lv, zid in plan.player_zids if lv == lvl} for lvl in plan.levels}
    candidates = {
        lvl: choose_loot_zones(
            {zid: z.ts for zid, z in pl.zones.items()},
            FP.blocking_cells([o for o in [*pl.sea, *map_state.objs] if o.level == lvl]),
            map_state.terrain.get(lvl, ()),
            homes[lvl],
        )
        for lvl, pl in plan.levels.items()
    }
    rng = random.Random(seed ^ 0x6A7E)
    land = land_area(map_state)
    gates = stoch_round(rng, priors.keymasters.expected(land, players))
    pairs = stoch_round(rng, priors.portals.expected(land, players))
    return LootZones(*draw_loot_zones(candidates, gates, pairs, rng), candidates)


def _patches(
    catalog: Catalog, map_state: MapState, plan: ZPL.ZonePlan
) -> dict[int, dict[int, dict[str, frozenset[Tile]]]]:
    return {
        level: ground_patches(catalog, pl, map_state.terrain.get(level, ()))
        for level, pl in plan.levels.items()
    }


class VegetationStep(PipelineStep):
    """Corpus-fitted vegetation, per zone, grown by the configured sampler.

    Config:
        priors   The corpus priors; the step reads the vegetation and gameplay statistics.
        sampler  The algorithm that grows each zone's vegetation.
        seed     RNG seed.
        players  Number of player zones whose town spot stays clear of trees.
        content  The planner that reads each place's content intent off the place map.

    inject(ctx): ``TerrainGrids`` (the tunnel cells), ``Segmentation`` (TerrainStep's
    zones) and ``PlaceMap`` when present. The step asks ``content`` for the ``ContentPlan``,
    then builds the ``ZonePlan`` with ``zone_plan.plan_zones`` and
    ``zone_plan.plan_player_zones``, the plan's homes first, before any tree grows. Each
    ``PlanZone`` supplies the web, the rim, the entrance bands and the town room kept clear
    of trees. The zone plan also holds each zone's share of the walls, which the web keeps off
    and the sampler covers.

    Produces: extends ``map_state.objs`` with this step's own new vegetation objects
    (``self.objs`` keeps just the new ones, for callers that want that distinction). Into ctx:
    the ``ContentPlan``, the ``ZonePlan``, ``VegetationResult``, which holds each zone's
    open and passable tiles, and ``LootZones``, the zones ``draw_loot_zones`` draws among
    those ``choose_loot_zones`` picks, up to the corpus count of keymaster tents and of
    monolith pairs, to be sealed once the trees stand.
    """

    def __init__(
        self,
        priors: Priors,
        sampler: Sampler,
        seed: int = 3,
        players: int = 0,
        content: ContentPlanner | None = None,
    ) -> None:
        self.priors: Priors = priors
        self.sampler: Sampler = sampler
        self.seed: int = seed
        self.players: int = players
        self.content: ContentPlanner = HopContent() if content is None else content
        self.objs: list[PlacedObject] = []
        self.log: list[str] = []
        self._ctx: ProviderRegistry = ProviderRegistry()
        self._terrain: TerrainGrids = TerrainGrids()
        self._segmentation: Segmentation = Segmentation({}, {})
        self._tunnel_protect: frozenset[Tile] = frozenset()
        self._places: PlaceMap = PlaceMap({})

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx
        self._terrain = ctx.require(TerrainGrids)
        self._segmentation = ctx.require(Segmentation)
        self._tunnel_protect = self._terrain.tunnel_protect
        self._places = ctx.get(PlaceMap, PlaceMap({}))

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        content = self.content.plan(self.priors.places, self._places.levels)
        plan = self._zone_plan(catalog, map_state, content)
        patches = _patches(catalog, map_state, plan)
        terrains = sorted({name for lp in patches.values() for zp in lp.values() for name in zp})
        models = vegetation_models(catalog, self.priors.vegetation, plan, terrains)
        gates = _gates(catalog, self._places)
        pre_taken = {
            lvl: _taken(map_state, lvl, pl, _doors(self._places, lvl) | gates[0])
            for lvl, pl in plan.levels.items()
        }
        grown = {
            level: grow_level(
                models,
                self._grow_level(map_state, level, pl, pre_taken[level], patches[level]),
                self.seed,
                self.sampler,
            )
            for level, pl in plan.levels.items()
        }
        new_objs = [o for g in grown.values() for o in g.objs]
        self.objs = new_objs
        map_state.add_objs(new_objs)
        veg: dict[int, dict[int, VegetatedZone]] = {}
        for level, pl in plan.levels.items():
            sealed = self._seal_level(catalog, map_state, level, pl, pre_taken[level])
            veg[level] = {
                zid: _sealed(v, sealed & pl.zones[zid].ts) for zid, v in grown[level].zones.items()
            }
            pond_avoid = pre_taken[level] | pl.landings.blk | pl.landings.appr
            if level == 1:
                pond_avoid |= self._tunnel_protect
            level_objs = [o for o in [*pl.sea, *map_state.objs] if o.level == level]
            ponds, veg[level] = place_interior_ponds(
                catalog,
                PondLevel(
                    level,
                    pl,
                    veg[level],
                    level_objs,
                    map_state.terrain.get(level, ()),
                    pond_avoid,
                ),
                self.seed,
            )
            if ponds:
                self.objs.extend(ponds)
                map_state.add_objs(ponds)
            _check_islands(map_state, level, pl, _land(self._segmentation.zones[level]))
        self._ctx.provide(content)
        self._ctx.provide(plan)
        self._ctx.provide(VegetationResult(log=tuple(self.log), zones=veg))
        self._ctx.provide(_loot_zones(map_state, plan, self.priors, self.players, self.seed))

    def _zone_plan(
        self, catalog: Catalog, map_state: MapState, content: ContentPlan
    ) -> ZPL.ZonePlan:
        seg = self._segmentation
        terrain = ZPL.PlanTerrain(
            seg.zones,
            seg.zone_label,
            map_state.terrain,
            {level: lp.passages for level, lp in self._places.levels.items()},
            {level: _depths(self._places, level) for level in seg.zones},
            {
                level: _kept(catalog, self._places, level, self._tunnel_protect)
                for level in seg.zones
            },
        )
        return ZPL.plan_player_zones(
            catalog,
            ZPL.plan_zones(catalog, terrain, self.priors.gameplay, self.seed),
            self._segmentation.zones,
            self._terrain.tunnel_protect,
            ZPL.HomeRequest(
                self.players,
                content.homes,
                map_state.size,
                _gates(catalog, self._places)[0],
                {level: _doors(self._places, level) for level in seg.zones},
                map_state.terrain,
            ),
        )

    def _grow_level(
        self,
        map_state: MapState,
        level: int,
        pl: ZPL.PlanLevel,
        taken: frozenset[Tile],
        patches: Mapping[int, Mapping[str, frozenset[Tile]]],
    ) -> GrowLevel:
        zones = self._segmentation.zones[level]
        centroids = {zid: z.centroid for zid, z in zones.items()}
        label = self._segmentation.zone_label[level]
        ground = map_state.terrain.get(level, ())
        return GrowLevel(level, pl, centroids, label, taken, ground, patches)

    def _seal_level(
        self,
        catalog: Catalog,
        map_state: MapState,
        level: int,
        pl: ZPL.PlanLevel,
        taken: frozenset[Tile],
    ) -> frozenset[Tile]:
        towns = frozenset[Tile]().union(*(z.walls for z in pl.zones.values()))
        land = _land(self._segmentation.zones[level]) - towns
        bands: set[Tile] = set()
        avoid: set[Tile] = set(pl.landings.blk | pl.landings.appr)
        web: set[Tile] = set(pl.landings.blk | pl.landings.appr) | _doors(self._places, level)
        web |= _gates(catalog, self._places)[1]
        avoid |= taken
        if level == 1:
            avoid |= self._tunnel_protect
        ends: set[tuple[Tile, int]] = set()
        for zone in pl.zones.values():
            bands |= zone.ent_bands
            ends |= {(t, e.other) for e in zone.entrances for t in e.band}
            web |= zone.prot
            avoid |= zone.clear
        level_objs = [o for o in [*pl.sea, *map_state.objs] if o.level == level]
        sealers, sealed = seal_borders(
            catalog,
            BorderPlan(
                land,
                self._segmentation.zones[level],
                bands,
                avoid,
                web,
                map_state.terrain.get(level, ()),
                pl.open_pairs,
                ends,
                _depths(self._places, level),
            ),
            level_objs,
            self.seed,
            level,
        )
        if not sealers:
            return NO_TILES
        self.objs.extend(sealers)
        map_state.add_objs(sealers)
        self.log.append(f"L{level} border plan: {len(sealed)} cells closed")
        return frozenset(sealed)
