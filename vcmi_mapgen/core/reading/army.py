"""The army account: the army strength each seat can have by a given day, read from the
dwellings, boxes, seer huts, joining stacks, prisons and banks of a map.

It prices through `Catalog.creature_strength`, `Catalog.dwelling_week` and `Catalog.dwelling_one`,
and counts through `Income` and `town_account`, so the plan and the report read alike. A dwelling
pays one week's creatures on the day a seat reaches it and a seventh of that each day after. A
random dwelling tied to a seat's home town pays that seat one more creature of its top level a
week. A box, a hut, a joining stack, the army of a prison and the creatures a bank rewards
on average pay once. A hut bound to a seat and a gift event pay that
seat alone, as in the hero account. The creatures of a home town's dated pays count for the
owning seat alone, each at the strength of one base creature of its level."""

from __future__ import annotations

from collections.abc import Sequence

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import (
    Dwelling,
    Gift,
    Joiner,
    MapState,
    PlacedObject,
    Prison,
    Quest,
    Reward,
    Town,
)
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.accounts import PAY, Income, home_days
from vcmi_mapgen.core.reading.effort import Reach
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
PAY_LEVELS = (1, 2, 3)
JOIN = "from-join"
PRISON = "from-prison"
BANK = "from-bank"
WEEK = 7


def _creatures(catalog: Catalog, reward: Reward) -> int:
    return sum(catalog.creature_strength(c) * n for c, n in reward.creatures)


def _once(catalog: Catalog, o: PlacedObject) -> tuple[int, str] | None:
    payload = o.payload
    match payload:
        case Quest(reward=reward):
            return _creatures(catalog, reward), HUT
        case Gift(reward=reward):
            return _creatures(catalog, reward), EVENT
        case Reward():
            return _creatures(catalog, payload), BOX
        case Joiner(creature=creature, count=count):
            return catalog.creature_strength(creature) * count, JOIN
        case Prison(army=army) if army:
            return sum(catalog.creature_strength(c) * n for c, n in army), PRISON
        case None if (worth := catalog.bank_army(o.kind)) > 0:
            return worth, BANK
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


def level_strengths(catalog: Catalog) -> tuple[int, ...]:
    """The strength of one unupgraded creature of each of PAY_LEVELS, the mean over the town
    factions."""
    return tuple(catalog.dwelling_one(catalog.random_dwelling(n).kind) for n in PAY_LEVELS)


def _home_pays(catalog: Catalog, state: MapState, seats: int) -> list[Income]:
    paid = [
        (seat, home.payload.pay)
        for seat, home in enumerate(state.player_towns)
        if isinstance(home.payload, Town) and home.payload.pay
    ]
    if not paid:
        return []
    strengths = level_strengths(catalog)
    out: list[Income] = []
    for seat, pays in paid:
        for pay in pays:
            once = sum(n * s for n, s in zip(pay.creatures, strengths, strict=False))
            if once > 0:
                out.append(Income(once, 0, home_days(pay.day, seat, seats), PAY))
    return out


def army_incomes(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[Reach],
    ladder: Ladder,
    with_bound: bool = True,
) -> list[Income]:
    """One income per dwelling, box, seer hut, gift, joining stack, prison army and creature
    bank some seat of ``maps`` reaches, each of the army strength it gives, and one income per
    pay of a home town that holds creatures. A hut bound to a seat, a gift and the home pays
    are left out when ``with_bound`` is False."""
    asked = asked_artifacts(catalog, state)
    out: list[Income] = []
    for o in state.objs:
        if is_bound(o.payload) and not with_bound:
            continue
        found = _once(catalog, o)
        if found is None and not _recruits(catalog, o):
            continue
        days = payer_days(catalog, maps, ladder, o, asked)
        if not any(d is not None for d in days):
            continue
        if found is None:
            out.extend(_dwelling_incomes(catalog, state, o, days))
        elif found[0] > 0:
            out.append(Income(found[0], 0, days, found[1]))
    return [*out, *_home_pays(catalog, state, len(maps))] if with_bound else out
