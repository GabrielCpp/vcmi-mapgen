"""Print each seat's town account on a few generated maps: the gold it can have by days 14, 28
and 40, with the piles plain and as the seat plan dealt them, and what the plan forecast. The
accounts after the plan count the pay of each seat's home town, and the report shows them before
that pay too. A flyer's line follows: each seat's sum when it alone flies, beside its walking
sum."""

import contextlib
import io
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Gift, MapState, Pile, Quest
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.placement.keeper import keeper_strength
from vcmi_mapgen.core.placement.power import hero_power
from vcmi_mapgen.core.planning.seat_plan import SeatPlan, seat_gap
from vcmi_mapgen.core.planning.town_pay import fair_floor
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.accounts import (
    ACCOUNT_DAYS,
    HORIZON,
    MINE,
    PAY,
    PICKUP,
    PILE,
    TOWN,
    Income,
    share,
    town_account,
    town_incomes,
)
from vcmi_mapgen.core.reading.army import army_incomes
from vcmi_mapgen.core.reading.claimed import seat_days
from vcmi_mapgen.core.reading.development import (
    Accounts,
    accounts_of,
    sum_accounts,
    weakest_share,
)
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.flyer import FLIGHT_DAY, LoneFlyer, flight_of, lone_flyers
from vcmi_mapgen.core.reading.hero import asked_artifacts, hero_incomes, hut_days, major_first
from vcmi_mapgen.core.reading.promise import player_maps
from vcmi_mapgen.core.steps.loot.army import BANK, BOX, JOINER
from vcmi_mapgen.core.steps.loot.home import PayDecision
from vcmi_mapgen.core.steps.loot.result import LootResult
from vcmi_mapgen.corpus.priors import load_priors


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
class SeatHut:
    """What the seer hut or the gift event bound to one seat pays: its pay in hero power and the
    day it lands, or the ``reason`` the seat has none."""

    pay: int
    day: int | None
    reason: str


@dataclass(frozen=True, slots=True)
class HeroReading:
    """The hero accounts of a finished map: each seat's account, the same with every bound hut
    and gift left out, each seat's hut and gift, and the major artifacts each seat reaches first
    by day 14."""

    after: Accounts
    before_huts: Accounts
    huts: tuple[SeatHut, ...]
    gifts: tuple[SeatHut, ...]
    major14: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ArmyReading:
    """The army accounts of a finished map: each seat's account, the army strength its boxes,
    banks and joining stack stand for, what found no room, and the count of each."""

    after: Accounts
    stood: tuple[int, ...]
    short: tuple[int, ...]
    boxes: tuple[int, ...]
    joiners: tuple[int, ...]
    banks: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class HomeReading:
    """The home towns' pays: each pay set, and the town and army accounts of a finished map with
    the pays left out."""

    pays: tuple[PayDecision, ...]
    town_unpaid: Accounts
    army_unpaid: Accounts


@dataclass(frozen=True, slots=True)
class MapAccounts:
    """One map's reading: the plan, the account of each seat before and after the piles were
    dealt, the day-40 split by income kind, the plain gold of the piles each seat reaches first,
    and the dealt piles with the ones whose planned seat is not first on the finished map.
    ``flyer`` holds the map read once per seat, with that seat alone flying."""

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
    hero: HeroReading
    army: ArmyReading
    home: HomeReading
    flyer: tuple[LoneFlyer, ...]


def _unpaid(incomes: Sequence[Income], seats: int) -> Accounts:
    return accounts_of([i for i in incomes if i.kind != PAY], seats)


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


def _seat_huts(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder, plan: SeatPlan
) -> tuple[SeatHut, ...]:
    asked = asked_artifacts(catalog, state)
    bound = {
        o.payload.seat: o
        for o in state.objs
        if isinstance(o.payload, Quest) and o.payload.seat is not None
    }
    gaps = seat_gap(plan.hero)
    out: list[SeatHut] = []
    for seat in range(len(maps)):
        hut = bound.get(seat)
        if hut is None or not isinstance(hut.payload, Quest):
            gap = gaps[seat] if seat < len(gaps) else 0.0
            reason = "over the mean" if gap <= 0 else "under one point"
            owed = plan.owed[seat] if seat < len(plan.owed) else 0
            out.append(SeatHut(0, None, "no room" if owed > 0 else reason))
            continue
        days = hut_days(catalog, maps, ladder, hut, asked.get(hut.payload.artifact))
        out.append(SeatHut(hero_power(catalog, hut.payload.reward), days[seat], ""))
    return tuple(out)


def _seat_gifts(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder
) -> tuple[SeatHut, ...]:
    bound = {o.payload.seat: o for o in state.objs if isinstance(o.payload, Gift)}
    out: list[SeatHut] = []
    for seat in range(len(maps)):
        gift = bound.get(seat)
        if gift is None or not isinstance(gift.payload, Gift):
            out.append(SeatHut(0, None, "no gift"))
            continue
        day = seat_days(maps, gift, ladder, keeper_strength(catalog, gift))[seat]
        out.append(SeatHut(hero_power(catalog, gift.payload.reward), day, ""))
    return tuple(out)


