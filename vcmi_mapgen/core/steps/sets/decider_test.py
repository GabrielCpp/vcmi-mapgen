import random

from vcmi_mapgen.core.model import Footprint, Identity, Role
from vcmi_mapgen.core.steps.sets.conftest import slot_at
from vcmi_mapgen.core.steps.sets.decider import NO_KIND, deal_decider
from vcmi_mapgen.core.steps.sets.slots import NO_HOME, Slot

WINGS = Identity("artifact", "angelWings", "ava0002", Footprint.one(Role.VISIT))
BLADE = Identity("artifact", "armageddonsBlade", "ava0003", Footprint.one(Role.VISIT))


def _tiles(deal_slots: tuple[Slot, ...]) -> list[tuple[int, int]]:
    return [s.held.tile for s in deal_slots]


def test_every_seat_takes_one_far_slot_of_one_kind() -> None:
    slots = [slot_at(0, 4, 40, 0), slot_at(1, 3, 30, 1), slot_at(2, 2, 5, 1)]
    deal = deal_decider(slots, [0, 1], [WINGS, BLADE], random.Random(1))
    assert deal.ident in (WINGS, BLADE)
    assert [seat for seat, _ in deal.seats] == [0, 1]
    assert _tiles(deal.slots()) == [(0, 0), (1, 0)]


def test_one_seat_without_a_far_slot_leaves_the_map_none() -> None:
    slots = [slot_at(0, 4, 40, 0), slot_at(1, 2, 5, 1), slot_at(2, 4, 9, NO_HOME)]
    deal = deal_decider(slots, [0, 1], [WINGS], random.Random(1))
    assert deal.ident is None and deal.seats == ()
    assert deal.why == "seat 1 has no far slot"


def test_a_seat_with_two_candidates_takes_the_one_nearest_the_target() -> None:
    slots = [slot_at(0, 4, 50, 0), slot_at(1, 3, 30, 1), slot_at(2, 4, 44, 1), slot_at(3, 3, 10, 1)]
    deal = deal_decider(slots, [0, 1], [WINGS], random.Random(1))
    assert _tiles(deal.slots()) == [(0, 0), (2, 0)]


def test_a_tie_takes_the_cheaperslot_at() -> None:
    slots = [slot_at(0, 4, 40, 0), slot_at(1, 4, 30, 1), slot_at(2, 4, 50, 1)]
    deal = deal_decider(slots, [0, 1], [WINGS], random.Random(1))
    assert _tiles(deal.slots()) == [(0, 0), (1, 0)]


def test_no_dealable_kind_gives_an_empty_deal() -> None:
    deal = deal_decider([slot_at(0, 4, 40, 0)], [0], [], random.Random(1))
    assert deal.ident is None and deal.seats == () and deal.why == NO_KIND


def test_the_same_stream_draws_the_same_kind() -> None:
    slots = [slot_at(0, 4, 40, 0)]
    kinds = {deal_decider(slots, [0], [BLADE, WINGS], random.Random(s)).ident for s in range(30)}
    assert kinds == {WINGS, BLADE}
    one = deal_decider(slots, [0], [BLADE, WINGS], random.Random(7))
    assert one == deal_decider(slots, [0], [WINGS, BLADE], random.Random(7))
