from vcmi_mapgen.core.model import (
    Footprint,
    Guard,
    MapState,
    Pile,
    PlacedObject,
    Reward,
    Role,
    Town,
    TownPay,
)
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.placement.pile_test import pile_catalog
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.accounts import (
    MINE,
    PAY,
    PICKUP,
    PILE,
    TOWN,
    TOWN_GOLD,
    Income,
    demand_gold,
    market_rate,
    plain_gold,
    share,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.effort import effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.routes import Spot

LADDER = Ladder(TOLL, ArmyCurve())


def test_the_first_seat_to_reach_a_pile_takes_it() -> None:
    incomes = [Income(900, 0, (3, 8), PILE)]
    assert town_account(incomes, 40) == (900, 0)


def test_seats_that_reach_on_the_same_day_both_take_it() -> None:
    incomes = [Income(900, 0, (5, 5, 9), PILE)]
    assert town_account(incomes, 40) == (900, 900, 0)


def test_an_income_past_the_day_counts_for_nobody() -> None:
    incomes = [Income(900, 0, (15, 20), PILE)]
    assert town_account(incomes, 14) == (0, 0)
    assert town_account(incomes, 15) == (900, 0)


def test_a_mine_pays_each_day_after_it_is_reached() -> None:
    incomes = [Income(0, 1000, (10, None), MINE)]
    assert town_account(incomes, 14) == (4000, 0)
    assert town_account(incomes, 40) == (30000, 0)


def test_a_seat_that_never_reaches_gets_nothing() -> None:
    incomes = [Income(500, 0, (None, 2), PICKUP), Income(0, 100, (None, None), MINE)]
    assert town_account(incomes, 40) == (0, 500)
    assert town_account([], 40, seats=2) == (0, 0)


def test_the_share_is_the_weakest_over_the_strongest() -> None:
    assert share((300, 900, 600)) == 1 / 3
    assert share((0, 0)) is None
    assert share(()) is None


def test_a_pile_prices_at_the_mean_of_its_plain_amounts() -> None:
    catalog = pile_catalog()
    assert plain_gold(catalog, Resource.GOLD) == 750
    assert plain_gold(catalog, Resource.WOOD) == 2000
    assert plain_gold(catalog, Resource.GEMS) == 2000
    assert plain_gold(catalog, Resource.MITHRIL) == 0
    assert plain_gold(catalog, None) == round((2000 * 6 + 750) / 7)


def _object(
    kind: str, purpose: str, x: int, payload: Pile | Reward | Guard | None = None
) -> PlacedObject:
    return PlacedObject(x, 0, 0, purpose, kind, Footprint.one(Role.VISIT), payload)


def test_incomes_price_a_dealt_pile_by_its_amount_and_a_plain_one_by_the_mean() -> None:
    catalog = pile_catalog()
    state = MapState(size=16)
    state.objs = [
        _object("avmgold0", Purpose.MINE, 2),
        _object("avtgold0", Purpose.RESOURCE_PILE, 4, Pile(1200)),
        _object("avtore0", Purpose.RESOURCE_PILE, 5),
        _object(catalog.random_resource().kind, Purpose.RESOURCE_PILE, 6),
        _object("avtchst0", Purpose.REWARD_PICKUP, 7),
        _object("avtmerc0", Purpose.REWARD_PICKUP, 8, Reward(gold=900)),
        _object("avmabmg", Purpose.MINE, 9),
        _object("avwmon1", Purpose.GUARD, 10, Guard(5, gold=700)),
    ]
    em = effort_map(grid_route(["." * 16]), [Spot(0, 0, 0)], TOLL)
    dealt = town_incomes(catalog, state, [em], LADDER)
    assert [(i.once, i.daily, i.kind) for i in dealt] == [
        (0, 1000, MINE),
        (1200, 0, PILE),
        (2000, 0, PILE),
        (plain_gold(catalog, None), 0, PILE),
        (1500, 0, PICKUP),
        (900, 0, PICKUP),
        (700, 0, PICKUP),
    ]
    plain = town_incomes(catalog, state, [em], LADDER, plain=True)
    assert plain[1].once == 750


def test_a_neutral_town_pays_the_seat_that_reaches_it_first() -> None:
    state = MapState(size=80)
    state.objs = [_object("avctown", Purpose.TOWN, 6)]
    maps = [effort_map(grid_route(["." * 80]), [Spot(0, x, 0)], TOLL) for x in (0, 79)]
    incomes = town_incomes(pile_catalog(), state, maps, LADDER)
    assert [(i.once, i.daily, i.kind) for i in incomes] == [(0, TOWN_GOLD, TOWN)]
    first = min(d for d in incomes[0].days if d is not None)
    assert town_account(incomes, 40, 2) == (TOWN_GOLD * (40 - first), 0)


def test_a_home_town_pays_nothing() -> None:
    home = _object("avctown", Purpose.TOWN, 2)
    state = MapState(size=16)
    state.objs = [home, _object("avctown", Purpose.TOWN, 6)]
    state.player_towns = [home]
    em = effort_map(grid_route(["." * 16]), [Spot(0, 0, 0)], TOLL)
    incomes = town_incomes(pile_catalog(), state, [em], LADDER)
    assert [i.kind for i in incomes] == [TOWN]
    first = min(d for d in incomes[0].days if d is not None)
    assert town_account(incomes, 40, 1) == (TOWN_GOLD * (40 - first),)


def test_a_home_pay_counts_its_resources_for_its_seat_alone_and_plain_leaves_it_out() -> None:
    """Defect caught: a pay counts for both seats, or the before reading cannot leave it out."""
    homes = [_object("avctown", Purpose.TOWN, x) for x in (0, 79)]
    homes[1].payload = Town((TownPay(8, (("wood", 4), ("gold", 100))), TownPay(15, (), (1, 1, 1))))
    state = MapState(size=80)
    state.objs = list(homes)
    state.player_towns = homes
    maps = [effort_map(grid_route(["." * 80]), [Spot(0, x, 0)], TOLL) for x in (0, 79)]
    incomes = town_incomes(pile_catalog(), state, maps, LADDER)
    assert [(i.once, i.daily, i.kind, i.days) for i in incomes] == [
        (1000, 0, PAY, (None, 8)),
        (100, 0, PAY, (None, 8)),
    ]
    assert town_account(incomes, 14, 2) == (0, 1100)
    assert town_account(incomes, 7, 2) == (0, 0)
    assert town_incomes(pile_catalog(), state, maps, LADDER, plain=True) == []


def test_surplus_non_gold_resources_follow_vcmi_market_rate_over_time() -> None:
    assert market_rate(14) == 0.1
    assert market_rate(28) == 0.2
    assert market_rate(40) == 0.3
    assert market_rate(14, markets=5) == 0.3
    assert market_rate(40, markets=9) == 0.5
    assert market_rate(40, markets=12) == 0.5

    raw_wood = 400 * 250
    incomes = [Income(raw_wood, 0, (1, None), PILE, Resource.WOOD)]
    d14 = town_account(incomes, 14, 2)[0]
    d28 = town_account(incomes, 28, 2)[0]
    d40 = town_account(incomes, 40, 2)[0]
    assert demand_gold(Resource.WOOD, 14) < d14 < d28 < d40 < raw_wood
    assert d14 == demand_gold(Resource.WOOD, 14) + round(
        (raw_wood - demand_gold(Resource.WOOD, 14)) * 0.1
    )
    assert d40 == demand_gold(Resource.WOOD, 40) + round(
        (raw_wood - demand_gold(Resource.WOOD, 40)) * 0.3
    )


def test_a_home_pay_city_hall_counts_daily_gold_for_its_seat_alone() -> None:
    homes = [_object("avctown", Purpose.TOWN, x) for x in (0, 79)]
    homes[1].payload = Town((TownPay(8, (), (), (), (0, 11, 12, 14, 15, 16)),))
    state = MapState(size=80)
    state.objs = list(homes)
    state.player_towns = homes
    maps = [effort_map(grid_route(["." * 80]), [Spot(0, x, 0)], TOLL) for x in (0, 79)]
    incomes = town_incomes(pile_catalog(), state, maps, LADDER)
    assert town_account(incomes, 14, 2) == (0, 6000)
    assert town_account(incomes, 28, 2) == (0, 20000)
    assert town_account(incomes, 40, 2) == (0, 32000)
