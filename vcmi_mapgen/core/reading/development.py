"""Each seat's development: its town, hero and army accounts added, by days 14, 28 and 40."""

from collections.abc import Sequence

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
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.hero import hero_incomes

type Accounts = dict[int, tuple[int, ...]]


def accounts_of(incomes: Sequence[Income], seats: int) -> Accounts:
    """Each seat's account of ``incomes`` on each of ACCOUNT_DAYS."""
    return {day: town_account(incomes, day, seats) for day in ACCOUNT_DAYS}


def sum_accounts(*parts: Accounts) -> Accounts:
    """The accounts added seat by seat, day by day."""
    return {
        day: tuple(map(sum, zip(*(p[day] for p in parts), strict=True))) for day in ACCOUNT_DAYS
    }


def development(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder
) -> Accounts:
    """Each seat's town, hero and army accounts added, on each of ACCOUNT_DAYS. The pays of a
    home town count for the seat whose ``state.player_towns`` entry it is."""
    seats = len(maps)
    return sum_accounts(
        *(
            accounts_of(read(catalog, state, maps, ladder), seats)
            for read in (town_incomes, hero_incomes, army_incomes)
        )
    )


def weakest_share(accounts: Accounts) -> float | None:
    """The weakest seat over the strongest on the day that share is lowest, None when a day has
    no strongest seat."""
    shares = [share(row) for row in accounts.values()]
    if not shares or any(s is None for s in shares):
        return None
    return min(s for s in shares if s is not None)
