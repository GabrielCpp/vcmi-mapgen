"""Tests for where a seat's gift stands."""

from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.steps.roads.gift import gift_tile

ROAD = frozenset((x, 5) for x in range(2, 12))


def _anywhere(_tile: Tile) -> bool:
    return True


def test_the_first_fitting_tile_is_the_nearest_to_the_start() -> None:
    """Defect caught: the gift stands far out on the road instead of beside the home."""
    assert gift_tile(ROAD, (2, 5), _anywhere, lambda t: t[0] >= 4) == (4, 5)


def test_the_start_itself_may_take_the_gift() -> None:
    assert gift_tile(ROAD, (2, 5), _anywhere, _anywhere) == (2, 5)


def test_the_walk_stops_at_a_tile_the_seat_does_not_own() -> None:
    """Defect caught: the gift lands on a rival's land past the border."""
    assert gift_tile(ROAD, (2, 5), lambda t: t[0] < 6, lambda t: t[0] >= 7) is None
    assert gift_tile(ROAD, (2, 5), lambda t: t[0] < 6, lambda t: t[0] >= 5) == (5, 5)


def test_a_road_that_bends_is_followed_over_diagonals() -> None:
    bent = frozenset({(2, 5), (3, 6), (4, 7)})
    assert gift_tile(bent, (2, 5), _anywhere, lambda t: t == (4, 7)) == (4, 7)


def test_a_start_off_the_road_or_off_the_seat_finds_nothing() -> None:
    assert gift_tile(ROAD, (2, 6), _anywhere, _anywhere) is None
    assert gift_tile(ROAD, (2, 5), lambda _t: False, _anywhere) is None


def test_no_fitting_tile_finds_nothing() -> None:
    assert gift_tile(ROAD, (2, 5), _anywhere, lambda _t: False) is None
