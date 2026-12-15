"""Tests for choosing the level of each seat and cutting the homes below."""

import random

from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.reading.places import PlaceRole
from vcmi_mapgen.core.steps.terrain_gen.place_draws import HOME_FLOOR
from vcmi_mapgen.core.steps.terrain_gen.result import LevelPlaces, PlannedPlace
from vcmi_mapgen.core.steps.terrain_gen.seats import (
    house_below,
    largest_place,
    seat_levels,
    without_homes,
)


def test_every_seat_stays_on_a_surface_with_room() -> None:
    got = seat_levels(4, 100 * HOME_FLOOR, 100 * HOME_FLOOR, random.Random(1))
    assert got.above == (0, 1, 2, 3)
    assert got.below == ()


def test_seats_move_below_when_the_surface_is_short_of_room() -> None:
    """Defect caught: four homes crowd the surface while the cave stands empty."""
    for seed in range(6):
        got = seat_levels(4, 6 * HOME_FLOOR, 6 * HOME_FLOOR, random.Random(seed))
        assert sorted(got.above + got.below) == [0, 1, 2, 3]
        assert len(got.below) == 2


def test_no_seat_moves_to_a_cave_with_no_room() -> None:
    assert seat_levels(4, 6 * HOME_FLOOR, HOME_FLOOR, random.Random(1)).below == ()


def _cave() -> LevelPlaces:
    label = [[0 if x < 4 else 1 for x in range(36)] for _ in range(36)]
    place = PlannedPlace(PlaceRole.MIDDLE, None, Terrain.SUBTERRANEAN)
    return LevelPlaces(label, {0: place, 1: place}, frozenset({(0, 1)}))


def test_the_homes_below_are_cut_out_of_the_largest_place() -> None:
    cave = _cave()
    assert largest_place(cave) == (1, 32 * 36)
    housed, _ = house_below(cave, (1, 3), 0.5, random.Random(2))
    homes = {z: p.owner for z, p in housed.places.items() if p.owner is not None}
    assert sorted(homes.values()) == [1, 3]
    for zone in homes:
        tiles = sum(row.count(zone) for row in housed.label)
        assert tiles >= HOME_FLOOR
    assert all(row[:4] == [0] * 4 for row in housed.label)
    bare = without_homes(housed)
    assert not {z for row in bare for z in row} & homes.keys()


def test_a_cave_with_no_seat_is_left_as_it_was_drawn() -> None:
    cave = _cave()
    assert house_below(cave, (), 0.5, random.Random(2))[0] is cave
