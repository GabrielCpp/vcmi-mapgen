import math

from vcmi_mapgen.core.priors.army import ArmyCurve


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
