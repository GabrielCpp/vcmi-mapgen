"""The pay of the seats' home towns: what each seat is still owed after the loot step's objects
stand, set as the pay of its town. It reads what stands and forecasts only the piles the scatter
step adds later."""

from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState, Town, TownPay
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.planning.seat_plan import SeatPlan, scatter_forecast
from vcmi_mapgen.core.planning.town_pay import Market, owed, town_pays
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.accounts import (
    ACCOUNT_DAYS,
    CITY_HALL_BUILDING,
    CITY_HALL_DAILY,
    GOLD_PER,
    HORIZON,
    Income,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.army import army_incomes, level_strengths
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.hero import held_incomes, hero_incomes

PRICES = {str(resource): gold for resource, gold in GOLD_PER.items()}


@dataclass(frozen=True, slots=True)
class Reach:
    """The effort map of each seat, in the order of the players' towns, and the ladder that
    prices a guard in days, the ones the seat plan read."""

    maps: Sequence[EffortMap]
    ladder: Ladder


@dataclass(frozen=True, slots=True)
class PayDecision:
    """One pay of a seat's home town: the day, the resources and the creature counts per town
    level, the gold the resources stand for and the army strength the creatures stand for."""

    seat: int
    day: int
    resources: tuple[tuple[str, int], ...]
    creatures: tuple[int, ...]
    worth: int
    strength: int


def _rows(incomes: Sequence[Income], seats: int) -> tuple[tuple[int, ...], ...]:
    return tuple(town_account(incomes, day, seats) for day in ACCOUNT_DAYS)


def town_rows(
    catalog: Catalog, state: MapState, plan: SeatPlan, reach: Reach
) -> tuple[tuple[float, ...], ...]:
    """One row per day of ACCOUNT_DAYS: per seat, the town account of what stands in ``state``,
    its piles as dealt, plus the piles the scatter step is forecast to add."""
    stands = _rows(town_incomes(catalog, state, reach.maps, reach.ladder), len(reach.maps))
    later = scatter_forecast(plan, reach.maps)
    return tuple(
        tuple(a + b for a, b in zip(stand, more, strict=True))
        for stand, more in zip(stands, later, strict=True)
    )


def lacking(catalog: Catalog, state: MapState, plan: SeatPlan, seats: int) -> list[tuple[str, ...]]:
    """Per seat, the kinds of mine among wood, ore, mercury, sulfur, crystal and gems that no
    mine on a tile the seat is first on yields."""
    names = [str(r) for r in GOLD_PER if r != Resource.GOLD]
    held: list[set[str]] = [set() for _ in range(seats)]
    for o in state.objs:
        found = catalog.mine_yield(o.kind)
        seat = plan.seat_at(o.level, o.x, o.y)
        if found is not None and seat is not None and seat < seats:
            held[seat].add(str(found[0]))
    return [tuple(n for n in names if n not in have) for have in held]


def _set_pay(state: MapState, seat: int, pays: tuple[TownPay, ...]) -> None:
    home = state.player_towns[seat]
    for o in (home, *state.objs):
        if (o.x, o.y, o.level) == (home.x, home.y, home.level) and isinstance(o.payload, Town):
            o.payload = Town(pays)


def _decision(seat: int, pay: TownPay, strengths: Sequence[int]) -> PayDecision:
    worth = sum(n * PRICES[kind] for kind, n in pay.resources)
    if CITY_HALL_BUILDING in pay.buildings:
        worth += CITY_HALL_DAILY * max(0, HORIZON - pay.day)
    strength = sum(n * s for n, s in zip(pay.creatures, strengths, strict=False))
    return PayDecision(seat, pay.day, pay.resources, pay.creatures, worth, strength)


def pay_home_towns(
    catalog: Catalog,
    state: MapState,
    plan: SeatPlan,
    reach: Reach,
    held: Sequence[HeldPrize],
) -> tuple[PayDecision, ...]:
    """Set the pay of each seat's home town to what the seat is still owed. The town, hero and
    army rows are the accounts of ``state`` with the loot step's objects in it, the town rows with
    the scatter step's piles forecast on top and ``held`` counted at their fallback artifact. A
    seat that is owed nothing keeps its town as it stands."""
    seats = len(reach.maps)
    maps, ladder = reach.maps, reach.ladder
    heroes = [
        *hero_incomes(catalog, state, maps, ladder),
        *held_incomes(catalog, held, maps, ladder),
    ]
    owing = owed(
        town_rows(catalog, state, plan, reach),
        _rows(heroes, seats),
        _rows(army_incomes(catalog, state, maps, ladder), seats),
    )
    missing = lacking(catalog, state, plan, seats)
    strengths = level_strengths(catalog)
    out: list[PayDecision] = []
    for seat, owes in enumerate(owing):
        pays = town_pays(owes, Market(missing[seat], PRICES, strengths))
        if pays:
            _set_pay(state, seat, pays)
            out.extend(_decision(seat, pay, strengths) for pay in pays)
    return tuple(out)
