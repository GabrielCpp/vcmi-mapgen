"""ObeliskStep on one open zone, with the real catalog."""

from __future__ import annotations

import pytest

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.pipeline import ProviderRegistry
from vcmi_mapgen.core.placement.site import PlacedZone
from vcmi_mapgen.core.planning.zone_plan import PlanLevel, PlanZone, ZonePlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.steps.gameplay.result import GameplayResult
from vcmi_mapgen.core.steps.obelisk.choose import PER_SEAT, PUZZLE_DAYS
from vcmi_mapgen.core.steps.obelisk.result import ObeliskResult
from vcmi_mapgen.core.steps.obelisk.step import ObeliskStep

SIZE = 48
HOMES = ((6, 6), (42, 42))


def _run(
    catalog: Catalog, priors: Priors, terrain: Terrain, homes: tuple[tuple[int, int], ...]
) -> tuple[MapState, ObeliskResult]:
    towns = [PlacedObject.at(catalog.random_town(), xy, purpose=Purpose.TOWN) for xy in homes]
    state = MapState(
        size=SIZE,
        terrain={0: [[terrain] * SIZE for _ in range(SIZE)]},
        objs=list(towns),
        player_towns=list(towns),
    )
    ts = frozenset((x, y) for x in range(SIZE) for y in range(SIZE))
    web = frozenset((x, SIZE // 2) for x in range(SIZE))
    none = frozenset[tuple[int, int]]()
    name = catalog.terrain_name(terrain)
    zone = PlanZone(name, ts, (), none, none, none)
    ctx = ProviderRegistry()
    ctx.provide(ZonePlan({0: PlanLevel({1: zone}, {})}, ()))
    ctx.provide(GameplayResult({0: {1: PlacedZone((), none, (), ts - web, ts, web)}}, {}, {}))
    step = ObeliskStep(priors, 3)
    step.inject(ctx)
    step.run(catalog, state)
    return state, ctx.require(ObeliskResult)


@pytest.mark.parametrize("terrain", [Terrain.GRASS, Terrain.SNOW, Terrain.LAVA, Terrain.SWAMP])
def test_the_shared_obelisks_wear_the_colour_of_their_terrain(
    catalog: Catalog, priors: Priors, terrain: Terrain
) -> None:
    state, result = _run(catalog, priors, terrain, HOMES)
    stood = [o for o in state.objs if o.purpose == Purpose.OBELISK]
    offered = catalog.candidates(Purpose.OBELISK, catalog.terrain_name(terrain))
    assert len(stood) == (PER_SEAT - 1) * len(HOMES)
    assert sorted(stood, key=repr) == sorted(result.objs, key=repr)
    assert {o.kind for o in stood} <= {i.kind for i in offered}


def test_every_seat_uncovers_the_puzzle_in_time(catalog: Catalog, priors: Priors) -> None:
    _state, result = _run(catalog, priors, Terrain.GRASS, HOMES)
    assert len(result.tours) == len(HOMES)
    assert all(t is not None and t <= PUZZLE_DAYS for t in result.tours)


def test_a_map_with_no_player_holds_no_obelisk(catalog: Catalog, priors: Priors) -> None:
    state, result = _run(catalog, priors, Terrain.GRASS, ())
    assert state.objs == []
    assert result == ObeliskResult()
