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
from vcmi_mapgen.core.reading.army import PAY_LEVELS

FAIR_FLOORS: Final[Mapping[int, float]] = {2: 0.5, 3: 0.5, 4: 0.4}
MANY_SEATS_FLOOR: Final = 0.33
PILLAR_RATIO: Final = 0.75
PAY_DAYS: Final = (8, 15, 22, 29, 36)
GOLD: Final = "gold"
EPSILON: Final = 1e-9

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
    kinds = market.lacking or (GOLD,)
    return {kind: _units(worth / len(kinds), market.prices[kind]) for kind in kinds}


def _creature_units(strength: float, market: Market) -> tuple[int, ...]:
    share = strength / len(PAY_LEVELS)
    return tuple(_units(share, s) if s > 0 else 0 for s in market.strengths)


def town_pays(owed_seat: Owed, market: Market) -> tuple[TownPay, ...]:
    """The pays of one seat's home town on PAY_DAYS. The resources owed so far are spread over
    the kinds the seat lacks, gold when none, and the creatures owed over the three levels, each
    bought in whole units rounded up on the total owed so far, so a pay holds what the total
    holds beyond the pays before it and the rounding never adds up past one unit. A pay with
    neither is left out, and the first pay that holds creatures raises the dwellings of levels
    1 to 3."""
    out: list[TownPay] = []
    raised = False
    worth = strength = 0.0
    bought: dict[str, int] = {}
    counted = (0,) * len(PAY_LEVELS)
    for day, add_worth, add_strength in zip(
        PAY_DAYS,
        pay_amounts(owed_seat.resources),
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
        if not resources and not any(creatures):
            continue
        held = bool(any(creatures))
        raises = PAY_LEVELS if held and not raised else ()
        raised = raised or held
        out.append(TownPay(day, resources, creatures if held else (), raises))
    return tuple(out)
