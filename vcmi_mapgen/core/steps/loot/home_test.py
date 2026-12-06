"""Tests for the pay of the seats' home towns."""

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Footprint, MapState, PlacedObject, Role, Town
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.planning.seat_plan import PILE_FILL, SCATTER_FILL, SeatPlan
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.effort_test import TOLL, seat_maps
from vcmi_mapgen.core.steps.loot.home import Reach, lacking, pay_home_towns, town_rows

REACH = Reach(seat_maps(), Ladder(TOLL, ArmyCurve()))
KINDS = ["wood", "ore", "mercury", "sulfur", "crystal", "gems"]


def _object(kind: str, purpose: str, x: int, payload: Town | None = None) -> PlacedObject:
    return PlacedObject(x, 0, 0, purpose, kind, Footprint.one(Role.VISIT), payload)


def _state(*extra: PlacedObject) -> MapState:
    homes = [_object("avctown", Purpose.TOWN, x, Town()) for x in (0, 79)]
    state = MapState(size=80)
    state.objs = [*homes, *extra]
    state.player_towns = homes
    return state


def _plan(piles: tuple[float, float] = (0.0, 0.0)) -> SeatPlan:
    grid = [[0] * 40 + [1] * 40, *([-1] * 80 for _ in range(79))]
    return SeatPlan({0: grid}, piles=piles, factor=(1.0, 1.0))


def _sawmill(catalog: Catalog, x: int) -> PlacedObject:
    return _object(catalog.mines_by_resource(Terrain.GRASS)["sawmill"][0].kind, Purpose.MINE, x)


def test_a_seat_lacks_every_kind_of_mine_it_is_not_first_on(catalog: Catalog) -> None:
    state = _state(_sawmill(catalog, 5), _sawmill(catalog, 70))
    seats = lacking(catalog, state, _plan(), 2)
    assert seats[0] == tuple(k for k in KINDS if k != "wood")
    assert seats[1] == tuple(k for k in KINDS if k != "wood")
    far = lacking(catalog, _state(_sawmill(catalog, 5)), _plan(), 2)
    assert far[0] == tuple(KINDS[1:]) and far[1] == tuple(KINDS)


def test_a_poor_seat_gets_the_pay_on_its_home_town_and_a_rich_one_none(catalog: Catalog) -> None:
    """Defect caught: the pay lands on the richest seat's town or on no town object of the map."""
    state = _state(_sawmill(catalog, 5))
    rich_gold = town_rows(catalog, state, _plan(), REACH)[-1][0]
    decisions = pay_home_towns(catalog, state, _plan(), REACH, ())
    rich, poor = state.player_towns
    assert rich_gold > 10000
    assert rich.payload == Town()
    assert isinstance(poor.payload, Town) and poor.payload.pay
    assert [p.day for p in poor.payload.pay] == [8, 15, 22, 29, 36]
    assert state.objs[1].payload is poor.payload
    assert {d.seat for d in decisions} == {1}
    assert sum(d.worth for d in decisions) >= 0.4375 * rich_gold
    assert sum(d.strength for d in decisions) >= 0.0625 * rich_gold
    assert poor.payload.pay[0].raises == (1, 2, 3)
    assert {k for k, _n in poor.payload.pay[0].resources} == set(KINDS)


def test_the_town_rows_count_what_stands_and_the_scatter_piles_to_come(catalog: Catalog) -> None:
    """Defect caught: the pay reads a forecast of every pile where the mines, piles and chests
    already stand, so a seat under the floor on the finished map is paid nothing."""
    state = _state(_sawmill(catalog, 5))
    bare = town_rows(catalog, state, _plan(), REACH)
    assert bare[0][0] > 0 and bare[0][1] == 0
    assert bare[0][0] < bare[1][0] < bare[2][0]
    more = town_rows(catalog, state, _plan((0.0, PILE_FILL * 1000)), REACH)
    assert more[2] == (bare[2][0], SCATTER_FILL * 1000)


def test_no_pay_is_set_when_every_seat_is_at_the_floor(catalog: Catalog) -> None:
    state = _state(_sawmill(catalog, 5), _sawmill(catalog, 74))
    assert pay_home_towns(catalog, state, _plan(), REACH, ()) == ()
    assert all(h.payload == Town() for h in state.player_towns)
