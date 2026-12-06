"""The judges: each reads one candidate map file and answers pass or fail with the facts
behind the answer."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, final

from vcmi_mapgen.cli.pack.lineup import Recipe
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import JsonValue
from vcmi_mapgen.core.planning.town_pay import PILLAR_RATIO, fair_floor
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.claimed import claims_of, owner_maps, worst_share
from vcmi_mapgen.core.reading.development import (
    pillars_of,
    weakest_pillar_share,
    weakest_share,
)
from vcmi_mapgen.core.reading.promise import OWN_MINE_RES, PROMISE_DAYS, Promise, promise_from
from vcmi_mapgen.vcmi.formats import json_value as jv
from vcmi_mapgen.vcmi.load import load_map, map_owners, seat_homes

CLAIM_HORIZON = 40
PLAY_AI = "Nullkiller2"
RUNNER_GRACE = 600


@dataclass(frozen=True, slots=True)
class Verdict:
    """One judge's answer on one candidate."""

    judge: str
    passed: bool
    facts: dict[str, float | int | str]


class Judge(Protocol):
    name: str

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict: ...


def reading_reason(
    seats: int, players: int, fair_share: float | None, floor: float, worst_days: int | None
) -> str:
    """The first failed check of the reading judge, empty when the map passes: the town owners
    differ from the players asked for, the weakest seat's development sum falls under ``floor``,
    or a seat reaches no sawmill or ore pit within PROMISE_DAYS."""
    if seats != players:
        return f"{seats} seats, {players} asked"
    if fair_share is None or fair_share < floor:
        share = "none" if fair_share is None else f"{fair_share:.3f}"
        return f"fair share {share} under {floor}"
    if worst_days is None or worst_days > PROMISE_DAYS:
        reached = "never" if worst_days is None else f"{worst_days} days"
        return f"a seat reaches its wood or ore {reached}, limit {PROMISE_DAYS}"
    return ""


def pillar_reason(pillar_share: float | None, p_floor: float) -> str:
    """Non-empty reason when the weakest individual pillar (town, hero or army) falls under
    ``p_floor``."""
    if pillar_share is None or pillar_share < p_floor:
        share = "none" if pillar_share is None else f"{pillar_share:.3f}"
        return f"pillar share {share} under {p_floor}"
    return ""


def worst_mine_days(promise: Promise) -> int | None:
    """The longest walk any seat has to a basic mine, None when a seat never reaches one."""
    found = [d for per in promise.days for d in per.values()]
    if not found or any(d is None for d in found):
        return None
    return max(d for d in found if d is not None)


@final
class ReadingJudge:
    """Reads the fairness and the mine promise off the written file. The fairness it judges is
    each seat's development, the sum of its town, hero and army accounts, on the day the
    weakest seat's share is lowest. The value each seat claims first in CLAIM_HORIZON days is
    written beside it as a fact and judges nothing."""

    name: str = "reading"

    def __init__(self, catalog: Catalog, ladder: Ladder, floor: float | None) -> None:
        self.catalog = catalog
        self.ladder = ladder
        self.floor = floor

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        state = load_map(str(vmap))
        owners = map_owners(str(vmap))
        state.player_towns = seat_homes(state, owners)
        maps = owner_maps(self.catalog, state, owners, self.ladder.toll)
        claims = claims_of(self.catalog, state, maps, self.ladder)
        claimed = worst_share(claims, CLAIM_HORIZON)
        pillars = pillars_of(self.catalog, state, maps, self.ladder)
        share = weakest_share(pillars.total)
        p_share = weakest_pillar_share(pillars)
        days = worst_mine_days(promise_from(self.catalog, state.objs, maps, OWN_MINE_RES))
        seats = len(set(owners.values()))
        floor = fair_floor(recipe.players) if self.floor is None else self.floor
        p_floor = round(floor * PILLAR_RATIO, 3)
        reason = reading_reason(seats, recipe.players, share, floor, days) or pillar_reason(
            p_share, p_floor
        )
        facts: dict[str, float | int | str] = {
            "seats": seats,
            "fair_share": -1.0 if share is None else round(share, 3),
            "pillar_share": -1.0 if p_share is None else round(p_share, 3),
            "claimed_share": -1.0 if claimed is None else round(claimed, 3),
            "worst_mine_days": -1 if days is None else days,
            "fair_floor": floor,
            "pillar_floor": p_floor,
        }
        if reason:
            facts["reason"] = reason
        return Verdict(self.name, not reason, facts)


def seats_out(record: dict[str, JsonValue]) -> list[str]:
    """The colours of the seats a played game ended beaten or without a town."""
    out: list[str] = []
    for raw in jv.as_list(record.get("seats")):
        seat = jv.as_object(raw)
        beaten = jv.as_str(seat.get("status"), "0") != "0"
        if beaten or jv.as_str(seat.get("towns"), "1") == "0":
            out.append(jv.as_str(seat.get("player")))
    return out


@dataclass(frozen=True, slots=True)
class Game:
    """One played game: the runner's exit code, the facts of its result and the seats it
    lost."""

    code: int
    facts: dict[str, float | int | str]
    out: tuple[str, ...]

    def sound(self) -> bool:
        """True when the game reached its last day, or ended by itself with a seat beaten."""
        return self.code == 0 or (bool(self.out) and self.facts.get("exit") == 0)


@final
class PlayJudge:
    """Plays the map with AI seats to ``days`` through the arena runner. A game that stops
    before that day with every seat standing fails the map. A game that loses a seat is played
    a second time, and the map fails when the same seat is beaten or without a town in both.
    One game alone does not tell: two games of one map lose another seat as often as the
    same one."""

    name: str = "play"

    def __init__(self, runner: Path, days: int, timeout: int) -> None:
        self.runner = runner
        self.days = days
        self.timeout = timeout

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        first = self._play(vmap, recipe, f"play_{vmap.stem}")
        if first is None:
            return Verdict(self.name, False, {"reason": "the runner did not return"})
        facts = dict(first.facts)
        if not first.out:
            return Verdict(self.name, first.code == 0, facts)
        facts["seats_out"] = " ".join(first.out)
        again = self._play(vmap, recipe, f"play_{vmap.stem}_again")
        if again is None:
            return Verdict(self.name, False, facts | {"reason": "the runner did not return"})
        facts["seats_out_again"] = " ".join(again.out)
        twice = set(first.out) & set(again.out)
        return Verdict(self.name, first.sound() and again.sound() and not twice, facts)

    def _play(self, vmap: Path, recipe: Recipe, folder: str) -> Game | None:
        run_folder = vmap.parent / folder
        command = [
            sys.executable,
            str(self.runner),
            "--map",
            str(vmap),
            "--ai",
            *[PLAY_AI] * recipe.players,
            "--days",
            str(self.days),
            "--out",
            str(run_folder),
            "--timeout",
            str(self.timeout),
        ]
        try:
            done = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout + RUNNER_GRACE,
            )
        except subprocess.TimeoutExpired:
            return None
        facts: dict[str, float | int | str] = {}
        out: list[str] = []
        result = run_folder / "result.json"
        if result.exists():
            record = jv.as_object(jv.loads(result.read_text(encoding="utf-8")))
            facts = {
                key: value
                for key in ("seconds", "lastDay", "exit")
                if isinstance(value := record.get(key), int | float | str)
            }
            out = seats_out(record)
        return Game(done.returncode, facts, tuple(out))
