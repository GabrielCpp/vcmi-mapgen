"""Tests for planning the home sites on the bare land."""

import random

import pytest

from vcmi_mapgen.core.grid.reach import STEPS4, distances
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.steps.terrain_gen.homes import (
    HOME_ROOM,
    home_size,
    plan_homes,
    room_side,
    room_tiles,
)
from vcmi_mapgen.core.steps.terrain_gen.layout import Land
from vcmi_mapgen.core.steps.terrain_gen.place_draws import HOME_FLOOR


def _square(side: int) -> Land:
    return [[True] * side for _ in range(side)]


def _tiles(land: Land) -> frozenset[Tile]:
    return frozenset((x, y) for y, row in enumerate(land) for x, v in enumerate(row) if v)


@pytest.mark.parametrize(("side", "seats"), [(36, 2), (36, 4), (72, 4)])
def test_each_seat_gets_the_room_of_a_town_to_itself(side: int, seats: int) -> None:
    """Defect caught: two players of a small map start in one territory."""
    land = _square(side)
    for seed in range(6):
        points = plan_homes(land, seats, 0.5, random.Random(seed))
        rooms = [room_tiles(p, room_side()) for p in points]
        assert len(points) == seats
        assert len(frozenset[Tile]().union(*rooms)) == sum(len(r) for r in rooms)
        assert all(len(r & _tiles(land)) >= HOME_FLOOR * 0.9 for r in rooms)


def test_two_seats_stand_far_apart_by_walking() -> None:
    land = _square(36)
    for seed in range(6):
        a, b = plan_homes(land, 2, 0.6, random.Random(seed))
        assert distances(_tiles(land), [a], STEPS4)[b] >= 0.6 * 36


def test_a_home_never_stands_on_a_small_island() -> None:
    land = [[x < 24 or x > 26 for x in range(30)] for _ in range(30)]
    for seed in range(6):
        assert all(x < 24 for x, _ in plan_homes(land, 2, 0.5, random.Random(seed)))


def test_land_too_small_for_a_town_room_still_seats_every_player() -> None:
    assert len(set(plan_homes(_square(10), 3, 0.5, random.Random(1)))) == 3


def test_a_home_leaves_half_the_share_of_a_seat_and_keeps_the_room_of_a_town() -> None:
    assert home_size(600, 1000.0, 800.0) == 400
    assert home_size(600, 300.0, 800.0) == 300
    assert home_size(600, 1000.0, 100.0) == HOME_ROOM
