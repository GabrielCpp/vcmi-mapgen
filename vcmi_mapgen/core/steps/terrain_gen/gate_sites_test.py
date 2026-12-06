"""Tests for core.steps.terrain_gen.gate_sites (where the Subterranean Gates stand)."""

import math
import random

from vcmi_mapgen.core.steps.terrain_gen.gate_sites import GateGround, plan_gates

HALVES = [[0] * 6 + [1] * 6 for _ in range(6)]
CAVE = [[2] * 12 for _ in range(6)]


def test_a_gate_stands_where_its_whole_room_lies_in_one_zone_pair_off_the_fronts() -> None:
    ground = GateGround((HALVES, CAVE), {(2, 4)}, ((-1, 0), (0, 0)))
    assert ground.zones((3, 1)) == (0, 2)
    assert ground.zones((6, 1)) is None
    assert ground.zones((3, 4)) is None
    assert ground.zones((0, 1)) is None


def test_plan_gates_keeps_one_gate_per_zone_and_the_spacing_floor() -> None:
    ground = GateGround((HALVES, HALVES), frozenset(), ((0, 0),))
    for seed in range(8):
        gates = plan_gates([(1, 1)], ground, (4, 3.0), random.Random(seed))
        assert gates[0] == ((1, 1), (0, 0))
        assert sorted(zones for _, zones in gates) == [(0, 0), (1, 1)]
        assert math.dist(gates[0][0], gates[1][0]) >= 3


def test_plan_gates_distributes_gates_across_owners_and_neutral_zones() -> None:
    quarters = [
        [0] * 4 + [1] * 4 + [2] * 4 if y < 3 else [3] * 4 + [4] * 4 + [5] * 4 for y in range(6)
    ]
    ground = GateGround((quarters, quarters), frozenset(), ((0, 0),))
    owners: dict[int, int | None] = {0: 0, 1: 0, 2: None, 3: 1, 4: 1, 5: None}
    gates_two = plan_gates([(1, 1), (5, 1)], ground, (2, 2.0), random.Random(3), owners)
    assert {owners[z0] for _, (z0, _) in gates_two} == {0, 1}
    gates_one = plan_gates([(1, 1)], ground, (1, 2.0), random.Random(3), owners)
    assert owners[gates_one[0][1][0]] is None
