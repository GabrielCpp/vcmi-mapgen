"""ObeliskStep: two obelisks per player, so every seat can uncover the grail in time."""

from __future__ import annotations

from collections.abc import Sequence
from typing import final, override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.planning.finished import FinishedLevel, Kept, finished_level
from vcmi_mapgen.core.planning.zone_index import ZoneIndex
from vcmi_mapgen.core.planning.zone_plan import ZonePlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.effort import effort_map
from vcmi_mapgen.core.reading.homes import town_homes
from vcmi_mapgen.core.reading.routes import route_map
from vcmi_mapgen.core.steps.gameplay.result import GameplayResult, PromisedWays
from vcmi_mapgen.core.steps.obelisk.choose import stand_obelisks, walked
from vcmi_mapgen.core.steps.obelisk.result import ObeliskResult
from vcmi_mapgen.core.steps.obelisk.stand import Stander, free_tiles, tiles_by_level


@final
class ObeliskStep(PipelineStep):
    """Once every guard and boat stands, place two obelisks per player, outside the object
    allowance of the zones: one unguarded within a week of each home, and as many on the way
    between those. Each wears the sprite of its terrain. A map with no seat gets none.

    Config:
        priors     The corpus priors; the step reads the toll of each guard level and the
                   gameplay statistics per level.
        seed       RNG seed.

    inject(ctx): ``ZonePlan``, ``GameplayResult``, the ``ZoneIndex`` claims and the
    ``PromisedWays`` when present.

    Produces: lifts the trees the obelisks took the place of off ``map_state.objs``, appends
    the obelisks and the trees replanted around them, and provides ``ObeliskResult``.
    """

    def __init__(self, priors: Priors, seed: int = 3) -> None:
        self.priors: Priors = priors
        self.seed: int = seed
        self._ctx: ProviderRegistry = ProviderRegistry()

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        toll = self.priors.effort.toll
        homes = town_homes(map_state)
        if not homes:
            self._ctx.provide(ObeliskResult())
            return
        route, seats = walked(route_map(catalog, map_state), homes, toll)
        flat = seats[0].flat
        free = free_tiles(map_state, seats[0])
        tiles = tiles_by_level(free, seats[0])
        stander = Stander(catalog, self._levels(map_state), tiles, self.seed)

        def stand(order: Sequence[int]) -> int | None:
            door = stander.stand([flat.spot(t) for t in order])
            return None if door is None else flat.index(door)

        tours = stand_obelisks(
            seats, free, stand, lambda t: effort_map(route, [flat.spot(t)], toll)
        )
        map_state.lift(stander.lifted())
        map_state.add_objs(stander.placed())
        self._ctx.provide(ObeliskResult(tuple(stander.objs), tuple(tours)))

    def _levels(self, map_state: MapState) -> dict[int, FinishedLevel]:
        plan = self._ctx.require(ZonePlan)
        gameplay = self._ctx.require(GameplayResult)
        claims = self._ctx.get(ZoneIndex, ZoneIndex()).claims
        ways = self._ctx.get(PromisedWays, PromisedWays())
        return {
            level: finished_level(
                map_state,
                (level, planned),
                gameplay.zones.get(level, {}),
                self.priors.gameplay[level],
                Kept(ways.on(level), claims.get(level, frozenset())),
            )
            for level, planned in sorted(plan.levels.items())
        }
