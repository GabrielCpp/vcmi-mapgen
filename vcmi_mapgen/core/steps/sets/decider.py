"""The decider deal: one prize that decides a game, the same kind behind the same guard for
every seat, or none on the map."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.model import Identity
from vcmi_mapgen.core.steps.sets.deal import top_slots
from vcmi_mapgen.core.steps.sets.slots import Slot

NO_KIND = "no dealable kind"
NO_SEATS = "no seat owns a home"


@dataclass(frozen=True, slots=True)
class DeciderDeal:
    """The kind every seat takes and the slot of each seat, in seat order. Both are empty
    when the map gets none, and ``why`` then says what stopped the deal."""

    ident: Identity | None = None
    seats: tuple[tuple[int, Slot], ...] = ()
    why: str = ""

    def slots(self) -> tuple[Slot, ...]:
        return tuple(s for _, s in self.seats)


def _candidates(slots: Sequence[Slot], owners: Sequence[int], seat: int) -> list[Slot]:
    return [s for s in top_slots(slots) if owners[s.home] == seat]


def deal_decider(
    slots: Sequence[Slot],
    owners: Sequence[int],
    identities: Sequence[Identity],
    rng: random.Random,
) -> DeciderDeal:
    """One far slot per seat, all of one kind, or an empty deal. ``owners`` gives the player
    of each home index. The target is the longest walk any seat needs to reach its nearest
    far slot, and each seat takes the far slot whose walk lies nearest the target, the
    cheaper first and then the earlier slot on a tie."""
    seats = sorted(set(owners))
    if not identities:
        return DeciderDeal(why=NO_KIND)
    if not seats:
        return DeciderDeal(why=NO_SEATS)
    found = {seat: _candidates(slots, owners, seat) for seat in seats}
    lacking = [seat for seat in seats if not found[seat]]
    if lacking:
        return DeciderDeal(why=f"seat {lacking[0]} has no far slot")
    target = max(min(s.effort for s in found[seat]) for seat in seats)
    taken = tuple(
        (
            seat,
            min(
                enumerate(found[seat]),
                key=lambda p: (abs(p[1].effort - target), p[1].effort, p[0]),
            )[1],
        )
        for seat in seats
    )
    ident = rng.choice(sorted(identities, key=lambda i: str(i.subtype)))
    return DeciderDeal(ident, taken)
