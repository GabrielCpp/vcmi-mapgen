"""The seat plan: what each seat is dealt, made by the loot step once its guards stand.

A seat forecast under the mean town account gets richer resource piles and a seat over the
mean leaner ones. The aim is the mean account over days 14, 28 and 40. The plan reads the
effort of each seat to every tile, so it never reads a finished map and no later step writes
to it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.pile import deal_pile
from vcmi_mapgen.core.placement.power import POINT_POWER
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.placement.rewards import ARMY_LEAST
from vcmi_mapgen.core.planning.zone_plan import PlanLevel
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.priors.gameplay import GameplayStats
from vcmi_mapgen.core.reading.accounts import (
    ACCOUNT_DAYS,
    HORIZON,
    MINE,
    TOWN,
    plain_gold,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.army import army_incomes
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.hero import held_incomes, hero_incomes

PILE_FILL = 3.6
"""The piles a seat reaches first hold this many times the open-field scatter's density, read on
seeds 1 to 8 at size 72 with four seats."""
SCATTER_FILL = 1.0
"""The piles the scatter step adds on a seat's first tiles, in times the open-field scatter's
density: the least of 13 maps, seeds 1 to 8 at size 72 with four seats, 1 and 2 at size 108
with six and 1 to 3 at size 36 with two. Their median is 1.8 and one seat's land held 2.5,
since the scatter places between a third and all of the piles it aims for. The pay of a home
town counts the least, so a miss most often pays a short seat more than its gap."""
LEAN = 0.75
RICH = 3.0
HUT_CAP = 16000
ARMY_CAP = 24000
CAP_SHARE = 0.40

type Grid = Sequence[Sequence[int]]


@dataclass(frozen=True, slots=True)
class SeatPlan:
    """What each seat is dealt, made by the loot step once its guards stand. No later step
    writes to it. ``mines`` holds one row per day of ACCOUNT_DAYS, each the account of the mines
    and the neutral towns of every seat, and ``factor`` aims each seat at the mean account over
    those days. ``hero`` holds one row per day of ACCOUNT_DAYS, each the hero account of every
    seat, with the prize slots the places hold counted at their fallback artifact, and ``owed``
    the hero power the seer hut bound to each seat pays. ``army`` holds the same rows for the
    army account, with ``army_owed`` the army strength the boxes and the joining stack on each
    seat's land pay."""

    first: Mapping[int, Grid] = field(default_factory=dict[int, Grid])
    mines: tuple[tuple[int, ...], ...] = ()
    piles: tuple[float, ...] = ()
    factor: tuple[float, ...] = ()
    hero: tuple[tuple[int, ...], ...] = ()
    owed: tuple[int, ...] = ()
    army: tuple[tuple[int, ...], ...] = ()
    army_owed: tuple[int, ...] = ()

    def seat_at(self, level: int, x: int, y: int) -> int | None:
        """The seat forecast to reach the tile first within the horizon, None where no seat
        does or two tie."""
        grid = self.first.get(level)
        if grid is None or not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
            return None
        seat = grid[y][x]
        return seat if seat >= 0 else None

    def factor_at(self, level: int, x: int, y: int) -> float:
        """The factor the piles on the tile take, 1.0 where no seat is first."""
        seat = self.seat_at(level, x, y)
        return 1.0 if seat is None or seat >= len(self.factor) else self.factor[seat]


@dataclass(frozen=True, slots=True)
class ForecastZone:
    """One zone as the pile forecast reads it: its level, its tiles and the piles its terrain
    holds per tile."""

    level: int
    tiles: frozenset[Tile]
    density: float


@dataclass(frozen=True, slots=True)
class Forecast:
    """What the plan forecasts from besides the map: the zones with their pile density and the
    prize slots the places hold back for the set dealer."""

    zones: tuple[ForecastZone, ...]
    held: tuple[HeldPrize, ...] = ()


