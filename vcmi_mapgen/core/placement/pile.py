"""One resource pile dealt to a seat: a fixed kind and the amount the plan sets."""

from __future__ import annotations

import random
from collections.abc import Sequence

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, Pile, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource

SALT = 0x51CE
NON_GOLD_RICH = 1.35
GOLD_BIAS_FACTOR = 1.25
GOLD_BIAS_WEIGHT = 3.0


def _pick_resource(rng: random.Random, choices: Sequence[Resource], factor: float) -> Resource:
    if factor >= GOLD_BIAS_FACTOR and Resource.GOLD in choices:
        weights = [GOLD_BIAS_WEIGHT if r is Resource.GOLD else 1.0 for r in choices]
        return rng.choices(choices, weights=weights, k=1)[0]
    return rng.choice(choices)


def deal_pile(
    catalog: Catalog, o: PlacedObject, factor: float, pool: Sequence[Identity], seed: int
) -> None:
    """Fix the resource of the pile ``o`` and set its amount to ``factor`` times one of the
    plain amounts the game rolls. Non-gold piles cap their upward scaling at `NON_GOLD_RICH`
    so disadvantaged seats receive liquid gold rather than market-discounted surplus, and
    random piles on seats with ``factor >= GOLD_BIAS_FACTOR`` bias toward gold. A random pile
    takes the identity of a fixed pile from ``pool`` first, and stays as it is when ``pool``
    holds none of the drawn resource. A pile that carries a payload is left alone. The draw
    depends on ``seed`` and the tile alone, so no other random stream moves. The object changes
    in place, so the cover index that holds it keeps its footprint."""
    if o.purpose != Purpose.RESOURCE_PILE or o.payload is not None:
        return
    amounts = catalog.pile_amounts()
    rng = random.Random(seed ^ (o.x * 73856093) ^ (o.y * 19349663) ^ (o.level * 83492791) ^ SALT)
    resource = catalog.pile_resource(o.kind)
    if resource is None:
        resource = _pick_resource(rng, sorted(amounts), factor)
        fixed = next((i for i in pool if catalog.pile_resource(i.kind) is resource), None)
        if fixed is None:
            return
        o.kind, o.footprint = fixed.kind, fixed.footprint
    if resource not in amounts:
        return
    applied = factor if resource is Resource.GOLD else min(factor, NON_GOLD_RICH)
    o.payload = Pile(max(1, round(applied * rng.choice(amounts[resource]))))
