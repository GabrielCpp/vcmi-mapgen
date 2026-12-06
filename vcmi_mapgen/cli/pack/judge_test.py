import sys
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from vcmi_mapgen.cli.pack import judge as judge_module
from vcmi_mapgen.cli.pack.judge import (
    PlayJudge,
    ReadingJudge,
    Verdict,
    pillar_reason,
    reading_reason,
    seats_out,
)
from vcmi_mapgen.cli.pack.lineup import Recipe
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.planning.town_pay import fair_floor
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.vcmi.formats import json_value as jv

RECIPE = Recipe(36, 3, "none", False)
CLAIMED = 0.05


def test_a_good_map_has_no_reason() -> None:
    assert reading_reason(3, 3, 0.8, 0.5, 9) == ""


def test_too_few_seats_fails_first() -> None:
    assert "2 seats, 3 asked" in reading_reason(2, 3, 0.1, 0.5, 99)


@pytest.mark.parametrize("share", [0.49, None])
def test_a_share_under_the_floor_fails(share: float | None) -> None:
    assert "fair share" in reading_reason(3, 3, share, 0.5, 9)


def test_a_share_at_the_floor_passes() -> None:
    assert reading_reason(3, 3, 0.5, 0.5, 9) == ""


def test_a_pillar_under_its_floor_fails_even_when_total_passes() -> None:
    assert "pillar share" in pillar_reason(0.25, 0.3)
    assert pillar_reason(0.30, 0.3) == ""


@pytest.mark.parametrize("days", [15, None])
def test_a_broken_mine_promise_fails(days: int | None) -> None:
    assert "wood or ore" in reading_reason(3, 3, 0.9, 0.5, days)


def test_the_mine_promise_holds_at_fourteen_days() -> None:
    assert reading_reason(3, 3, 0.9, 0.5, 14) == ""


@pytest.mark.parametrize(("players", "floor"), [(2, 0.5), (3, 0.5), (4, 0.4), (5, 0.33), (8, 0.33)])
def test_the_fair_floor_follows_the_seat_count(players: int, floor: float) -> None:
    assert fair_floor(players) == floor


def reading_verdict(
    monkeypatch: pytest.MonkeyPatch,
    players: int,
    share: float,
    override: float | None,
    pillar: float | None = None,
) -> Verdict:
    claimed = CLAIMED
    owners = {i: i for i in range(players)}
    pillar_val = share if pillar is None else pillar

    def fake_args(*_args: object) -> None:
        return None

    def fake_pillars(*_args: object) -> SimpleNamespace:
        return SimpleNamespace(town={}, hero={}, army={}, total={})

    def fake_share(*_args: object) -> float:
        return share

    def fake_pillar_share(*_args: object) -> float:
        return pillar_val

    def fake_claimed(*_args: object) -> float:
        return claimed

    def fake_homes(*_args: object) -> list[object]:
        return []

    def fake_days(_promise: object) -> int:
        return 9

    def fake_load(_path: str) -> SimpleNamespace:
        return SimpleNamespace(objs=[])

    def fake_owners(_path: str) -> dict[int, int]:
        return owners

    monkeypatch.setattr(judge_module, "load_map", fake_load)
    monkeypatch.setattr(judge_module, "map_owners", fake_owners)
    monkeypatch.setattr(judge_module, "owner_maps", fake_args)
    monkeypatch.setattr(judge_module, "claims_of", fake_args)
    monkeypatch.setattr(judge_module, "worst_share", fake_claimed)
    monkeypatch.setattr(judge_module, "seat_homes", fake_homes)
    monkeypatch.setattr(judge_module, "pillars_of", fake_pillars)
    monkeypatch.setattr(judge_module, "weakest_share", fake_share)
    monkeypatch.setattr(judge_module, "weakest_pillar_share", fake_pillar_share)
    monkeypatch.setattr(judge_module, "promise_from", fake_args)
    monkeypatch.setattr(judge_module, "worst_mine_days", fake_days)
    recipe = Recipe(72, players, "none", False)
    return ReadingJudge(cast(Catalog, cast(object, None)), Ladder((), ArmyCurve()), override).judge(
        Path("m.vmap"), recipe
    )