def forecast_zones(levels: Mapping[int, PlanLevel], gameplay: GameplayStats) -> list[ForecastZone]:
    """Every zone of ``levels`` with the pile density its terrain's statistics give, the one
    `place_scatter` draws from."""
    out: list[ForecastZone] = []
    for level, plan in sorted(levels.items()):
        for _zid, zone in sorted(plan.zones.items()):
            st = gameplay.get(zone.terrain)
            if st is not None:
                density = st.counts.get(Purpose.RESOURCE_PILE, 0) / max(st.tiles, 1)
                out.append(ForecastZone(level, zone.ts, density))
    return out


def first_seats(maps: Sequence[EffortMap], horizon: int) -> dict[int, Grid]:
    """Per level, read [y][x], the seat with the least total days to the tile when that total
    is at most ``horizon`` and no other seat has the same total, -1 elsewhere."""
    if not maps:
        return {}
    flat = maps[0].flat
    totals = np.stack([em.totals() for em in maps])
    best = cast("NDArray[np.float64]", np.min(totals, axis=0))
    same = cast("NDArray[np.bool_]", totals == best)
    ties = cast("NDArray[np.int64]", np.count_nonzero(same, axis=0))
    nearest = cast("NDArray[np.int64]", totals.argmin(axis=0))
    sole = cast("NDArray[np.bool_]", (ties == 1) & (best <= horizon))
    chosen = cast("NDArray[np.int64]", np.where(sole, nearest, -1))
    grids = cast("list[list[list[int]]]", chosen.reshape(-1, flat.size, flat.size).tolist())
    return dict(zip(flat.levels, grids, strict=True))


def pile_forecast(
    zones: Iterable[ForecastZone], first: Mapping[int, Grid], seats: int, plain: int
) -> tuple[float, ...]:
    """Per seat, the expected gold of the plain piles on the tiles it is first on. A zone holds
    its terrain's pile density times its tile count times PILE_FILL piles, shared by the
    fraction of all its tiles each seat is first on, so land no seat reaches first holds the
    piles the game rolls."""
    out = [0.0] * seats
    for zone in zones:
        grid = first.get(zone.level)
        if grid is None or not zone.tiles:
            continue
        expected = zone.density * len(zone.tiles) * PILE_FILL * plain
        for x, y in zone.tiles:
            seat = grid[y][x]
            if seat >= 0:
                out[seat] += expected / len(zone.tiles)
    return tuple(out)


def pile_factors(mines: Sequence[Sequence[int]], piles: Sequence[float]) -> tuple[float, ...]:
    """Per seat, the factor that brings its forecast account ``mines + piles`` to the mean over
    seats, averaged over the days of ``mines``, one row per day of ACCOUNT_DAYS. The factor is
    held between LEAN and RICH, and is 1.0 for a seat with no piles, when fewer than two seats
    play or when there are no rows."""
    if len(piles) < 2 or not mines:
        return (1.0,) * len(piles)
    gap = [0.0] * len(piles)
    for row in mines:
        account = [m + p for m, p in zip(row, piles, strict=True)]
        mean = sum(account) / len(account)
        for seat, a in enumerate(account):
            gap[seat] += (mean - a) / len(mines)
    return tuple(
        1.0 if p <= 0 else min(RICH, max(LEAN, 1 + g / p)) for g, p in zip(gap, piles, strict=True)
    )


def _reached(mine: NDArray[np.bool_], totals: NDArray[np.float64]) -> tuple[float, ...]:
    tiles = int(np.count_nonzero(mine))
    if tiles == 0:
        return (0.0,) * len(ACCOUNT_DAYS)
    return tuple(int(np.count_nonzero(mine & (totals <= day))) / tiles for day in ACCOUNT_DAYS)


def scatter_forecast(plan: SeatPlan, maps: Sequence[EffortMap]) -> tuple[tuple[float, ...], ...]:
    """One row per day of ACCOUNT_DAYS: per seat, the gold of the piles the scatter step is
    forecast to add on the tiles the seat is first on, as the seat's factor deals them. The
    seat's forecast piles at SCATTER_FILL are spread evenly over those tiles, and a day counts
    the tiles the seat reaches by it."""
    seats = len(plan.piles)
    if not maps or not plan.first:
        return tuple((0.0,) * seats for _ in ACCOUNT_DAYS)
    grids = [plan.first[level] for level in maps[0].flat.levels]
    first = cast("NDArray[np.int64]", np.array(grids).reshape(-1))
    shares = [_reached(np.equal(first, seat), maps[seat].totals()) for seat in range(seats)]
    whole = [p / PILE_FILL * SCATTER_FILL * f for p, f in zip(plan.piles, plan.factor, strict=True)]
    return tuple(
        tuple(w * share[i] for w, share in zip(whole, shares, strict=True))
        for i in range(len(ACCOUNT_DAYS))
    )


