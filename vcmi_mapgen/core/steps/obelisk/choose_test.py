from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import numpy as np
import pytest
from numpy.typing import NDArray

from vcmi_mapgen.core.reading.effort import EffortMap, effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.core.reading.tour import Tour
from vcmi_mapgen.core.steps.obelisk.choose import (
    PER_SEAT,
    added_days,
    even_tiles,
    open_tiles,
    shared_order,
    spare_days,
    stand_obelisks,
    walked,
)

INF = float("inf")


def _line(home: int, length: int = 21) -> NDArray[np.float64]:
    return np.array([float(abs(t - home)) for t in range(length)])


TILES = np.arange(21)


def test_only_the_tiles_every_seat_reaches_are_open() -> None:
    days = np.array([[1.0, 2.0, INF, 4.0], [1.0, INF, INF, 4.0]])
    free = np.array([True, True, True, False])
    assert open_tiles(days, free).tolist() == [True, False, False, False]


def test_a_map_cut_in_two_keeps_the_tiles_one_seat_reaches() -> None:
    days = np.array([[1.0, INF, INF], [INF, 1.0, INF]])
    assert open_tiles(days, np.ones(3, dtype=np.bool_)).tolist() == [True, True, False]


def test_only_the_tiles_the_seats_reach_on_days_alike_are_even() -> None:
    """Defect caught: the only obelisk of the map stands beside one player's town."""
    days = np.array([[1.0, 4.0, 6.0, INF], [9.0, 6.0, 6.0, 6.0]])
    assert even_tiles(days, np.arange(4)).tolist() == [1, 2]


def test_the_order_holds_only_even_tiles() -> None:
    days = np.stack([_line(0), _line(20)])
    order = shared_order(days, [_line(7)], _line(7), 0, TILES)
    assert sorted(order) == even_tiles(days, TILES).tolist() == [8, 9, 10, 11, 12]


def test_a_shared_obelisk_stands_midway_between_two_others() -> None:
    days = np.stack([_line(0), _line(20)])
    legs = [_line(5), _line(15)]
    added = added_days([_line(0), *legs], [5, 15])
    assert shared_order(days, legs, added, 0, TILES)[0] == 10


def test_a_shared_obelisk_leaves_the_tour_only_by_the_spare_days() -> None:
    days = np.stack([_line(0), _line(0)])
    legs = [_line(5), _line(11)]
    added = added_days([_line(0), *legs], [5, 11])
    assert shared_order(days, legs, added, 0, TILES)[0] == 8
    assert shared_order(days, legs, added, 4, TILES)[0] == 15


def test_a_shared_obelisk_stands_close_to_another_rather_than_far_off_the_tour() -> None:
    days = np.stack([_line(0), _line(0)])
    legs = [_line(3), _line(7)]
    added = added_days([_line(0), *legs], [3, 7])
    assert shared_order(days, legs, added, 0, TILES)[0] == 5


def test_a_tile_joins_the_tour_where_it_costs_the_least() -> None:
    added = added_days([_line(2), _line(6), _line(10)], [6, 10])
    assert added[[0, 4, 8, 13]].tolist() == [4, 0, 0, 3]


def test_half_of_the_days_left_is_shared_out() -> None:
    assert spare_days([Tour(20, 0, ()), Tour(40, 0, ()), None], 3) == 10
    assert spare_days([Tour(140, 0, ())], 2) == 0


def _seats() -> tuple[list[EffortMap], list[str]]:
    rows = ["." * 24] * 24
    route = grid_route(rows)
    return [effort_map(route, [h], TOLL) for h in (Spot(0, 0, 0), Spot(0, 23, 23))], rows


@dataclass
class _Ground:
    room: bool = True
    stood: list[int] = field(default_factory=list[int])

    def stand(self, order: Sequence[int]) -> int | None:
        if not self.room or not order:
            return None
        self.stood.append(order[0])
        return order[0]


def _stand(ground: _Ground, homes: Sequence[int] = ()) -> list[int | None]:
    seats, rows = _seats()
    route = grid_route(rows)
    return stand_obelisks(
        seats,
        np.ones(24 * 24, dtype=np.bool_),
        ground,
        lambda t: effort_map(route, [seats[0].flat.spot(t)], TOLL),
        homes,
    )


@pytest.mark.parametrize("homes", [(), (2 * 24 + 2, 21 * 24 + 21)])
def test_one_shared_obelisk_stands_per_seat_beside_those_of_the_homes(
    homes: tuple[int, ...],
) -> None:
    ground = _Ground()
    tours = _stand(ground, homes)
    assert len(ground.stood) == (PER_SEAT - 1) * 2
    assert not set(ground.stood) & set(homes)
    assert len(tours) == 2
    assert None not in tours


def test_the_tours_keep_off_a_place_with_no_way_back() -> None:
    rows = ["." * 8 + "#" + "." * 3] * 12
    inside, far = Spot(0, 2, 2), Spot(0, 10, 2)
    route = replace(grid_route(rows), jumps={inside: (far,)})
    homes = [[Spot(0, 0, 0)], [Spot(0, 7, 11)]]
    _route, seats = walked(route, homes, TOLL)
    assert all(em.at(far) is None and em.at(inside) is not None for em in seats)


def test_seats_that_meet_only_past_a_one_way_jump_keep_it() -> None:
    rows = ["." * 5 + "#" + "." * 6] * 12
    inside, far = Spot(0, 2, 2), Spot(0, 10, 2)
    route = replace(grid_route(rows), jumps={inside: (far,)})
    _route, seats = walked(route, [[Spot(0, 0, 0)], [Spot(0, 8, 8)]], TOLL)
    assert seats[0].at(far) is not None


def test_no_room_leaves_no_obelisk_and_no_tour_to_walk() -> None:
    assert _stand(_Ground(room=False)) == [0, 0]
