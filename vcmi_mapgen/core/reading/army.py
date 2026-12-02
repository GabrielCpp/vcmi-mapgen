"""The army account: the army strength each seat can have by a given day, read from the
dwellings, boxes, seer huts and joining stacks of a map.

It prices through `Catalog.creature_strength`, `Catalog.dwelling_week` and `Catalog.dwelling_one`,
and counts through `Income` and `town_account`, so the plan and the report read alike. A dwelling
pays one week's creatures on the day a seat reaches it and a seventh of that each day after. A
random dwelling tied to a seat's home town pays that seat one more creature of its top level a
week. A box, a hut and a joining stack pay once. A hut bound to a seat and a gift event pay that
seat alone, as in the hero account."""

from __future__ import annotations

from collections.abc import Sequence

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Dwelling, Gift, Joiner, MapState, PlacedObject, Quest, Reward
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.accounts import Income
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.ground import purpose_of
from vcmi_mapgen.core.reading.hero import (
    BOX,
    EVENT,
    HUT,
    asked_artifacts,
    is_bound,
    only_seat,
    payer_days,
)

DWELLING = "from-dwelling"
JOIN = "from-join"
WEEK = 7


def _creatures(catalog: Catalog, reward: Reward) -> int:
    return sum(catalog.creature_strength(c) * n for c, n in reward.creatures)


def _once(catalog: Catalog, payload: object) -> tuple[int, str] | None:
    match payload:
        case Quest(reward=reward):
            return _creatures(catalog, reward), HUT
        case Gift(reward=reward):
            return _creatures(catalog, reward), EVENT
        case Reward():
            return _creatures(catalog, payload), BOX
        case Joiner(creature=creature, count=count):
            return catalog.creature_strength(creature) * count, JOIN
        case _:
            return None


def _home_seat(state: MapState, town: tuple[int, int, int]) -> int | None:
    for seat, home in enumerate(state.player_towns):
        if (home.x, home.y, home.level) == town:
            return seat
    return None


def _recruits(catalog: Catalog, o: PlacedObject) -> bool:
    return purpose_of(catalog, o) == Purpose.DWELLING and catalog.dwelling_week(o.kind) > 0


def _dwelling_incomes(
    catalog: Catalog, state: MapState, o: PlacedObject, days: tuple[int | None, ...]
) -> list[Income]:
    week = catalog.dwelling_week(o.kind)
    out = [Income(week, week // WEEK, days, DWELLING)]
    one = catalog.dwelling_one(o.kind)
    seat = _home_seat(state, o.payload.town) if isinstance(o.payload, Dwelling) else None
    if seat is not None and one > 0 and days[seat] is not None:
        out.append(Income(one, one // WEEK, only_seat(days, seat), DWELLING))
    return out


def army_incomes(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[EffortMap],
    ladder: Ladder,
    with_bound: bool = True,
) -> list[Income]:
    """One income per dwelling, box, seer hut, gift and joining stack some seat of ``maps``
    reaches, each of the army strength it gives. A hut bound to a seat and a gift are left out
    when ``with_bound`` is False."""
    asked = asked_artifacts(catalog, state)
    out: list[Income] = []
    for o in state.objs:
        if is_bound(o.payload) and not with_bound:
            continue
        found = _once(catalog, o.payload)
        if found is None and not _recruits(catalog, o):
            continue
        days = payer_days(catalog, maps, ladder, o, asked)
        if not any(d is not None for d in days):
            continue
        if found is None:
            out.extend(_dwelling_incomes(catalog, state, o, days))
        elif found[0] > 0:
            out.append(Income(found[0], 0, days, found[1]))
    return out
