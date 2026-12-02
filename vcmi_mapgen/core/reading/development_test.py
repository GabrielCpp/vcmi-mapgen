from vcmi_mapgen.core.reading.development import sum_accounts, weakest_share


def test_the_accounts_add_seat_by_seat_on_each_day() -> None:
    town = {14: (1, 2), 28: (3, 4), 40: (5, 6)}
    army = {14: (10, 20), 28: (30, 40), 40: (50, 60)}
    assert sum_accounts(town, army) == {14: (11, 22), 28: (33, 44), 40: (55, 66)}


def test_the_weakest_share_is_the_lowest_day() -> None:
    assert weakest_share({14: (5, 10), 28: (2, 10), 40: (9, 10)}) == 0.2


def test_a_day_nobody_has_anything_gives_no_share() -> None:
    assert weakest_share({14: (0, 0), 28: (2, 10), 40: (9, 10)}) is None