def _hero_reading(
    catalog: Catalog, state: MapState, maps: Sequence[EffortMap], ladder: Ladder, plan: SeatPlan
) -> HeroReading:
    seats = len(maps)
    every = hero_incomes(catalog, state, maps, ladder)
    bare = hero_incomes(catalog, state, maps, ladder, with_bound=False)
    return HeroReading(
        accounts_of(every, seats),
        accounts_of(bare, seats),
        _seat_huts(catalog, state, maps, ladder, plan),
        _seat_gifts(catalog, state, maps, ladder),
        major_first(catalog, state, maps, ladder, ACCOUNT_DAYS[0]),
    )


def _army_reading(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[EffortMap],
    ladder: Ladder,
    loot: LootResult,
) -> ArmyReading:
    seats = len(maps)
    stood = [0] * seats
    boxes = [0] * seats
    joiners = [0] * seats
    banks = [0] * seats
    for a in loot.army:
        stood[a.seat] += a.strength
        joiners[a.seat] += a.carrier == JOINER
        boxes[a.seat] += a.carrier == BOX
        banks[a.seat] += a.carrier == BANK
    short = tuple(loot.army_short) + (0,) * (seats - len(loot.army_short))
    return ArmyReading(
        accounts_of(army_incomes(catalog, state, maps, ladder), seats),
        tuple(stood),
        short,
        tuple(boxes),
        tuple(joiners),
        tuple(banks),
    )


def mapaccounts_of(catalog: Catalog, priors: Priors, config: StepConfig) -> MapAccounts:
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
    loot = pipeline.ctx.get(LootResult, LootResult())
    fighters = army_incomes(catalog, state, maps, ladder)
    home = HomeReading(loot.pays, _unpaid(dealt_incomes, seats), _unpaid(fighters, seats))
    return MapAccounts(
        config.seed,
        config.size,
        config.players,
        seconds,
        plan,
        accounts_of(plain, seats),
        accounts_of(dealt_incomes, seats),
        split,
        found,
        dealt,
        missed,
        _hero_reading(catalog, state, maps, ladder, plan),
        _army_reading(catalog, state, maps, ladder, loot),
        home,
        tuple(lone_flyers(catalog, state, maps, ladder, flight_of(catalog))),
    )


def _shares(accounts: Accounts) -> dict[str, float | None]:
    return {str(day): share(per_seat) for day, per_seat in accounts.items()}


def _hero_json(m: MapAccounts) -> dict[str, object]:
    hero = m.hero
    return {
        "hero": {str(d): list(v) for d, v in hero.after.items()},
        "hero_share": _shares(hero.after),
        "hero_before_huts": {str(d): list(v) for d, v in hero.before_huts.items()},
        "hero_before_huts_share": _shares(hero.before_huts),
        "hero_plan": {str(d): list(row) for d, row in zip(ACCOUNT_DAYS, m.plan.hero, strict=False)},
        "owed": list(m.plan.owed),
        "huts": [{"pay": h.pay, "day": h.day, "reason": h.reason} for h in hero.huts],
        "gifts": [{"pay": g.pay, "day": g.day, "reason": g.reason} for g in hero.gifts],
        "major14": list(hero.major14),
    }


def _army_json(m: MapAccounts) -> dict[str, object]:
    army = m.army
    return {
        "army": {str(d): list(v) for d, v in army.after.items()},
        "army_share": _shares(army.after),
        "army_plan": {str(d): list(row) for d, row in zip(ACCOUNT_DAYS, m.plan.army, strict=False)},
        "army_plan_share": {
            str(d): share(row) for d, row in zip(ACCOUNT_DAYS, m.plan.army, strict=False)
        },
        "army_owed": list(m.plan.army_owed),
        "army_stood": list(army.stood),
        "army_short": list(army.short),
        "army_boxes": list(army.boxes),
        "army_joiners": list(army.joiners),
        "army_banks": list(army.banks),
        "sum": {str(d): list(v) for d, v in _sum(m).items()},
        "sum_share": _shares(_sum(m)),
    }


def _sum(m: MapAccounts) -> Accounts:
    return sum_accounts(m.after, m.hero.after, m.army.after)


def _sum_unpaid(m: MapAccounts) -> Accounts:
    return sum_accounts(m.home.town_unpaid, m.hero.after, m.home.army_unpaid)


def paid_by(pays: Sequence[PayDecision], seats: int, day: int) -> tuple[list[int], list[int]]:
    """Per seat, the gold worth of the resources and the army strength of the creatures its home
    town has paid by ``day``."""
    worth = [0] * seats
    strength = [0] * seats
    for p in pays:
        if p.day <= day:
            worth[p.seat] += p.worth
            strength[p.seat] += p.strength
    return worth, strength