def seat_gap(rows: Sequence[Sequence[int]]) -> tuple[float, ...]:
    """Per seat, the mean over the days of ``rows`` of the mean account over seats less the
    seat's account, one row per day of ACCOUNT_DAYS. Empty when there are no rows."""
    if not rows:
        return ()
    gap = [0.0] * len(rows[0])
    for row in rows:
        mean = sum(row) / len(row)
        for seat, account in enumerate(row):
            gap[seat] += (mean - account) / len(rows)
    return tuple(gap)


def _mean_account(rows: Sequence[Sequence[int]]) -> float:
    if not rows or not rows[0]:
        return 0.0
    return sum(sum(row) / len(row) for row in rows) / len(rows)


def hero_owed(rows: Sequence[Sequence[int]]) -> tuple[int, ...]:
    """Per seat, the hero power its bound hut pays: its gap to the mean account, 0 for a seat
    under POINT_POWER of it, capped at max(HUT_CAP, CAP_SHARE * mean account)."""
    cap = max(HUT_CAP, round(CAP_SHARE * _mean_account(rows)))
    return tuple(0 if g < POINT_POWER else min(cap, round(g)) for g in seat_gap(rows))


def army_owed(rows: Sequence[Sequence[int]]) -> tuple[int, ...]:
    """Per seat, the army strength its boxes and joining stack pay: its gap to the mean account,
    0 for a seat under ARMY_LEAST of it, capped at max(ARMY_CAP, CAP_SHARE * mean account)."""
    cap = max(ARMY_CAP, round(CAP_SHARE * _mean_account(rows)))
    return tuple(0 if g < ARMY_LEAST else min(cap, round(g)) for g in seat_gap(rows))


def seat_plan(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[EffortMap],
    ladder: Ladder,
    forecast: Forecast,
) -> SeatPlan:
    """The plan for the map as it stands once the loot step's guards stand. The ``mines`` rows count
    the mines and the neutral towns, whatever piles and pickups already stand. The ``hero`` rows
    count what ``state`` holds and the slots of ``forecast.held`` at their fallback artifact, so a
    hut bound to a seat is not in them. The ``army`` rows count what ``state`` holds."""
    first = first_seats(maps, HORIZON)
    incomes = [i for i in town_incomes(catalog, state, maps, ladder) if i.kind in (MINE, TOWN)]
    mines = tuple(town_account(incomes, day, len(maps)) for day in ACCOUNT_DAYS)
    piles = pile_forecast(forecast.zones, first, len(maps), plain_gold(catalog, None))
    heroes = hero_incomes(catalog, state, maps, ladder)
    heroes += held_incomes(catalog, forecast.held, maps, ladder)
    hero = tuple(town_account(heroes, day, len(maps)) for day in ACCOUNT_DAYS)
    fighters = army_incomes(catalog, state, maps, ladder)
    army = tuple(town_account(fighters, day, len(maps)) for day in ACCOUNT_DAYS)
    factor = pile_factors(mines, piles)
    return SeatPlan(first, mines, piles, factor, hero, hero_owed(hero), army, army_owed(army))


def deal_piles(
    catalog: Catalog,
    plan: SeatPlan,
    objs: Iterable[PlacedObject],
    pool: Sequence[Identity],
    seed: int,
) -> None:
    """Deal each pile of ``objs`` that stands on a seat's land the factor of that seat. Every
    land terrain offers the same piles, so one ``pool`` serves every tile."""
    for o in objs:
        if plan.seat_at(o.level, o.x, o.y) is not None:
            deal_pile(catalog, o, plan.factor_at(o.level, o.x, o.y), pool, seed)
