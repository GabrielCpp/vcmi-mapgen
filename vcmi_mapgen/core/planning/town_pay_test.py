from vcmi_mapgen.core.planning.town_pay import (
    CITADEL,
    CITY_HALL_BUILDINGS,
    LACKING_CAP,
    MARKET_BUILDINGS,
    PAY_DAYS,
    Market,
    Owed,
    fair_floor,
    owed,
    pay_amounts,
    town_pays,
)

PRICES = {"wood": 250, "ore": 250, "gems": 500, "gold": 1}
STRENGTHS = (60, 120, 300)
FOUR = (100, 100, 100, 100)


def _rows(row: tuple[float, ...], scale: float = 1) -> tuple[tuple[float, ...], ...]:
    return (tuple(v * scale for v in row),) * 3


def test_the_floor_follows_the_seat_count() -> None:
    assert [fair_floor(n) for n in (2, 3, 4, 5, 8)] == [0.5, 0.5, 0.4, 0.33, 0.33]


def test_a_seat_at_the_floor_on_every_account_is_owed_nothing() -> None:
    steady = _rows((60, 100, 100, 100))
    assert all(o == Owed((0.0,) * 3, (0.0,) * 3) for o in owed(steady, steady, steady))
    assert all(sum(o.resources) == 0 for o in owed(_rows(FOUR), _rows(FOUR), _rows(FOUR)))


def test_nobody_is_owed_with_fewer_than_two_seats_or_no_rows() -> None:
    assert owed((), (), ()) == ()
    assert owed(_rows((10,)), _rows((0,)), _rows((0,))) == ()


def test_a_seat_under_the_floor_on_the_sum_is_owed_the_gap_in_halves() -> None:
    paid = owed(_rows((25, 100, 100, 100)), _rows((0, 100, 100, 100)), _rows((25, 100, 100, 100)))
    assert paid[0].resources == (35.0, 35.0, 35.0)
    assert paid[0].creatures == (35.0, 35.0, 35.0)
    assert paid[1] == Owed((0.0,) * 3, (0.0,) * 3)


def test_a_seat_under_the_pillar_floor_on_the_army_alone_is_owed_creatures_only() -> None:
    paid = owed(_rows(FOUR), _rows((500, 100, 100, 100)), _rows((5, 100, 100, 100)))[0]
    assert paid.creatures == (25.0, 25.0, 25.0)
    assert paid.resources == (0.0, 0.0, 0.0)


def test_a_seat_under_the_pillar_floor_on_the_town_alone_is_owed_resources_only() -> None:
    paid = owed(_rows((5, 100, 100, 100)), _rows((500, 100, 100, 100)), _rows(FOUR))[0]
    assert paid.resources == (25.0, 25.0, 25.0)
    assert paid.creatures == (0.0, 0.0, 0.0)


def test_the_amount_owed_never_falls_from_one_date_to_the_next() -> None:
    town = ((0, 100, 100, 100), (90, 100, 100, 100), (60, 100, 100, 100))
    paid = owed(town, _rows(FOUR), _rows(FOUR))[0]
    assert paid.resources[0] > 0
    assert paid.resources == tuple(sorted(paid.resources))
    assert paid.creatures == tuple(sorted(paid.creatures))


def test_the_pays_stand_on_five_days_and_share_each_later_addition() -> None:
    assert PAY_DAYS == (8, 15, 22, 29, 36)
    assert pay_amounts((10, 30, 40)) == (10, 10, 10, 5, 5)


def _market(*lacking: str) -> Market:
    return Market(lacking, PRICES, STRENGTHS)


def test_resources_go_to_the_lacking_kinds_and_gold_when_none_lacks() -> None:
    gap = Owed((1000.0, 1000.0, 1000.0), (0.0, 0.0, 0.0))
    (pay,) = town_pays(gap, _market("wood", "gems"))
    assert pay.day == 8 and pay.resources == (("wood", 2), ("gems", 1))
    (gold,) = town_pays(gap, _market())
    assert gold.resources == (("gold", 1000),)
    assert gold.creatures == () and gold.raises == ()


def test_the_first_creature_pay_raises_the_three_dwellings_and_later_ones_do_not() -> None:
    gap = Owed((0.0, 0.0, 0.0), (900.0, 1800.0, 2700.0))
    pays = town_pays(gap, _market())
    assert [p.day for p in pays] == list(PAY_DAYS)
    assert pays[0].raises == (1, 2, 3)
    assert all(p.raises == () for p in pays[1:])
    assert pays[0].creatures == (5, 3, 1)


def test_a_pay_with_no_unit_to_give_is_not_written() -> None:
    gap = Owed((400.0, 400.0, 400.0), (0.0, 0.0, 0.0))
    assert [p.day for p in town_pays(gap, _market("wood"))] == [8]
    assert town_pays(Owed((0.0,) * 3, (0.0,) * 3), _market("wood")) == ()


def test_the_pays_bring_a_seat_to_the_floor_and_no_unit_beyond() -> None:
    """Defect caught: a pay that rounds each day up adds a unit a day past what is owed."""
    rows = [_rows(r, 40) for r in ((25, 100, 100, 100), (0, 100, 100, 100), (25, 100, 100, 100))]
    gap = owed(*rows)[0]
    pays = town_pays(gap, _market("wood", "gems"))
    worth = sum(n * PRICES[k] for p in pays for k, n in p.resources)
    strength = sum(c * s for p in pays for c, s in zip(p.creatures, STRENGTHS, strict=False))
    account, target = 25 * 40 * 2, 0.4 * 300 * 40
    assert account + worth + strength >= target
    assert account + worth + strength < target + 250 + 500 + sum(STRENGTHS) + 1


def test_large_resource_pays_cap_lacking_kinds_and_spill_into_gold_and_buildings() -> None:
    mid = Owed((4000.0, 8000.0, 12000.0), (0.0, 0.0, 0.0))
    mid_pays = town_pays(mid, _market("wood"))
    assert mid_pays[0].buildings == MARKET_BUILDINGS
    wood_total = sum(n for p in mid_pays for k, n in p.resources if k == "wood")
    gold_total = sum(n for p in mid_pays for k, n in p.resources if k == "gold")
    assert wood_total * PRICES["wood"] == round(LACKING_CAP)
    assert gold_total == 12000 - round(LACKING_CAP)

    big = Owed((12000.0, 26000.0, 40000.0), (5000.0, 10000.0, 15000.0))
    big_pays = town_pays(big, _market("wood"))
    assert big_pays[0].day == 8
    assert set(CITY_HALL_BUILDINGS).issubset(big_pays[0].buildings)
    assert CITADEL in big_pays[0].buildings
    assert all(p.buildings == () for p in big_pays[1:])
    cash = sum(n * PRICES[k] for p in big_pays for k, n in p.resources)
    assert cash >= 40000 - 32000 and cash < 40000 - 32000 + 300