def _home_json(m: MapAccounts) -> dict[str, object]:
    home = m.home
    rows = {day: paid_by(home.pays, m.players, day) for day in ACCOUNT_DAYS}
    return {
        "seats": m.players,
        "floor": fair_floor(m.players),
        "town_unpaid": {str(d): list(v) for d, v in home.town_unpaid.items()},
        "army_unpaid": {str(d): list(v) for d, v in home.army_unpaid.items()},
        "sum_unpaid": {str(d): list(v) for d, v in _sum_unpaid(m).items()},
        "sum_unpaid_share": _shares(_sum_unpaid(m)),
        "pay_resources": {str(d): row[0] for d, row in rows.items()},
        "pay_creatures": {str(d): row[1] for d, row in rows.items()},
        "pays": [
            {"seat": p.seat, "day": p.day, "worth": p.worth, "strength": p.strength}
            for p in home.pays
        ],
    }


def _flyer_json(m: MapAccounts) -> dict[str, object]:
    return {
        "flight_day": FLIGHT_DAY,
        "flyer": [
            {
                "sum40": list(f.accounts[HORIZON]),
                "share": weakest_share(f.accounts),
                "late": f.late,
            }
            for f in m.flyer
        ],
    }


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
            **_hero_json(m),
            **_army_json(m),
            **_home_json(m),
            **_flyer_json(m),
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
    return [*lines, *_hero_lines(m), *_army_lines(m), *_flyer_lines(m)]


def _hut_text(hut: SeatHut) -> str:
    return hut.reason if hut.day is None else f"pays {hut.pay} on day {hut.day}"


def _hero_lines(m: MapAccounts) -> list[str]:
    hero = m.hero
    lines: list[str] = []
    for i, day in enumerate(ACCOUNT_DAYS):
        plan = list(m.plan.hero[i]) if i < len(m.plan.hero) else []
        lines.append(
            f"  hero day {day:>2} {list(hero.after[day])}"
            + f" share {_share_text(share(hero.after[day]))}"
            + f" | before huts {list(hero.before_huts[day])}"
            + f" share {_share_text(share(hero.before_huts[day]))} | plan {plan}"
        )
    for seat, hut in enumerate(hero.huts):
        owed = m.plan.owed[seat] if seat < len(m.plan.owed) else 0
        gift = hero.gifts[seat] if seat < len(hero.gifts) else SeatHut(0, None, "no gift")
        shown = gift.day is not None or hut.reason == "no room"
        beside = f" | gift {_hut_text(gift)}" if shown else ""
        lines.append(f"  hut seat {seat} owed {owed} {_hut_text(hut)}{beside}")
    lines.append(f"  major artifacts first by day {ACCOUNT_DAYS[0]} {list(hero.major14)}")
    return lines


def _army_lines(m: MapAccounts) -> list[str]:
    army = m.army
    lines: list[str] = []
    for i, day in enumerate(ACCOUNT_DAYS):
        plan = list(m.plan.army[i]) if i < len(m.plan.army) else []
        lines.append(
            f"  army day {day:>2} {list(army.after[day])}"
            + f" share {_share_text(share(army.after[day]))}"
            + f" | before {plan} share {_share_text(share(plan))}"
        )
    for seat, owed in enumerate(m.plan.army_owed):
        lines.append(
            f"  army seat {seat} owed {owed} stood {army.stood[seat]} short {army.short[seat]}"
            + f" boxes {army.boxes[seat]} joiners {army.joiners[seat]}"
            + f" banks {army.banks[seat]}"
        )
    total, unpaid = _sum(m), _sum_unpaid(m)
    for day in ACCOUNT_DAYS:
        lines.append(
            f"  sum day {day:>2} {list(total[day])} share {_share_text(share(total[day]))}"
            + f" | before the home pay {list(unpaid[day])} share {_share_text(share(unpaid[day]))}"
            + f" | floor {fair_floor(m.players)}"
        )
    return [*lines, *_pay_lines(m)]


def _flyer_lines(m: MapAccounts) -> list[str]:
    walking = _sum(m)
    lines: list[str] = []
    for seat, f in enumerate(m.flyer):
        late = "none" if f.late is None else f"day {f.late}"
        lines.append(
            f"  flyer seat {seat} from day {FLIGHT_DAY}: day {HORIZON} {f.accounts[HORIZON][seat]}"
            + f" walking {walking[HORIZON][seat]}"
            + f" | share {_share_text(weakest_share(f.accounts))}"
            + f" walking {_share_text(weakest_share(walking))} | first late prize {late}"
        )
    return lines


def _pay_lines(m: MapAccounts) -> list[str]:
    lines: list[str] = []
    for seat in range(m.players):
        mine = [p for p in m.home.pays if p.seat == seat]
        if not mine:
            continue
        days = " ".join(str(p.day) for p in mine)
        lines.append(
            f"  pay seat {seat} days {days} resources worth {sum(p.worth for p in mine)}"
            + f" creatures strength {sum(p.strength for p in mine)}"
        )
    return lines


def accounts_report(catalog: Catalog, settings: Settings, options: AccountsOptions) -> None:
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    for seed in options.seeds:
        config = StepConfig(
            seed, options.size, players=options.players, water_mode=options.water_mode
        )
        found = mapaccounts_of(catalog, priors, config)
        for line in [json_line(found)] if options.as_json else text_lines(found):
            print(line)
