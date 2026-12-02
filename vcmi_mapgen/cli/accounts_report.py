"""Print each seat's town account on a few generated maps: the gold it can have by days 14, 28
and 40, with the piles plain and as the seat plan dealt them, and what the plan forecast."""

import contextlib
import io
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState, Pile
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.placement.keeper import keeper_strength
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.accounts import (
    ACCOUNT_DAYS,
    HORIZON,
    MINE,
    PICKUP,
    PILE,
    TOWN,
    Income,
    share,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.claimed import seat_days
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.promise import player_maps
from vcmi_mapgen.corpus.priors import load_priors

type Accounts = dict[int, tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class AccountsOptions:
    """The maps the report generates: their seeds, side length, player count and water mode,
    and whether it prints one JSON line per map."""

    seeds: Sequence[int]
    size: int
    players: int
    water_mode: str
    as_json: bool


@dataclass(frozen=True, slots=True)
class MapAccounts:
    """One map's reading: the plan, the account of each seat before and after the piles were
    dealt, the day-40 split by income kind, the plain gold of the piles each seat reaches first,
    and the dealt piles with the ones whose planned seat is not first on the finished map."""

    seed: int
    size: int
    players: int
    seconds: float
    plan: SeatPlan
    before: Accounts
    after: Accounts
    split40: dict[str, tuple[int, ...]]
    found_piles_plain: tuple[int, ...]
    dealt: int
    missed: int


def _accounts(incomes: Sequence[Income], seats: int) -> Accounts:
    return {day: town_account(incomes, day, seats) for day in ACCOUNT_DAYS}


def first_seat(days: Sequence[int | None]) -> int | None:
    """The one seat with the least days when that is within the horizon, else None."""
    reached = [d for d in days if d is not None]
    first = min(reached, default=None)
    if first is None or first > HORIZON or reached.count(first) > 1:
        return None
    return days.index(first)


def _missed(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder, plan: SeatPlan
) -> tuple[int, int]:
    dealt = missed = 0
    for o in state.objs:
        if not isinstance(o.payload, Pile):
            continue
        dealt += 1
        days = seat_days(maps, o, ladder, keeper_strength(catalog, o))
        if first_seat(days) != plan.seat_at(o.level, o.x, o.y):
            missed += 1
    return dealt, missed


def map_accounts(catalog: Catalog, priors: Priors, config: StepConfig) -> MapAccounts:
    """Generate one map in memory and read its accounts."""
    start = time.perf_counter()
    pipeline = Pipeline(catalog, config.size)
    for _name, step in build_steps(priors, config):
        _ = pipeline.add_step(step)
    with contextlib.redirect_stdout(io.StringIO()):
        state = pipeline.run()
    seconds = time.perf_counter() - start
    plan = pipeline.ctx.get(SeatPlan, SeatPlan())
    ladder = Ladder(priors.effort.toll, priors.army)
    maps = player_maps(catalog, state, priors.effort.toll)
    seats = len(maps)
    plain = town_incomes(catalog, state, maps, ladder, plain=True)
    dealt_incomes = town_incomes(catalog, state, maps, ladder)
    split = {
        name: town_account([i for i in dealt_incomes if i.kind == kind], HORIZON, seats)
        for name, kind in (("mine", MINE), ("pile", PILE), ("pickup", PICKUP), ("town", TOWN))
    }
    found = town_account([i for i in plain if i.kind == PILE], HORIZON, seats)
    dealt, missed = _missed(catalog, state, maps, ladder, plan)
    return MapAccounts(
        config.seed,
        config.size,
        config.players,
        seconds,
        plan,
        _accounts(plain, seats),
        _accounts(dealt_incomes, seats),
        split,
        found,
        dealt,
        missed,
    )


def _shares(accounts: Accounts) -> dict[str, float | None]:
    return {str(day): share(per_seat) for day, per_seat in accounts.items()}


def json_line(m: MapAccounts) -> str:
    """The map's reading as one JSON object on one line."""
    return json.dumps(
        {
            "seed": m.seed,
            "size": m.size,
            "players": m.players,
            "seconds": round(m.seconds, 2),
            "forecast": {
                "mines": {
                    str(d): list(row) for d, row in zip(ACCOUNT_DAYS, m.plan.mines, strict=False)
                },
                "piles": [round(p) for p in m.plan.piles],
                "factor": [round(f, 3) for f in m.plan.factor],
            },
            "before": {str(d): list(v) for d, v in m.before.items()},
            "after": {str(d): list(v) for d, v in m.after.items()},
            "split40": {k: list(v) for k, v in m.split40.items()},
            "share_before": _shares(m.before),
            "share_after": _shares(m.after),
            "found_piles_plain": list(m.found_piles_plain),
            "dealt": m.dealt,
            "missed": m.missed,
        }
    )


def _share_text(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def text_lines(m: MapAccounts) -> list[str]:
    """The map's reading as a few lines of text, one row per seat and day."""
    lines = [
        f"seed {m.seed} size {m.size} players {m.players} {m.seconds:.1f}s "
        + f"dealt {m.dealt} missed {m.missed}"
    ]
    for seat, (piles, factor) in enumerate(zip(m.plan.piles, m.plan.factor, strict=False)):
        mines = m.plan.mines[-1][seat] if m.plan.mines else 0
        found = m.found_piles_plain[seat] if seat < len(m.found_piles_plain) else 0
        lines.append(
            f"  seat {seat} forecast mines {mines} piles {piles:.0f} factor {factor:.3f}"
            + f" | found piles plain {found}"
        )
    for day in ACCOUNT_DAYS:
        lines.append(
            f"  day {day:>2} before {list(m.before[day])} share {_share_text(share(m.before[day]))}"
            + f" | after {list(m.after[day])} share {_share_text(share(m.after[day]))}"
        )
    lines.append("  day 40 split " + " ".join(f"{k} {list(v)}" for k, v in m.split40.items()))
    return lines


def accounts_report(catalog: Catalog, settings: Settings, options: AccountsOptions) -> None:
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    for seed in options.seeds:
        config = StepConfig(
            seed, options.size, players=options.players, water_mode=options.water_mode
        )
        found = map_accounts(catalog, priors, config)
        for line in [json_line(found)] if options.as_json else text_lines(found):
            print(line)
