from vcmi_mapgen.core.model import Guard, Identity, MapState, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.pile_test import pile_catalog
from vcmi_mapgen.core.placement.power import ARTIFACT_POWER
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.planning.seat_plan import (
    ARMY_CAP,
    CAP_SHARE,
    HUT_CAP,
    LEAN,
    PILE_FILL,
    RICH,
    SCATTER_FILL,
    Forecast,
    ForecastZone,
    SeatPlan,
    army_owed,
    deal_piles,
    first_seats,
    hero_owed,
    pile_factors,
    pile_forecast,
    scatter_forecast,
    seat_plan,
)
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.effort import EffortMap, effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.routes import Spot

CATALOG = pile_catalog()
LADDER = Ladder(TOLL, ArmyCurve())


def _maps(*homes: int) -> list[EffortMap]:
    route = grid_route(["." * 80])
    return [effort_map(route, [Spot(0, x, 0)], TOLL) for x in homes]


def test_a_tile_goes_to_the_seat_with_the_least_total_inside_the_horizon() -> None:
    row = first_seats(_maps(0, 79), 6)[0][0]
    assert row[2] == 0 and row[77] == 1
    assert row[40] == -1


def test_a_tie_gives_no_seat() -> None:
    row = first_seats(_maps(0, 20), 40)[0][0]
    assert row[10] == -1
    assert row[2] == 0 and row[18] == 1


def test_a_tile_past_the_horizon_gives_no_seat() -> None:
    row = first_seats(_maps(0, 79), 1)[0][0]
    assert row[2] == 0 and row[60] == -1


def test_a_pile_forecast_shares_a_zone_by_the_tiles_each_seat_is_first_on() -> None:
    first = {0: [[0, 0, 1, -1]]}
    zone = ForecastZone(0, frozenset((x, 0) for x in range(4)), 0.5)
    got = pile_forecast([zone], first, 2, 1000)
    each = 0.5 * 4 * PILE_FILL * 1000 / 4
    assert got == (2 * each, each)


def test_a_zone_on_an_unknown_level_adds_nothing() -> None:
    zone = ForecastZone(1, frozenset({(0, 0)}), 1.0)
    assert pile_forecast([zone], {0: [[0]]}, 1, 1000) == (0.0,)


def test_a_seat_under_the_mean_gets_richer_piles_and_one_over_it_leaner() -> None:
    low, high = pile_factors(((2000, 3000),), (4000.0, 4000.0))
    assert (low, high) == (1.125, 0.875)

    low, high = pile_factors(((2000, 3000), (2000, 3000), (2000, 3000)), (4000.0, 4000.0))
    assert (low, high) == (1.125, 0.875)


def test_a_seat_rich_early_and_poor_late_is_aimed_at_the_mean_of_the_dates() -> None:
    early, late = pile_factors(((5000, 1000), (3000, 3000), (1000, 5000)), (4000.0, 4000.0))
    assert early == 1.0 and late == 1.0
    assert pile_factors(((1000, 5000),), (4000.0, 4000.0))[0] > 1.4


def test_a_factor_is_held_between_lean_and_rich() -> None:
    low, high = pile_factors(((0, 100000),), (100.0, 100.0))
    assert low == RICH and high == LEAN
    assert RICH == 3.0 and LEAN == 0.75


def test_a_seat_with_no_piles_or_a_lone_seat_keeps_the_plain_factor() -> None:
    assert pile_factors(((0, 9000),), (0.0, 100.0)) == (1.0, LEAN)
    assert pile_factors(((100,),), (50.0,)) == (1.0,)
    assert pile_factors((), (50.0, 50.0)) == (1.0, 1.0)


def test_the_default_plan_deals_nothing() -> None:
    plan = SeatPlan()
    assert plan.seat_at(0, 3, 3) is None and plan.factor_at(0, 3, 3) == 1.0


def test_a_plan_names_the_seat_and_its_factor_and_nothing_off_its_grid() -> None:
    plan = SeatPlan({0: [[0, -1], [1, 1]]}, ((0, 0),), (1.0, 1.0), (2.0, 0.5))
    assert plan.seat_at(0, 0, 0) == 0 and plan.factor_at(0, 0, 0) == 2.0
    assert plan.seat_at(0, 1, 1) == 1 and plan.factor_at(0, 1, 1) == 0.5
    assert plan.seat_at(0, 1, 0) is None and plan.factor_at(0, 1, 0) == 1.0
    assert plan.seat_at(0, 9, 9) is None and plan.seat_at(1, 0, 0) is None


def test_the_plan_prices_the_mines_each_seat_reaches_first() -> None:
    state = MapState(size=80)
    state.objs = [
        PlacedObject(2, 0, 0, Purpose.MINE, "avmgold0", CATALOG.identity_of("avmgold0").footprint)
    ]
    zone = ForecastZone(0, frozenset((x, 0) for x in range(80)), 0.01)
    plan = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast((zone,)))
    assert plan.mines[-1][0] > 0 and plan.mines[-1][1] == 0 and len(plan.mines) == 3
    assert plan.factor[1] > 1.0 and plan.factor[0] < 1.0
    assert plan.seat_at(0, 1, 0) == 0


