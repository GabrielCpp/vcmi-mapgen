import sys
from pathlib import Path

import pytest

from vcmi_mapgen.cli.pack.judge import PlayJudge, reading_reason
from vcmi_mapgen.cli.pack.lineup import Recipe
from vcmi_mapgen.vcmi.formats import json_value as jv

RECIPE = Recipe(36, 3, "none", False)


def test_a_good_map_has_no_reason() -> None:
    assert reading_reason(3, 3, 0.8, 0.5, 9) == ""


def test_too_few_seats_fails_first() -> None:
    assert "2 seats, 3 asked" in reading_reason(2, 3, 0.1, 0.5, 99)


@pytest.mark.parametrize("share", [0.49, None])
def test_a_share_under_the_floor_fails(share: float | None) -> None:
    assert "fair share" in reading_reason(3, 3, share, 0.5, 9)


def test_a_share_at_the_floor_passes() -> None:
    assert reading_reason(3, 3, 0.5, 0.5, 9) == ""


@pytest.mark.parametrize("days", [15, None])
def test_a_broken_mine_promise_fails(days: int | None) -> None:
    assert "wood or ore" in reading_reason(3, 3, 0.9, 0.5, days)


def test_the_mine_promise_holds_at_fourteen_days() -> None:
    assert reading_reason(3, 3, 0.9, 0.5, 14) == ""


def runner(folder: Path, code: int) -> Path:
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
        "result = {'seconds': 4, 'lastDay': 28, 'exit': 0, 'ai': a.ai}",
        "(out / 'result.json').write_text(json.dumps(result))",
        f"raise SystemExit({code})",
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
