import pytest

from vcmi_mapgen.core.steps.doors.way_out import WayOut, seat_lands
from vcmi_mapgen.core.steps.terrain_gen.result import PlannedDoor, TerritoryPlan

TOLL = [0, 3, 5, 8, 12, 16, 20, 26]
DAYS = 14


def door(a: int, b: int, owners: tuple[int | None, int | None]) -> PlannedDoor:
    return PlannedDoor((a, b), (a, b), owners, ((a, b), (b, a)))


def way(ratio: float) -> WayOut:
    return WayOut({0: 0}, {0: ratio}, TOLL, DAYS)


OUT = door(0, 1, (0, None))


@pytest.mark.parametrize(
    ("ratio", "drawn", "want"),
    [(0.73, 3, 2), (0.9, 3, 3), (0.2, 3, 1), (0.2, 1, 1)],
)
def test_a_short_land_eases_its_way_out(ratio: float, drawn: int, want: int) -> None:
    assert way(ratio).level(OUT, drawn) == want


@pytest.mark.parametrize("ratio", [0.1, 0.5, 0.99, 1.0, 1.5])
@pytest.mark.parametrize("drawn", range(1, 11))
def test_the_level_is_never_above_the_drawn_one_nor_under_one(ratio: float, drawn: int) -> None:
    got = way(ratio).level(OUT, drawn)
    assert 1 <= got <= drawn
    assert got >= max(1, drawn - 2)


def test_a_door_between_two_seats_lands_is_left_alone() -> None:
    both = WayOut({0: 0, 1: 1}, {0: 0.2, 1: 0.2}, TOLL, DAYS)
    assert both.level(door(0, 1, (0, 1)), 3) == 3
    assert both.level(door(0, 2, (0, None)), 3) == 1


def test_a_door_inside_one_seat_land_is_left_alone() -> None:
    assert way(0.2).level(door(0, 1, (0, None)), 3) == 1
    both = WayOut({0: 0, 1: 0}, {0: 0.2}, TOLL, DAYS)
    assert both.level(door(0, 1, (0, None)), 3) == 3


def test_a_door_between_neutral_territories_is_left_alone() -> None:
    assert way(0.2).level(door(1, 2, (None, None)), 3) == 3
    assert way(0.2).level(OUT, 3) == 1


def test_a_way_out_through_an_opened_home_door_counts() -> None:
    plan = TerritoryPlan(
        zones={0: 0, 1: 1, 2: 2, 3: 3},
        owners=(0, None, None, 1),
        doors=(door(0, 1, (0, None)), door(1, 2, (None, None)), door(2, 3, (None, 1))),
    )
    areas = {0: 50, 1: 50, 2: 100, 3: 400}
    assert seat_lands(plan, {0}) == {0: frozenset({0, 1}), 1: frozenset({3})}
    short = WayOut.of(plan, areas, {0}, TOLL, DAYS)
    assert short.seat(plan.doors[1]) == 0
    assert short.seat(plan.doors[0]) is None
    assert short.level(plan.doors[1], 3) == 1
    assert short.level(plan.doors[0], 3) == 3
    assert short.level(plan.doors[2], 3) == 3


def test_a_seat_with_less_land_than_the_mean_gets_a_ratio_under_one() -> None:
    plan = TerritoryPlan(
        zones={0: 0, 1: 1, 2: 2},
        owners=(0, 1, None),
        doors=(door(0, 2, (0, None)), door(1, 2, (1, None))),
    )
    got = WayOut.of(plan, {0: 100, 1: 300, 2: 50}, frozenset(), TOLL, DAYS)
    assert got.ratio == {0: 0.5, 1: 1.5}
    assert got.level(plan.doors[0], 3) == 2
    assert got.level(plan.doors[1], 3) == 3
