"""Each seat's development: its town, hero and army accounts added, by days 14, 28 and 40."""

from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.accounts import (
    ACCOUNT_DAYS,
    Income,
    share,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.army import army_incomes
from vcmi_mapgen.core.reading.effort import Reach
from vcmi_mapgen.core.reading.hero import hero_incomes

type Accounts = dict[int, tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class Pillars:
    """The three development accounts read separately alongside their sum."""

    town: Accounts
    hero: Accounts
    army: Accounts
    total: Accounts


def accounts_of(incomes: Sequence[Income], seats: int) -> Accounts:
    """Each seat's account of ``incomes`` on each of ACCOUNT_DAYS."""
    return {day: town_account(incomes, day, seats) for day in ACCOUNT_DAYS}


def sum_accounts(*parts: Accounts) -> Accounts:
    """The accounts added seat by seat, day by day."""
    return {
        day: tuple(map(sum, zip(*(p[day] for p in parts), strict=True))) for day in ACCOUNT_DAYS
    }


def pillars_of(catalog: Catalog, state: MapState, maps: Sequence[Reach], ladder: Ladder) -> Pillars:
    """Each seat's town, hero and army accounts and their sum on ACCOUNT_DAYS."""
    seats = len(maps)
    town = accounts_of(town_incomes(catalog, state, maps, ladder), seats)
    hero = accounts_of(hero_incomes(catalog, state, maps, ladder), seats)
    army = accounts_of(army_incomes(catalog, state, maps, ladder), seats)
    return Pillars(town, hero, army, sum_accounts(town, hero, army))


def development(
    catalog: Catalog, state: MapState, maps: Sequence[Reach], ladder: Ladder
) -> Accounts:
    """Each seat's town, hero and army accounts added, on each of ACCOUNT_DAYS. The pays of a
    home town count for the seat whose ``state.player_towns`` entry it is."""
    return pillars_of(catalog, state, maps, ladder).total


def weakest_share(accounts: Accounts) -> float | None:
    """The weakest seat over the strongest on the day that share is lowest, None when a day has
    no strongest seat."""
    shares = [share(row) for row in accounts.values()]
    if not shares or any(s is None for s in shares):
        return None
    return min(s for s in shares if s is not None)


def weakest_pillar_share(pillars: Pillars) -> float | None:
    """The lowest weakest-over-strongest share across town, hero and army pillars, ignoring a
    pillar only when every seat holds zero on all dates."""
    found: list[float] = []
    for account in (pillars.town, pillars.hero, pillars.army):
        if not any(v > 0 for row in account.values() for v in row):
            continue
        sh = weakest_share(account)
        if sh is None:
            return None
        found.append(sh)
    return min(found) if found else None
