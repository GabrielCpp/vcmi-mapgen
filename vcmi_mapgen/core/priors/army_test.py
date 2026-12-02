import math

from vcmi_mapgen.core.priors.army import RATIO, ArmyCurve, Ladder
from vcmi_mapgen.core.priors.effort import DEFAULT_TOLL


def test_the_curve_passes_through_its_points() -> None:
    curve = ArmyCurve()
    for day, strength in curve.points:
        assert math.isclose(curve.at(day), strength)


def test_between_two_points_the_strength_is_geometric_in_the_day() -> None:
    curve = ArmyCurve(((0, 1000), (10, 4000)))
    assert math.isclose(curve.at(5), 2000)


def test_before_day_zero_the_strength_holds_its_first_value() -> None:
    assert ArmyCurve().at(-5) == 2000


def test_past_the_last_point_the_last_segment_rate_continues() -> None:
    curve = ArmyCurve(((0, 1000), (10, 4000)))
    assert math.isclose(curve.at(20), 16000)
    assert curve.at(200) > curve.at(168) > 550000


def test_the_day_inverts_the_strength_between_and_past_the_points() -> None:
    curve = ArmyCurve()
    for day in (0, 3, 7, 20, 56, 150, 168, 300):
        assert math.isclose(curve.day(curve.at(day)), day, abs_tol=1e-6)


def test_a_strength_at_or_below_the_first_point_gives_its_day() -> None:
    assert ArmyCurve().day(100) == 0
    assert ArmyCurve().day(2000) == 0


LADDER = Ladder(DEFAULT_TOLL, ArmyCurve())


def test_a_level_strength_is_the_army_on_its_toll_day_over_the_ratio() -> None:
    assert math.isclose(LADDER.strength(3), ArmyCurve().at(DEFAULT_TOLL[3]) / RATIO)


def test_the_level_of_a_strength_is_the_nearest_in_log() -> None:
    assert LADDER.level_of(0) == 0
    assert LADDER.level_of(-4) == 0
    for level in range(1, len(DEFAULT_TOLL)):
        assert LADDER.level_of(LADDER.strength(level)) == level
    mid = math.sqrt(LADDER.strength(4) * LADDER.strength(5))
    assert LADDER.level_of(mid * 0.99) == 4
    assert LADDER.level_of(mid * 1.01) == 5


def test_a_level_strength_opens_on_its_toll_day() -> None:
    for level in range(1, len(DEFAULT_TOLL)):
        assert LADDER.opening_day(LADDER.strength(level)) == DEFAULT_TOLL[level]


def test_a_strength_between_levels_opens_the_day_the_army_reaches_the_ratio_times_it() -> None:
    target = 6000.0
    assert LADDER.opening_day(target) == round(ArmyCurve().day(RATIO * target))


def test_the_holding_level_is_the_first_whose_toll_reaches_the_day() -> None:
    assert LADDER.holding(40) == 7
    assert LADDER.holding(28) == 6
    assert LADDER.holding(1) == 1
    assert LADDER.holding(1000) == len(DEFAULT_TOLL) - 1
