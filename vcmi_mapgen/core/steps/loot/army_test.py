"""Tests for the army pay of the seats."""

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import CoverIndex, Joiner, Reward
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.steps.loot.army import JOINER, place_seat_army
from vcmi_mapgen.core.steps.loot.lands import SeatContext, SeatLand
from vcmi_mapgen.core.steps.loot.quests_test import record


def _land(seat_of_right: int, owed: int = 16000) -> tuple[SeatPlan, SeatLand]:
    records = [record(0, 0), record(1, 12)]
    grid = [[0] * 12 + [seat_of_right] * 12 for _ in range(12)]
    plan = SeatPlan({0: grid}, army_owed=(0, owed))
    return plan, SeatLand(0, records, CoverIndex([]), ())


def _context(priors: Priors) -> SeatContext:
    return SeatContext(priors.gameplay[0], Stacks.of(priors, 1), (24, 12))


def test_a_seat_owed_army_gets_boxes_and_a_joiner_on_its_own_land(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: the army pay stands on another seat's land, so the seat that is owed it
    is not the first to reach it."""
    plan, land = _land(1)
    made = place_seat_army(catalog, plan, [land], _context(priors), 5)
    assert made.short == {} and made.objs
    assert all(plan.seat_at(0, o.x, o.y) == 1 for o in made.objs)
    assert all(o.purpose in (Purpose.REWARD_PICKUP, Purpose.BANK) for o in made.objs)
    joiners = [o for o in made.objs if isinstance(o.payload, Joiner)]
    boxes = [o for o in made.objs if isinstance(o.payload, Reward)]
    banks = [o for o in made.objs if catalog.bank_army(o.kind) > 0]
    assert len(joiners) == 1 and len(boxes) + len(banks) == len(made.objs) - 1
    assert len(made.decisions) == len(made.objs)
    assert sum(d.carrier == JOINER for d in made.decisions) == 1


def test_a_seat_with_no_land_of_its_own_is_left_short_of_all_it_is_owed(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: a seat first on no tile gets its army on someone else's land."""
    plan, land = _land(0)
    made = place_seat_army(catalog, plan, [land], _context(priors), 5)
    assert made.objs == [] and made.short[1] > 0


def test_a_seat_owed_nothing_gets_nothing_and_the_deal_repeats_by_seed(
    catalog: Catalog, priors: Priors
) -> None:
    plan, land = _land(1, 0)
    assert place_seat_army(catalog, plan, [land], _context(priors), 5).objs == []
    plan, land = _land(1)
    first = place_seat_army(catalog, plan, [land], _context(priors), 5)
    again = place_seat_army(catalog, plan, [_land(1)[1]], _context(priors), 5)
    assert first.decisions == again.decisions
