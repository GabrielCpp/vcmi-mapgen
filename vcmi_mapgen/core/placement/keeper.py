"""The own guard of a prize: the stack set on a pickup itself. An artifact's stands at a level
drawn from the corpus spread of its class up to `MAX_GUARD_LEVEL`, making up only what the
front guard leaves short. Any other prize's is sized to what the front guard leaves short of
the prize's price."""

from __future__ import annotations

import math
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Keeper, PlacedObject, Reward, Scroll
from vcmi_mapgen.core.placement.late import LATE_DAY, is_late
from vcmi_mapgen.core.placement.power import BIG, SPLIT, power, price
from vcmi_mapgen.core.placement.stack import Stacks

LEAST_SHARE = 0.5


def own_need(cost: float, front: float, big: bool) -> float:
    """The strength an own guard needs so that it and a ``front`` guard together meet ``cost``:
    the root of what the front guard's square leaves short, at least `SPLIT` of ``cost`` for a
    ``big`` prize. 0.0 when that is under `LEAST_SHARE` of ``cost`` or ``cost`` is not above 0."""
    if cost <= 0:
        return 0.0
    need = math.sqrt(max(0.0, cost**2 - front**2))
    if big:
        need = max(need, SPLIT * cost)
    return 0.0 if need < LEAST_SHARE * cost else need


@dataclass(frozen=True, slots=True)
class Keepers:
    """Gives a prize its own guard. An artifact lying on the map draws a level from
    `Stacks.artifact_level` for its class up to `MAX_GUARD_LEVEL`, none at level 0, and keeps
    only what `front` leaves short. `front` is the strength of the guard a walking hero meets
    before any prize, 0 when none stands. The guards meet as the root of the sum of their
    squares, so the own guard makes up what the front guard leaves short of the price. A
    big prize keeps at least `SPLIT` of its price in its own guard. A late prize keeps on
    itself the whole guard that holds it until `LATE_DAY`, whatever stands in front, because a
    hero who flies passes the front guard. An own guard under half the price is not written."""

    stacks: Stacks
    front: float = 0.0

    def of(self, catalog: Catalog, obj: PlacedObject) -> Keeper | None:
        """The stack to set on `obj`, None when it needs none."""
        held = self._held(catalog, obj)
        tier = catalog.artifact_tier(obj.kind)
        if tier is not None:
            level = self.stacks.artifact_level(tier, (obj.x, obj.y))
            own = self.stacks.strength(level) if level > 0 else 0.0
            need = max(own_need(own, self.front, False), held)
            return self.stacks.keep(catalog, need, (obj.x, obj.y)) if need > 0 else None
        prize = power(catalog, obj.kind, obj.payload)
        cost = max(price(prize), held)
        need = max(own_need(cost, self.front, prize >= BIG), held)
        return self.stacks.keep(catalog, need, (obj.x, obj.y)) if need > 0 else None

    def _held(self, catalog: Catalog, obj: PlacedObject) -> float:
        """The strength a late prize must be held with, 0 for any other."""
        if is_late(catalog, obj.kind, obj.payload):
            return self.stacks.holding(LATE_DAY)
        return 0.0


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
