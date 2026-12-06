from vcmi_mapgen.core.reading.development import (
    Pillars,
    sum_accounts,
    weakest_pillar_share,
    weakest_share,
)


def test_the_accounts_add_seat_by_seat_on_each_day() -> None:
    town = {14: (1, 2), 28: (3, 4), 40: (5, 6)}
    army = {14: (10, 20), 28: (30, 40), 40: (50, 60)}
    assert sum_accounts(town, army) == {14: (11, 22), 28: (33, 44), 40: (55, 66)}


def test_the_weakest_share_is_the_lowest_day() -> None:
    assert weakest_share({14: (5, 10), 28: (2, 10), 40: (9, 10)}) == 0.2


def test_a_day_nobody_has_anything_gives_no_share() -> None:
    assert weakest_share({14: (0, 0), 28: (2, 10), 40: (9, 10)}) is None


def test_weakest_pillar_catches_skew_hidden_by_large_town_account() -> None:
    town = {14: (400_000, 450_000), 28: (800_000, 900_000), 40: (1_000_000, 1_100_000)}
    hero = {14: (40_000, 120_000), 28: (80_000, 240_000), 40: (90_000, 270_000)}
    army = {14: (80_000, 160_000), 28: (200_000, 300_000), 40: (280_000, 400_000)}
    pillars = Pillars(town, hero, army, sum_accounts(town, hero, army))
    assert (weakest_share(pillars.total) or 0.0) > 0.70
    pillar = weakest_pillar_share(pillars)
    assert pillar is not None and abs(pillar - 1 / 3) < 1e-6
