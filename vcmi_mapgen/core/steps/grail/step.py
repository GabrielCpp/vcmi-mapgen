"""GrailStep: names the tile the grail lies under."""

from __future__ import annotations

from typing import final, override

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.pipeline import PipelineStep, ProviderRegistry
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.promise import player_maps
from vcmi_mapgen.core.steps.grail.result import GrailResult
from vcmi_mapgen.core.steps.grail.site import grail_site


@final
class GrailStep(PipelineStep):
    """Last of all, name the tile the grail lies under, so the game does not draw one at
    random. The tile is the free land tile every seat reaches with the smallest gap in
    hero-days between the first seat and the last, guards on the way counted.

    Config:
        priors     The corpus priors; the step reads the toll of each guard level.

    Produces: appends the grail marker to ``map_state.objs``, and provides ``GrailResult``,
    the marker and each seat's days to it.
    """

    def __init__(self, priors: Priors) -> None:
        self.priors: Priors = priors
        self._ctx: ProviderRegistry = ProviderRegistry()

    @override
    def inject(self, ctx: ProviderRegistry) -> None:
        self._ctx = ctx

    @override
    def run(self, catalog: Catalog, map_state: MapState) -> None:
        maps = player_maps(catalog, map_state, self.priors.effort.toll)
        site = grail_site(catalog.grail(), map_state, maps)
        if site is not None:
            map_state.add_objs([site.obj])
        self._ctx.provide(GrailResult(site))