def test_the_table_passes_a_six_seat_map_at_035(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = reading_verdict(monkeypatch, 6, 0.35, None)
    assert verdict.passed
    assert verdict.facts["fair_floor"] == 0.33


def test_the_claimed_value_is_a_fact_and_judges_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = reading_verdict(monkeypatch, 2, 0.9, None)
    assert verdict.passed
    assert verdict.facts["fair_share"] == 0.9
    assert verdict.facts["claimed_share"] == CLAIMED


def test_the_table_fails_a_two_seat_map_at_045(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = reading_verdict(monkeypatch, 2, 0.45, None)
    assert not verdict.passed
    assert verdict.facts["fair_floor"] == 0.5


def test_the_judge_fails_a_map_with_a_skewed_pillar_despite_high_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verdict = reading_verdict(monkeypatch, 4, 0.684, None, pillar=0.25)
    assert not verdict.passed
    assert verdict.facts["pillar_share"] == 0.25
    assert verdict.facts["pillar_floor"] == 0.3


@pytest.mark.parametrize("players", [2, 4, 6])
def test_an_override_of_two_fails_every_seat_count(
    monkeypatch: pytest.MonkeyPatch, players: int
) -> None:
    verdict = reading_verdict(monkeypatch, players, 0.9, 2.0)
    assert not verdict.passed
    assert verdict.facts["fair_floor"] == 2.0


def runner(
    folder: Path, code: int, seats: str = "[]", again: tuple[str, int] | None = None
) -> Path:
    second, second_code = (seats, code) if again is None else again
    path = folder / "runner.py"
    lines = [
        "import argparse, json, pathlib",
        "p = argparse.ArgumentParser()",
        "p.add_argument('--map')",
        "p.add_argument('--ai', nargs='+')",
        "p.add_argument('--days')",
        "p.add_argument('--out')",
        "p.add_argument('--timeout')",
        "a = p.parse_args()",
        "out = pathlib.Path(a.out)",
        "out.mkdir()",
        "again = out.name.endswith('_again')",
        f"seats = {second} if again else {seats}",
        "result = {'seconds': 4, 'lastDay': 28, 'exit': 0, 'ai': a.ai, 'seats': seats}",
        "(out / 'result.json').write_text(json.dumps(result))",
        f"raise SystemExit({second_code} if again else {code})",
    ]
    _ = path.write_text("\n".join(lines) + "\n")
    return path


def test_the_play_judge_passes_on_exit_zero_and_reads_the_result(tmp_path: Path) -> None:
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 0), 28, 60).judge(vmap, RECIPE)
    assert verdict.passed
    assert verdict.facts == {"seconds": 4, "lastDay": 28, "exit": 0}
    result = jv.as_object(jv.loads((tmp_path / "play_m" / "result.json").read_text()))
    assert result["ai"] == ["Nullkiller2"] * 3


def test_a_seat_beaten_or_left_without_a_town_is_out() -> None:
    """Defect caught: a game that lost two seats in its first month reads like any other."""
    record = jv.as_object(
        jv.loads(
            '{"seats": ['
            + '{"player": "red", "status": "1", "towns": "0"},'
            + '{"player": "blue", "status": "0", "towns": "0"},'
            + '{"player": "tan", "status": "0", "towns": "2"}]}'
        )
    )
    assert seats_out(record) == ["red", "blue"]
    assert seats_out({}) == []


BLUE_OUT = "[{'player': 'blue', 'status': '1', 'towns': '0'}]"
TAN_OUT = "[{'player': 'tan', 'status': '1', 'towns': '0'}]"


def test_the_play_judge_fails_a_map_that_loses_the_same_seat_twice(tmp_path: Path) -> None:
    """Defect caught: a map is kept though the same seat is beaten in every game on it."""
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 0, BLUE_OUT), 28, 60).judge(vmap, RECIPE)
    assert not verdict.passed
    assert verdict.facts["seats_out"] == "blue"
    assert verdict.facts["seats_out_again"] == "blue"


@pytest.mark.parametrize(("again", "named"), [((TAN_OUT, 0), "tan"), (("[]", 0), "")])
def test_the_play_judge_keeps_a_map_whose_second_game_spares_the_seat(
    tmp_path: Path, again: tuple[str, int], named: str
) -> None:
    """Defect caught: a map is thrown away for a seat that fell in one game by the luck of
    that game."""
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 0, BLUE_OUT, again), 28, 60).judge(vmap, RECIPE)
    assert verdict.passed
    assert verdict.facts["seats_out_again"] == named


def test_a_game_won_before_the_last_day_does_not_fail_the_map_alone(tmp_path: Path) -> None:
    """Defect caught: a two-seat map fails because one game on it was won early."""
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 1, BLUE_OUT, ("[]", 0)), 28, 60).judge(vmap, RECIPE)
    assert verdict.passed


def test_a_second_game_that_stops_with_every_seat_standing_fails(tmp_path: Path) -> None:
    """Defect caught: a map whose second game hangs is kept because no seat fell twice."""
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 0, BLUE_OUT, ("[]", 1)), 28, 60).judge(vmap, RECIPE)
    assert not verdict.passed


def test_the_play_judge_fails_on_exit_one(tmp_path: Path) -> None:
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    verdict = PlayJudge(runner(tmp_path, 1), 28, 60).judge(vmap, RECIPE)
    assert not verdict.passed


def test_the_play_judge_runs_the_runner_with_the_running_interpreter(tmp_path: Path) -> None:
    vmap = tmp_path / "m.vmap"
    _ = vmap.write_text("x")
    script = tmp_path / "echo.py"
    code = f"raise SystemExit(0 if sys.executable == {sys.executable!r} else 1)"
    _ = script.write_text("import sys\n" + code + "\n")
    assert PlayJudge(script, 28, 60).judge(vmap, RECIPE).passed
