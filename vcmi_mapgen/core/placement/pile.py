"""One resource pile dealt to a seat: a fixed kind and the amount the plan sets."""

from __future__ import annotations

import random
from collections.abc import Sequence

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, Pile, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose

SALT = 0x51CE


def deal_pile(
    catalog: Catalog, o: PlacedObject, factor: float, pool: Sequence[Identity], seed: int
) -> None:
    """Fix the resource of the pile ``o`` and set its amount to ``factor`` times one of the
    plain amounts the game rolls. A random pile takes the identity of a fixed pile from
    ``pool`` first, and stays as it is when ``pool`` holds none of the drawn resource. A pile
    that carries a payload is left alone. The draw depends on ``seed`` and the tile alone, so
    no other random stream moves. The object changes in place, so the cover index that holds
    it keeps its footprint."""
    if o.purpose != Purpose.RESOURCE_PILE or o.payload is not None:
        return
    amounts = catalog.pile_amounts()
    rng = random.Random(seed ^ (o.x * 73856093) ^ (o.y * 19349663) ^ (o.level * 83492791) ^ SALT)
    resource = catalog.pile_resource(o.kind)
    if resource is None:
        resource = rng.choice(sorted(amounts))
        fixed = next((i for i in pool if catalog.pile_resource(i.kind) is resource), None)
        if fixed is None:
            return
        o.kind, o.footprint = fixed.kind, fixed.footprint
    if resource not in amounts:
        return
    o.payload = Pile(max(1, round(factor * rng.choice(amounts[resource]))))
