from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.claimed import Claim, claimed, keeper_days, worst_share
from vcmi_mapgen.core.reading.effort import effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.routes import Spot

LADDER = Ladder(TOLL, ArmyCurve())

TABLE = [
    Claim(1000, (2, 6)),
    Claim(3000, (8, 3)),
    Claim(500, (4, 4)),
    Claim(9000, (30, None)),
    Claim(7000, (None, None)),
]


def test_the_first_player_to_arrive_claims_the_value() -> None:
    assert claimed(TABLE, 10) == (1500, 3500)


def test_a_reward_past_the_horizon_counts_for_nobody() -> None:
    assert claimed(TABLE, 3) == (1000, 3000)
    assert claimed(TABLE, 40) == (10500, 3500)


def test_a_tie_counts_for_both_players() -> None:
    assert claimed([Claim(500, (4, 4))], 5) == (500, 500)


def test_the_worst_share_is_the_worst_over_the_best() -> None:
    assert worst_share(TABLE, 10) == 1500 / 3500


def test_no_claim_gives_no_share() -> None:
    assert worst_share(TABLE, 1) is None
    assert worst_share([], 10) is None


def _door_at(x: int, guard: dict[tuple[int, int], int] | None = None) -> tuple[int, int]:
    route = grid_route(["." * 16], guard)
    em = effort_map(route, [Spot(0, 0, 0)], TOLL)
    e = em.visit(Spot(0, x, 0))
    assert e is not None
    return e.days, keeper_days(em, Spot(0, x, 0), LADDER, LADDER.strength(5)) or -1


def test_a_keeper_adds_the_toll_of_its_level_to_the_way_in() -> None:
    days, kept = _door_at(15)
    assert kept == days + TOLL[5]


def test_a_keeper_with_no_strength_leaves_the_days_alone() -> None:
    route = grid_route(["." * 16])
    em = effort_map(route, [Spot(0, 0, 0)], TOLL)
    e = em.visit(Spot(0, 15, 0))
    assert e is not None
    assert keeper_days(em, Spot(0, 15, 0), LADDER, 0.0) == e.total


def test_a_keeper_beside_a_front_guard_costs_at_least_the_front_guard() -> None:
    route = grid_route(["." * 16], {(10, 0): 3})
    em = effort_map(route, [Spot(0, 0, 0)], TOLL)
    e = em.visit(Spot(0, 15, 0))
    assert e is not None and e.guard == 3
    kept = keeper_days(em, Spot(0, 15, 0), LADDER, LADDER.strength(3))
    assert kept is not None and kept >= e.total
    assert kept == e.days + TOLL[LADDER.level_of(2**0.5 * LADDER.strength(3))]


def test_a_door_no_home_reaches_has_no_days() -> None:
    em = effort_map(grid_route(["..#.."]), [Spot(0, 0, 0)], TOLL)
    assert keeper_days(em, Spot(0, 4, 0), LADDER, LADDER.strength(2)) is None
