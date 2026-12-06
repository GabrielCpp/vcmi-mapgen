"""The town pay: what a seat's home town pays when its three accounts fall under the floor.

A seat holds a town account, a hero account and an army account by each date. The sum of the
three is held to a floor of the richest seat's sum, and each of the town and army accounts to
half of it. The home town pays what is still missing as resources and creatures, in five dated
pays. The hero account no town can pay, so it enters through the sum alone. The arithmetic here
reads plain numbers and never the catalog."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from vcmi_mapgen.core.model import TownPay
from vcmi_mapgen.core.reading.accounts import ACCOUNT_DAYS, CITY_HALL_BUILDING, CITY_HALL_DAILY
from vcmi_mapgen.core.reading.army import PAY_LEVELS

FAIR_FLOORS: Final[Mapping[int, float]] = {2: 0.5, 3: 0.5, 4: 0.4}
MANY_SEATS_FLOOR: Final = 0.33
PILLAR_RATIO: Final = 0.75
PAY_DAYS: Final = (8, 15, 22, 29, 36)
GOLD: Final = "gold"
EPSILON: Final = 1e-9
LACKING_CAP: Final = 2500.0
MAGE_GUILD_1: Final = 0
CITADEL: Final = 8
TOWN_HALL: Final = 11
MARKETPLACE: Final = 14
RESOURCE_SILO: Final = 15
BLACKSMITH: Final = 16
MARKET_BUILDINGS: Final = (MARKETPLACE, RESOURCE_SILO)
CITY_HALL_BUILDINGS: Final = (
    MAGE_GUILD_1,
    MARKETPLACE,
    RESOURCE_SILO,
    BLACKSMITH,
    TOWN_HALL,
    CITY_HALL_BUILDING,
)
MARKET_THRESHOLD: Final = 10_000.0
CITY_HALL_THRESHOLD: Final = 32_000.0
CITADEL_THRESHOLD: Final = 12_000.0

type Rows = Sequence[Sequence[float]]


def fair_floor(players: int) -> float:
    """The least fair share a map of ``players`` seats must reach."""
    return FAIR_FLOORS.get(players, MANY_SEATS_FLOOR)


def pillar_floor(players: int) -> float:
    """The least fair share each individual pillar (town, hero, army) must reach."""
    return round(fair_floor(players) * PILLAR_RATIO, 3)


@dataclass(frozen=True, slots=True)
class Owed:
    """What one seat's home town owes, one figure per date of the rows, each at least the one
    before: ``resources`` in gold worth and ``creatures`` in army strength."""

    resources: tuple[float, ...]
    creatures: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class Market:
    """What a pay is made of: the resource kinds the seat lacks, the gold of one unit of each
    kind, and the strength of one creature of town levels 1, 2 and 3."""

    lacking: tuple[str, ...]
    prices: Mapping[str, int]
    strengths: tuple[int, ...]


def _gap(floor: float, row: Sequence[float], seat: int) -> float:
    return max(0.0, floor * max(row) - row[seat])


def owed(town: Rows, hero: Rows, army: Rows) -> tuple[Owed, ...]:
    """Per seat, what its home town owes by each date. With ``f`` the floor of the seat count,
    the seat's gap on the town account and on the army account to ``f / 2`` of the richest seat's,
    and its gap on the sum to ``f`` of the richest seat's, leave a rest that the town pays half
    in resources and half in creatures. Nothing is owed when fewer than two seats play or when
    there are no rows."""
    if not town or len(town[0]) < 2:
        return ()
    seats = len(town[0])
    floor = fair_floor(seats)
    p_floor = pillar_floor(seats)
    total = [
        [t + h + a for t, h, a in zip(*rows, strict=True)]
        for rows in zip(town, hero, army, strict=True)
    ]
    resources = [[0.0] * len(town) for _ in range(seats)]
    creatures = [[0.0] * len(town) for _ in range(seats)]
    for date in range(len(town)):
        for seat in range(seats):
            gap_t = _gap(p_floor, town[date], seat)
            gap_a = _gap(p_floor, army[date], seat)
            rest = max(0.0, _gap(floor, total[date], seat) - gap_t - gap_a)
            resources[seat][date] = gap_t + rest / 2
            creatures[seat][date] = gap_a + rest / 2
    return tuple(Owed(_rising(resources[seat]), _rising(creatures[seat])) for seat in range(seats))


def _rising(values: Sequence[float]) -> tuple[float, ...]:
    out: list[float] = []
    for value in values:
        out.append(max(value, out[-1]) if out else value)
    return tuple(out)


def pay_amounts(cumulative: Sequence[float]) -> tuple[float, ...]:
    """The amount of each pay of PAY_DAYS, from the owed amount at days 14, 28 and 40. The first
    pay is the day-14 amount, the next two share what day 28 adds and the last two what day 40
    adds."""
    first, second, third = cumulative
    return (
        first,
        (second - first) / 2,
        (second - first) / 2,
        (third - second) / 2,
        (third - second) / 2,
    )


def _units(amount: float, price: int) -> int:
    return max(0, math.ceil(amount / price - EPSILON))


def _resource_units(worth: float, market: Market) -> dict[str, int]:
    if not market.lacking:
        return {GOLD: _units(worth, market.prices[GOLD])}
    share = min(worth / len(market.lacking), LACKING_CAP)
    out = {kind: _units(share, market.prices[kind]) for kind in market.lacking}
    spent = sum(n * market.prices[kind] for kind, n in out.items())
    if worth - spent > EPSILON:
        out[GOLD] = _units(worth - spent, market.prices[GOLD])
    return out


def _creature_units(strength: float, market: Market) -> tuple[int, ...]:
    share = strength / len(PAY_LEVELS)
    return tuple(_units(share, s) if s > 0 else 0 for s in market.strengths)


def _econ_plan(owed_resources: Sequence[float]) -> tuple[tuple[float, ...], tuple[int, ...]]:
    total = owed_resources[-1] if owed_resources else 0.0
    if total >= CITY_HALL_THRESHOLD:
        net = _rising(
            [
                max(0.0, amount - CITY_HALL_DAILY * max(0, day - PAY_DAYS[0]))
                for amount, day in zip(owed_resources, ACCOUNT_DAYS, strict=True)
            ]
        )
        return net, CITY_HALL_BUILDINGS
    if total >= MARKET_THRESHOLD:
        return tuple(owed_resources), MARKET_BUILDINGS
    return tuple(owed_resources), ()


def town_pays(owed_seat: Owed, market: Market) -> tuple[TownPay, ...]:
    """The pays of one seat's home town on PAY_DAYS. Lacking resource kinds receive up to
    `LACKING_CAP` gold worth each, with any remainder paid in liquid gold so surplus is never
    dumped into market markdown. Large resource gaps also raise a Marketplace + Resource Silo
    (>= `MARKET_THRESHOLD`) or a full City Hall chain (>= `CITY_HALL_THRESHOLD`, deducting its
    daily gold from the cash schedule), and large creature gaps raise a Citadel beside levels
    1 to 3."""
    net_resources, econ_buildings = _econ_plan(owed_seat.resources)
    citadel = (
        (CITADEL,) if owed_seat.creatures and owed_seat.creatures[-1] >= CITADEL_THRESHOLD else ()
    )
    out: list[TownPay] = []
    raised = False
    built_econ = False
    worth = strength = 0.0
    bought: dict[str, int] = {}
    counted = (0,) * len(PAY_LEVELS)
    for day, add_worth, add_strength in zip(
        PAY_DAYS,
        pay_amounts(net_resources),
        pay_amounts(owed_seat.creatures),
        strict=True,
    ):
        worth += add_worth
        strength += add_strength
        units = _resource_units(worth, market) if worth > EPSILON else {}
        resources = tuple((k, n - bought.get(k, 0)) for k, n in units.items())
        resources = tuple((k, n) for k, n in resources if n > 0)
        bought = {k: max(n, bought.get(k, 0)) for k, n in units.items()} or bought
        total = _creature_units(strength, market) if strength > EPSILON else counted
        creatures = tuple(max(0, t - c) for t, c in zip(total, counted, strict=True))
        counted = tuple(max(t, c) for t, c in zip(total, counted, strict=True))
        held = bool(any(creatures))
        day_econ = econ_buildings if econ_buildings and not built_econ else ()
        day_army = citadel if held and not raised else ()
        buildings = (*day_econ, *day_army)
        if not resources and not held and not buildings:
            continue
        raises = PAY_LEVELS if held and not raised else ()
        raised = raised or held
        built_econ = built_econ or bool(day_econ)
        out.append(TownPay(day, resources, creatures if held else (), raises, buildings))
    return tuple(out)
