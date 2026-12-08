"""The town account: the gold each seat can have by a given day, counting resources as gold.

A mine pays its yield each day after the seat reaches it. A neutral town pays a town
hall's gold each day after the seat reaches it, and a seat's own home town counts for nothing but
the resources of its dated pays, each counted at its gold on its day for that seat alone.
A resource pile, a chest, a campfire and a gold box pay once on the day it is reached.
The plan that deals the piles and the report that reads the finished map both price through
this module, so they price alike. An object counts
for the seats that reach it first, the same tie rule as `claimed`."""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Guard, MapState, Payload, Pile, Reward, Town
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.placement.keeper import keeper_strength
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.claimed import seat_days
from vcmi_mapgen.core.reading.effort import Reach

ACCOUNT_DAYS = (14, 28, 40)
HORIZON = 40
MINE = "from-mine"
PILE = "from-pile"
PICKUP = "from-pickup"
TOWN = "from-town"
PAY = "from-pay"
TOWN_GOLD = 1000
"""The gold a neutral town pays a day, a town hall's pay, set after three computer games to day
28 on seeds 3, 7 and 8."""
CITY_HALL_BUILDING = 12
CITY_HALL_DAILY = 1000
"""VCMI City Hall building id and its daily gold gain above a standard Town Hall."""
GOLD_PER: Mapping[Resource, int] = {
    Resource.WOOD: 250,
    Resource.ORE: 250,
    Resource.MERCURY: 500,
    Resource.SULFUR: 500,
    Resource.CRYSTAL: 500,
    Resource.GEMS: 500,
    Resource.GOLD: 1,
}
MARKET_RATE_CAP = 0.5
"""Hard cap on VCMI marketplace sell effectiveness (IMarket::getOffer at 9+ marketplaces)."""
TRADING_POST_MARKETS = 5
"""Fixed marketplace efficiency of a map Trading Post (config/objects/markets.json)."""
BUILD_DEMAND_AT_40: Mapping[Resource, int] = {
    Resource.WOOD: 90,
    Resource.ORE: 90,
    Resource.MERCURY: 30,
    Resource.SULFUR: 30,
    Resource.CRYSTAL: 30,
    Resource.GEMS: 30,
}
"""Per-town non-gold resource units needed across days 1 to 40 (H3 BUILDING.TXT); units within
demand carry full base price while surplus liquidates at the marketplace sell rate."""


def market_rate(day: int, markets: int | None = None) -> float:
    """VCMI marketplace sell effectiveness min((m + 1) / 20, 0.5) by checkpoint day or market
    count: 0.10 at day 14 (1 market), 0.20 at day 28 (3 markets), 0.30 at day 40 (5 markets)."""
    if markets is None:
        m = 1 if day <= ACCOUNT_DAYS[0] else 3 if day <= ACCOUNT_DAYS[1] else TRADING_POST_MARKETS
    else:
        m = max(0, markets)
    return min((m + 1) / 20.0, MARKET_RATE_CAP)


def demand_gold(resource: Resource, day: int) -> int:
    """Base-price gold of the build-demand units of ``resource`` by ``day``, 0 for gold."""
    units = BUILD_DEMAND_AT_40.get(resource, 0)
    if units <= 0 or resource not in GOLD_PER:
        return 0
    scaled = round(units * min(1.0, max(day, 1) / HORIZON))
    return scaled * GOLD_PER[resource]


@dataclass(frozen=True, slots=True)
class Income:
    """What one object pays a seat: ``once`` gold on the day it is reached and ``daily`` gold
    each day after, with the days each seat needs to reach it, None for a seat that never
    does. ``kind`` is MINE, TOWN (a neutral town), PILE, PICKUP or PAY (a pay of a seat's home
    town). ``resource`` tags non-gold resources for two-tier market valuation."""

    once: int
    daily: int
    days: tuple[int | None, ...]
    kind: str
    resource: Resource = Resource.GOLD


def plain_gold(catalog: Catalog, resource: Resource | None) -> int:
    """The gold of a pile of ``resource`` at the mean of the amounts the game rolls. For None,
    the random pile, the mean of that figure over every resource that has a price."""
    amounts = catalog.pile_amounts()
    if resource is None:
        figures = [plain_gold(catalog, r) for r in GOLD_PER if r in amounts]
        return round(statistics.fmean(figures)) if figures else 0
    if resource not in GOLD_PER or resource not in amounts:
        return 0
    return round(statistics.fmean(amounts[resource]) * GOLD_PER[resource])


