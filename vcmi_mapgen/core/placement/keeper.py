"""The own guard of a prize: the stack set on a pickup itself, sized to what the front guard
leaves short of the prize's price."""

import math
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Keeper, PlacedObject, Reward, Scroll
from vcmi_mapgen.core.placement.late import LATE_DAY, is_late
from vcmi_mapgen.core.placement.power import BIG, SPLIT, power, price
from vcmi_mapgen.core.placement.stack import Stacks

LEAST_SHARE = 0.5
DECIDER_DAY = 42


@dataclass(frozen=True, slots=True)
class Keepers:
    """Gives a prize its own guard. `front` is the strength of the guard a walking hero meets
    before the prize, 0 when none stands. The guards meet as the root of the sum of their
    squares, so the own guard makes up what the front guard leaves short of the price. A
    big prize keeps at least `SPLIT` of its price in its own guard. A decider is always big and
    costs at least the strength of the guard that holds it until day `DECIDER_DAY`. A late
    prize is always big too and costs at least the guard that holds it until `LATE_DAY`. An own
    guard under half the price is not written."""

    stacks: Stacks
    front: float = 0.0

    def of(self, catalog: Catalog, obj: PlacedObject) -> Keeper | None:
        """The stack to set on `obj`, None when it needs none."""
        prize = power(catalog, obj.kind, obj.payload)
        held = self._held(catalog, obj)
        cost = max(price(prize), held)
        if cost <= 0:
            return None
        need = math.sqrt(max(0.0, cost**2 - self.front**2))
        if prize >= BIG or held > 0:
            need = max(need, SPLIT * cost)
        if need < LEAST_SHARE * cost:
            return None
        return self.stacks.keep(catalog, need, (obj.x, obj.y))

    def _held(self, catalog: Catalog, obj: PlacedObject) -> float:
        """The strength a decider or a late prize must be held with, 0 for any other."""
        held = 0.0
        if obj.kind in {i.kind for i in catalog.deciders()}:
            held = self.stacks.dated(DECIDER_DAY)
        if is_late(catalog, obj.kind, obj.payload):
            held = max(held, self.stacks.holding(LATE_DAY))
        return held


def keeper_of(obj: PlacedObject) -> Keeper | None:
    """The own guard set on ``obj``, on the pickup itself or inside the box."""
    match obj.payload:
        case Keeper() as keeper:
            return keeper
        case Reward(keeper=keeper) | Scroll(keeper=keeper):
            return keeper
        case _:
            return None


def keeper_strength(catalog: Catalog, obj: PlacedObject) -> float:
    """The strength of the guard ``obj`` keeps: its own guard or the garrison inside it, the
    larger, 0 when it has none."""
    keeper = keeper_of(obj)
    own = 0.0 if keeper is None else catalog.creature_strength(keeper.creature) * keeper.count
    return max(own, catalog.garrison(obj.kind))
