from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.reading.effort import EffortMap, effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.core.steps.grail.site import EDGE, grail_site, ranked

SIZE = 20
INNER = (189, 190, 209, 210)


def _days(*seats: dict[int, float]) -> NDArray[np.float64]:
    days = np.full((len(seats), SIZE * SIZE), 10.0)
    for row, seat in enumerate(seats):
        for tile, value in seat.items():
            days[row, tile] = value
    return days


def test_the_smallest_gap_between_two_seats_comes_first() -> None:
    days = _days({}, {189: 14, 190: 11, 209: 12, 210: 13})
    assert ranked(days, SIZE) == [190, 209, 210, 189]


def test_a_tie_goes_to_the_tile_far_from_every_seat_then_to_the_lowest() -> None:
    near = {189: 5.0, 190: 8.0, 209: 8.0, 210: 5.0}
    assert ranked(_days(near, near), SIZE) == [190, 209, 189, 210]


def test_a_tile_a_seat_does_not_reach_is_left_out() -> None:
    days = _days({}, {190: float("inf")})
    assert ranked(days, SIZE) == [189, 209, 210]


def test_only_the_tiles_away_from_the_sides_are_ranked() -> None:
    assert sorted(ranked(_days({}, {}), SIZE)) == list(INNER)


def test_the_second_level_is_ranked_with_the_first() -> None:
    days = np.full((2, 2 * SIZE * SIZE), 10.0)
    days[1, :400] = 12.0
    assert ranked(days, SIZE)[:4] == [400 + t for t in INNER]


def test_no_seat_gives_no_tile() -> None:
    assert ranked(np.empty((0, SIZE * SIZE)), SIZE) == []


def _land(terrain: Terrain) -> MapState:
    return MapState(size=SIZE, terrain={0: [[terrain] * SIZE for _ in range(SIZE)]})


def _two_seats() -> list[EffortMap]:
    route = grid_route(["." * SIZE] * SIZE)
    return [effort_map(route, [home], TOLL) for home in (Spot(0, 0, 0), Spot(0, 19, 19))]


def test_the_grail_stands_on_free_land_with_each_seat_s_days(catalog: Catalog) -> None:
    maps = _two_seats()
    site = grail_site(catalog.grail(), _land(Terrain(2)), maps)
    assert site is not None
    obj = site.obj
    assert obj.purpose == Purpose.SPECIAL and obj.kind == catalog.grail().kind
    assert EDGE <= obj.x < SIZE - EDGE and EDGE <= obj.y < SIZE - EDGE
    efforts = [em.at(Spot(0, obj.x, obj.y)) for em in maps]
    assert site.days == tuple(e.total for e in efforts if e is not None)
    assert site.days[0] == site.days[1]


def test_a_tile_that_holds_an_object_is_passed_over(catalog: Catalog) -> None:
    maps = _two_seats()
    state = _land(Terrain(2))
    first = grail_site(catalog.grail(), state, maps)
    assert first is not None
    state.add_objs([first.obj])
    second = grail_site(catalog.grail(), state, maps)
    assert second is not None
    assert (second.obj.x, second.obj.y) != (first.obj.x, first.obj.y)


def test_water_and_a_map_without_seats_hold_no_grail(catalog: Catalog) -> None:
    assert grail_site(catalog.grail(), _land(Terrain.WATER), _two_seats()) is None
    assert grail_site(catalog.grail(), _land(Terrain(2)), []) is None
