"""The shapes-first territory front: the homes are planned on the bare land, the place
shapes grow from and around them, and the places group into territories."""

from vcmi_mapgen.core.priors.places import PlaceStats
from vcmi_mapgen.core.priors.territories import TerritoryStats
from vcmi_mapgen.core.steps.terrain_gen.coastline import target_gap
from vcmi_mapgen.core.steps.terrain_gen.homes import Homes, home_size, plan_homes
from vcmi_mapgen.core.steps.terrain_gen.layout import Land, home_gap
from vcmi_mapgen.core.steps.terrain_gen.model import FrontDraw, TerrainOptions
from vcmi_mapgen.core.steps.terrain_gen.place_map import label_adjacency
from vcmi_mapgen.core.steps.terrain_gen.places import (
    draw_territories,
    land_count_of,
    territory_record,
)
from vcmi_mapgen.core.steps.terrain_gen.shapes import draw_caps, grow_around
from vcmi_mapgen.core.steps.terrain_gen.streams import stream
from vcmi_mapgen.core.steps.terrain_gen.territories import home_budget, settle


class ShapesFirst:
    """Homes, then shapes, then territories: each seat gets its site and size, the other
    places grow around the homes to a corpus size mix, and the places group into as many territories
    as one corpus map near the player count and land holds."""

    def draw(
        self,
        land: Land,
        priors: tuple[PlaceStats, TerritoryStats],
        planned: int,
        seed: int,
        options: TerrainOptions,
    ) -> FrontDraw:
        stats, spread = priors
        k = options.players
        tiles = land_count_of(land)
        sizes, caps = draw_caps(stats, k, (planned, tiles), stream(seed, "places"))
        record = territory_record(spread, k, planned, seed)
        budget = home_budget(record, tiles)
        points = plan_homes(land, k, target_gap(stats), stream(seed, "homes"))
        planned_homes = [
            (p, home_size(cap, budget, tiles / k)) for p, cap in zip(points, sizes, strict=False)
        ]
        layout = grow_around(land, planned_homes, caps, stream(seed, "layout"))
        gap = home_gap([[z >= 0 for z in row] for row in layout.label], points)
        homes = Homes(tuple(range(len(points))), points, gap)
        owners: list[int | None] = [p if p < len(points) else None for p in range(layout.places)]
        grown = label_adjacency(layout.label)
        drawn = draw_territories(owners, (layout.label, grown), record, seed)
        territory, _ = settle(drawn, owners, grown)
        return FrontDraw(layout, homes, territory, owners, record, len(sizes) + len(caps))
