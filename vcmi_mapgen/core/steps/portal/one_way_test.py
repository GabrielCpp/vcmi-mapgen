"""Tests for the zones a free one-way jump may join."""

from vcmi_mapgen.core.planning.zone_index import bare_record
from vcmi_mapgen.core.steps.portal.one_way import same_side_pairs
from vcmi_mapgen.core.steps.terrain_gen.result import TerritoryPlan

NONE: frozenset[tuple[int, int]] = frozenset()


def test_a_free_jump_never_lands_in_the_land_of_another_player() -> None:
    """Defect caught: a one-way portal drops a hero behind the door guards of an enemy."""
    plan = TerritoryPlan(zones={0: 0, 1: 0, 2: 1, 3: 2, 4: 3}, owners=(0, 1, None, None))
    zones = [bare_record(z, "grass", NONE, NONE) for z in range(5)]
    assert [(a.zid, b.zid) for a, b in same_side_pairs(zones, plan)] == [(0, 1), (3, 4)]
