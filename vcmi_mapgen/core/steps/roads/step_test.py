"""Tests for the seat gift the roads step stands."""

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Gift, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.pipeline import ProviderRegistry
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.steps.loot.result import LootResult
from vcmi_mapgen.core.steps.roads.network import PassageRoads
from vcmi_mapgen.core.steps.roads.sites_test import TOWN
from vcmi_mapgen.core.steps.roads.step import RoadsStep
from vcmi_mapgen.core.steps.terrain_gen.result import PlaceMap

SIZE = 16
WALK = frozenset((x, y) for x in range(SIZE) for y in range(SIZE))
ROAD = {(x, 6): Road.DIRT for x in range(4, 14)}


def _grid(own: int, last: int) -> list[list[int]]:
    return [[own if x <= last else -1 for x in range(SIZE)] for _ in range(SIZE)]


def _step(
    priors: Priors, no_room: tuple[int, ...], owed: tuple[int, ...], last: int
) -> tuple[RoadsStep, MapState]:
    town = PlacedObject(5, 5, 0, "TOWN", Purpose.TOWN, TOWN)
    state = MapState(
        size=SIZE,
        terrain={0: [[Terrain.GRASS] * SIZE for _ in range(SIZE)]},
        objs=[town],
        player_towns=[town],
        roads={0: dict(ROAD)},
    )
    ctx = ProviderRegistry()
    ctx.provide(PlaceMap({}))
    ctx.provide(LootResult(no_room=no_room))
    ctx.provide(SeatPlan(first={0: _grid(0, last)}, owed=owed))
    step = RoadsStep(priors, PassageRoads())
    step.inject(ctx)
    return step, state


def test_a_seat_owed_power_with_no_hut_gets_a_gift_on_its_own_road(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: a seat with no room for its hut is never paid."""
    step, state = _step(priors, (0,), (900,), 9)
    got = step.gifts(catalog, state, {0: WALK})
    assert [(g.seat, g.level) for g in got.gifts] == [(0, 0)] and got.none == ()
    gift = got.gifts[0]
    assert gift.tile in ROAD and gift.tile[0] <= 9 and gift.pay > 0
    stood = [o for o in state.objs if isinstance(o.payload, Gift)]
    assert len(stood) == 1 and (stood[0].x, stood[0].y) == gift.tile
    assert stood[0].purpose == Purpose.SPECIAL


def test_a_gift_pays_experience_and_points_but_no_artifact(
    catalog: Catalog, priors: Priors
) -> None:
    step, state = _step(priors, (0,), (3000,), 9)
    _ = step.gifts(catalog, state, {0: WALK})
    rewards = [o.payload.reward for o in state.objs if isinstance(o.payload, Gift)]
    assert len(rewards) == 1 and rewards[0].artifact == ""
    assert rewards[0].experience > 0 or any(rewards[0].primary)


def test_a_seat_with_no_road_tile_of_its_own_stays_without(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: the gift crosses onto a rival's land, or a seat the road does not
    serve vanishes from the record instead of staying in ``none``."""
    step, state = _step(priors, (0,), (900,), 3)
    got = step.gifts(catalog, state, {0: WALK})
    assert got.gifts == () and got.none == (0,)
    assert not any(isinstance(o.payload, Gift) for o in state.objs)


def test_a_seat_owed_nothing_or_with_a_hut_gets_no_gift(catalog: Catalog, priors: Priors) -> None:
    for no_room, owed in (((0,), (0,)), ((), (900,))):
        step, state = _step(priors, no_room, owed, 9)
        got = step.gifts(catalog, state, {0: WALK})
        assert got.gifts == () and got.none == ()


def test_the_gift_tile_is_the_same_on_every_run(catalog: Catalog, priors: Priors) -> None:
    tiles: list[tuple[Tile, ...]] = []
    for _ in range(2):
        step, state = _step(priors, (0,), (900,), 9)
        tiles.append(tuple(g.tile for g in step.gifts(catalog, state, {0: WALK}).gifts))
    assert tiles[0] == tiles[1]