def _pile_gold(catalog: Catalog, kind: str, payload: Payload | None, plain: bool) -> int:
    resource = catalog.pile_resource(kind)
    if isinstance(payload, Pile) and not plain and resource is not None and resource in GOLD_PER:
        return payload.amount * GOLD_PER[resource]
    return plain_gold(catalog, resource)


def _pay(
    catalog: Catalog, o_kind: str, purpose: str, payload: Payload | None, plain: bool
) -> tuple[int, int, str, Resource] | None:
    if (found := catalog.mine_yield(o_kind)) is not None:
        resource, amount = found
        return (0, amount * GOLD_PER[resource], MINE, resource) if resource in GOLD_PER else None
    if purpose == Purpose.TOWN:
        return 0, TOWN_GOLD, TOWN, Resource.GOLD
    if purpose == Purpose.RESOURCE_PILE:
        res = catalog.pile_resource(o_kind) or Resource.GOLD
        return _pile_gold(catalog, o_kind, payload, plain), 0, PILE, res
    if isinstance(payload, Reward | Guard) and payload.gold > 0:
        return payload.gold, 0, PICKUP, Resource.GOLD
    if (gold := catalog.pickup_gold(o_kind)) > 0:
        return gold, 0, PICKUP, Resource.GOLD
    return None


def home_days(days: int, seat: int, seats: int) -> tuple[int | None, ...]:
    """The day of a pay of the home town of ``seat`` for each of ``seats``, None for the others."""
    return tuple(days if i == seat else None for i in range(seats))


def _home_pays(state: MapState, seats: int) -> list[Income]:
    out: list[Income] = []
    for seat, home in enumerate(state.player_towns):
        if not isinstance(home.payload, Town):
            continue
        for pay in home.payload.pay:
            days = home_days(pay.day, seat, seats)
            for kind, n in pay.resources:
                res = Resource(kind)
                worth = n * GOLD_PER[res]
                if worth > 0:
                    out.append(Income(worth, 0, days, PAY, res))
            if CITY_HALL_BUILDING in pay.buildings:
                out.append(Income(0, CITY_HALL_DAILY, days, PAY, Resource.GOLD))
    return out


def town_incomes(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[Reach],
    ladder: Ladder,
    plain: bool = False,
) -> list[Income]:
    """One income per mine, neutral town, resource pile, chest, campfire and gold box some seat
    of ``maps`` reaches. A seat's home town, one of ``state.player_towns``, pays nothing but the
    resources of its `TownPay` entries. A pile carrying a `Pile` pays that amount unless ``plain``
    is set, which prices every pile at the mean the game rolls and leaves the home pays out."""
    out: list[Income] = []
    homes = {(h.level, h.x, h.y) for h in state.player_towns}
    for o in state.objs:
        if (o.level, o.x, o.y) in homes:
            continue
        pay = _pay(catalog, o.kind, o.purpose, o.payload, plain)
        if pay is None:
            continue
        days = seat_days(maps, o, ladder, keeper_strength(catalog, o))
        if any(d is not None for d in days):
            out.append(Income(pay[0], pay[1], days, pay[2], pay[3]))
    return out if plain else [*out, *_home_pays(state, len(maps))]


def town_account(
    incomes: Sequence[Income],
    day: int,
    seats: int = 0,
    markets: Sequence[int] | None = None,
) -> tuple[int, ...]:
    """Per seat, the gold of the incomes it reaches first by ``day``: ``once`` plus ``daily``
    for each day after its first reach. Gold counts at face value; each non-gold resource counts
    at full base price up to its build-demand cap and at VCMI's marketplace sell rate beyond it."""
    count = max([seats, *(len(i.days) for i in incomes)])
    gold = [0] * count
    raw_res: list[dict[Resource, int]] = [{} for _ in range(count)]
    for income in incomes:
        reached = [d for d in income.days if d is not None]
        if not reached or min(reached) > day:
            continue
        first = min(reached)
        amount = income.once + income.daily * (day - first)
        for seat, d in enumerate(income.days):
            if d != first:
                continue
            if income.resource is Resource.GOLD:
                gold[seat] += amount
            else:
                raw_res[seat][income.resource] = raw_res[seat].get(income.resource, 0) + amount
    for seat in range(count):
        m = markets[seat] if markets is not None and seat < len(markets) else None
        rate = market_rate(day, m)
        for res, amount in raw_res[seat].items():
            cap = demand_gold(res, day)
            within = min(amount, cap)
            surplus = max(0, amount - cap)
            gold[seat] += within + round(surplus * rate)
    return tuple(gold)


def share(per_seat: Sequence[int | float]) -> float | None:
    """The weakest seat over the strongest, None when the strongest has nothing."""
    if not per_seat or max(per_seat) <= 0:
        return None
    return min(per_seat) / max(per_seat)