def test_the_plan_counts_a_neutral_town_in_the_mine_rows() -> None:
    state = MapState(size=80)
    state.objs = [PlacedObject(2, 0, 0, Purpose.TOWN, "avctown", FOOT)]
    zone = ForecastZone(0, frozenset((x, 0) for x in range(80)), 0.01)
    plan = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast((zone,)))
    assert plan.mines[-1][0] > 0 and plan.mines[-1][1] == 0


FOOT = CATALOG.identity_of("avtgold0").footprint


def test_a_pile_standing_in_the_state_does_not_enter_the_mine_rows() -> None:
    state = MapState(size=80)
    state.objs = [
        PlacedObject(2, 0, 0, Purpose.MINE, "avmgold0", CATALOG.identity_of("avmgold0").footprint),
        PlacedObject(3, 0, 0, Purpose.RESOURCE_PILE, "avtgold0", FOOT),
    ]
    zone = ForecastZone(0, frozenset((x, 0) for x in range(80)), 0.01)
    plan = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast((zone,)))
    assert plan.mines[-1] == (1000 * 39, 0)


def test_deal_piles_deals_the_seat_land_and_leaves_the_rest() -> None:
    plan = SeatPlan({0: [[0, -1]]}, ((0,),), (0.0,), (2.0,))
    pool = CATALOG.candidates(Purpose.RESOURCE_PILE, "grass")
    random = CATALOG.random_resource()

    def pile(x: int) -> PlacedObject:
        return PlacedObject(x, 0, 0, Purpose.RESOURCE_PILE, random.kind, random.footprint)

    mine, neutral = pile(0), pile(1)
    held = pile(0)
    held.payload = Guard(3)
    deal_piles(CATALOG, plan, [mine, neutral, held], pool, 5)
    assert mine.payload is not None and mine.kind != random.kind
    assert neutral.payload is None and neutral.kind == random.kind
    assert held.payload == Guard(3)


def test_a_seat_owes_its_gap_to_the_mean_hero_account_and_one_over_it_owes_nothing() -> None:
    rows = [[0, 6000, 12000]] * 3
    assert hero_owed(rows) == (6000, 0, 0)


def test_a_seat_under_one_point_of_the_mean_owes_nothing() -> None:
    assert hero_owed([[0, 2000]]) == (0, 0)
    assert hero_owed([[0, 3000]]) == (1500, 0)


def test_what_a_seat_owes_is_capped_at_the_hut_cap_or_scaled_share() -> None:
    assert hero_owed([[0, 40000]]) == (HUT_CAP, 0)
    assert hero_owed([[0, 100000]]) == (round(CAP_SHARE * 50000), 0)
    assert hero_owed([]) == ()


def test_a_held_slot_raises_the_hero_row_of_the_seat_that_reaches_it_first() -> None:
    state = MapState(size=80)
    slot = HeldPrize(0, (10, 0), "grass", Identity("artifact", "n", "avmajor", FOOT))
    plain = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast(()))
    held = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast((), (slot,)))
    assert plain.hero[-1] == (0, 0)
    assert held.hero[-1] == (ARTIFACT_POWER["major"], 0)


def test_a_seat_owes_its_gap_to_the_mean_army_account_from_one_thousand_up() -> None:
    assert army_owed([[0, 6000, 12000]] * 3) == (6000, 0, 0)
    assert army_owed([[0, 900]]) == (0, 0)
    assert army_owed([[0, 2000]]) == (1000, 0)


def test_what_a_seat_owes_in_army_is_capped_and_scales_on_large_accounts() -> None:
    assert army_owed([[0, 60000]]) == (ARMY_CAP, 0)
    assert army_owed([[0, 200000]]) == (round(CAP_SHARE * 100000), 0)
    assert army_owed([]) == ()


def test_the_plan_counts_a_dwelling_in_the_army_rows_of_the_seat_that_reaches_it_first() -> None:
    state = MapState(size=80)
    state.objs = [PlacedObject(3, 0, 0, Purpose.DWELLING, "avdwell", FOOT)]
    plan = seat_plan(CATALOG, state, _maps(0, 79), LADDER, Forecast(()))
    assert len(plan.army) == 3 and plan.army[-1][0] > 0 and plan.army[-1][1] == 0
    assert plan.army_owed[0] == 0 and plan.army_owed[1] > 0


def test_the_scatter_forecast_counts_the_tiles_a_seat_reaches_by_each_day() -> None:
    """Defect caught: the piles to come are counted whole on day 14, though a guard holds most
    of the seat's land until later."""
    route = grid_route(["." * 80], {(20, 0): 5})
    maps = [effort_map(route, [Spot(0, 0, 0)], TOLL)]
    plan = SeatPlan(first_seats(maps, 40), piles=(PILE_FILL * 1000,), factor=(2.0,))
    early, mid, late = scatter_forecast(plan, maps)
    assert late == (SCATTER_FILL * 2000,)
    assert 0 < early[0] < mid[0] == late[0]


def test_the_scatter_forecast_is_nothing_without_a_plan() -> None:
    assert scatter_forecast(SeatPlan(), _maps(0, 79)) == ((), (), ())
