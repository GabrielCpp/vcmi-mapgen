import math

import numpy as np

from vcmi_mapgen.core.reading.tour import Tour, cheapest_tour

LINE = np.array([[0.0, 2.0, 5.0], [2.0, 0.0, 3.0], [5.0, 3.0, 0.0]])


def test_the_hero_walks_to_the_nearest_object_left() -> None:
    assert cheapest_tour(np.array([[3.0, 1.0, 4.0]]), LINE[None], [0]) == Tour(8, 0, (1, 0, 2))


def test_a_guard_level_is_paid_once_for_the_whole_tour() -> None:
    blocked = np.full((3, 3), math.inf)
    first = np.array([[1.0, math.inf, math.inf], [1.0, 3.0, 6.0]])
    assert cheapest_tour(first, np.stack([blocked, LINE]), [0, 12]) == Tour(18, 1, (0, 1, 2))


def test_the_long_way_round_wins_when_the_guard_costs_more() -> None:
    first = np.array([[1.0, 3.0, 6.0], [1.0, 1.0, 1.0]])
    assert cheapest_tour(first, np.stack([LINE, np.ones((3, 3))]), [0, 28]) == Tour(6, 0, (0, 1, 2))


def test_an_object_out_of_reach_leaves_no_tour() -> None:
    assert cheapest_tour(np.array([[1.0, math.inf]]), np.full((1, 2, 2), math.inf), [0]) is None


def test_an_object_cut_off_from_the_others_is_not_skipped() -> None:
    walk = np.array([[[0.0, math.inf], [math.inf, 0.0]]])
    assert cheapest_tour(np.array([[1.0, 2.0]]), walk, [0]) is None


def test_the_hero_does_not_double_back_for_an_object_passed_by() -> None:
    at = np.array([4.0, -5.0, 15.0])
    walk = np.abs(at[:, None] - at[None, :])
    assert cheapest_tour(np.abs(at)[None], walk[None], [0]) == Tour(25, 0, (1, 0, 2))
