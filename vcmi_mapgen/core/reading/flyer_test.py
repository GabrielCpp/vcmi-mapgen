from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.claimed import keeper_days
from vcmi_mapgen.core.reading.effort import Effort, effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.flyer import Flight, Flyer, flyer
from vcmi_mapgen.core.reading.routes import Spot

LADDER = Ladder(TOLL, ArmyCurve())
HOME = Spot(0, 0, 0)
SINCE = 28


def _flyer(rows: list[str], guard: dict[tuple[int, int], int] | None = None) -> Flyer:
    walker = effort_map(grid_route(rows, guard), [HOME], TOLL)
    return flyer(walker, [HOME], Flight(SINCE, 100 / 1500))


def test_a_flyer_crosses_rock_a_walker_never_does() -> None:
    seat = _flyer(["..#.."])
    door = Spot(0, 4, 0)
    assert seat.walker.ways(door) == []
    assert seat.ways(door) == [Effort(days=1, guard=0, total=SINCE + 1)]


def test_a_flyer_passes_the_guard_on_its_way() -> None:
    seat = _flyer(["." * 16], {(10, 0): 7})
    door = Spot(0, 15, 0)
    assert keeper_days(seat.walker, door, LADDER, 0.0) == TOLL[7] + 1
    assert keeper_days(seat, door, LADDER, 0.0) == SINCE + 1


def test_a_flyer_still_fights_the_guard_on_the_door() -> None:
    seat = _flyer(["." * 16], {(15, 0): 7})
    assert keeper_days(seat, Spot(0, 15, 0), LADDER, 0.0) == TOLL[7] + 1


def test_a_flyer_still_fights_the_keeper_on_the_prize() -> None:
    seat = _flyer(["..#.."])
    assert keeper_days(seat, Spot(0, 4, 0), LADDER, LADDER.strength(7)) == TOLL[7] + 1


def test_a_weak_keeper_leaves_the_wait_for_flight() -> None:
    seat = _flyer(["..#.."])
    assert keeper_days(seat, Spot(0, 4, 0), LADDER, LADDER.strength(2)) == SINCE + 1


def test_a_claim_before_the_flight_day_stays_the_walker_s() -> None:
    seat = _flyer(["." * 16], {(10, 0): 3})
    door = Spot(0, 15, 0)
    assert keeper_days(seat, door, LADDER, 0.0) == keeper_days(seat.walker, door, LADDER, 0.0)
    assert keeper_days(seat, door, LADDER, 0.0) == TOLL[3] + 1
