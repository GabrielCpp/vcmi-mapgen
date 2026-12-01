from pathlib import Path
from typing import final

from vcmi_mapgen.cli.pack.judge import Verdict
from vcmi_mapgen.cli.pack.lineup import Recipe, Slot, seed_of
from vcmi_mapgen.cli.pack.select import (
    Attempt,
    SlotRecord,
    fill,
    read_record,
    write_record,
)

SLOT = Slot(0, Recipe(36, 2, "none", False))


@final
class Passing:
    name: str = "pass"

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        _ = recipe
        return Verdict(self.name, True, {"size": vmap.stat().st_size})


@final
class Failing:
    name: str = "fail"

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        _ = (vmap, recipe)
        return Verdict(self.name, False, {"reason": "no"})


@final
class Counting:
    name: str = "count"

    def __init__(self) -> None:
        self.calls: int = 0

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        _ = (vmap, recipe)
        self.calls += 1
        return Verdict(self.name, True, {})


@final
class PassesFrom:
    def __init__(self, seed: int) -> None:
        self.seed: int = seed

    name: str = "from"

    def judge(self, vmap: Path, recipe: Recipe) -> Verdict:
        _ = recipe
        return Verdict(self.name, vmap.parent.name == f"s{self.seed}", {})


def maker(slot: Slot, seed: int, work: Path) -> Path:
    folder = work / f"s{seed}"
    folder.mkdir(parents=True)
    path = folder / f"{slot.stem}.vmap"
    _ = path.write_text("map")
    return path


def test_the_first_passing_seed_is_kept(tmp_path: Path) -> None:
    record = fill(SLOT, maker, [PassesFrom(seed_of(SLOT, 2))], 5, tmp_path)
    assert record.kept_seed == seed_of(SLOT, 2)
    assert len(record.attempts) == 3
    assert (tmp_path / record.vmap).is_file()


def test_the_files_of_a_failed_candidate_go(tmp_path: Path) -> None:
    _ = fill(SLOT, maker, [PassesFrom(seed_of(SLOT, 1))], 3, tmp_path)
    assert not (tmp_path / f"s{seed_of(SLOT, 0)}").exists()
    assert (tmp_path / f"s{seed_of(SLOT, 1)}").exists()


def test_a_failed_first_judge_keeps_the_second_unasked(tmp_path: Path) -> None:
    second = Counting()
    record = fill(SLOT, maker, [Failing(), second], 3, tmp_path)
    assert second.calls == 0
    assert record.kept_seed is None
    assert [len(a.verdicts) for a in record.attempts] == [1, 1, 1]


def test_a_mapmaker_that_raises_moves_on_and_records_the_error(tmp_path: Path) -> None:
    def flaky(slot: Slot, seed: int, work: Path) -> Path:
        if seed == seed_of(slot, 0):
            raise RuntimeError("boom")
        return maker(slot, seed, work)

    record = fill(SLOT, flaky, [Passing()], 3, tmp_path)
    assert record.kept_seed == seed_of(SLOT, 1)
    assert "boom" in record.attempts[0].error
    assert record.attempts[0].verdicts == ()


def test_a_mapmaker_that_exits_moves_on_and_records_the_message(tmp_path: Path) -> None:
    def quitting(slot: Slot, seed: int, work: Path) -> Path:
        if seed == seed_of(slot, 0):
            raise SystemExit("refused")
        return maker(slot, seed, work)

    record = fill(SLOT, quitting, [Passing()], 3, tmp_path)
    assert record.kept_seed == seed_of(SLOT, 1)
    assert "refused" in record.attempts[0].error


def test_every_attempt_failing_leaves_the_slot_empty(tmp_path: Path) -> None:
    record = fill(SLOT, maker, [Failing()], 4, tmp_path)
    assert record.kept_seed is None
    assert record.vmap == ""
    assert len(record.attempts) == 4


def test_a_record_round_trips(tmp_path: Path) -> None:
    record = fill(SLOT, maker, [Passing()], 3, tmp_path)
    _ = write_record(tmp_path, record)
    assert read_record(tmp_path) == record


def test_a_record_of_an_empty_slot_round_trips(tmp_path: Path) -> None:
    record = SlotRecord(SLOT, (Attempt(1, (), "boom"),), None, "")
    _ = write_record(tmp_path, record)
    assert read_record(tmp_path) == record


def test_a_record_whose_kept_file_is_gone_reads_as_none(tmp_path: Path) -> None:
    record = fill(SLOT, maker, [Passing()], 3, tmp_path)
    _ = write_record(tmp_path, record)
    (tmp_path / record.vmap).unlink()
    assert read_record(tmp_path) is None


def test_a_missing_or_unreadable_record_reads_as_none(tmp_path: Path) -> None:
    assert read_record(tmp_path) is None
    _ = (tmp_path / "slot.json").write_text("{not json")
    assert read_record(tmp_path) is None


def test_fill_continues_after_the_attempts_already_tried(tmp_path: Path) -> None:
    prior = tuple(Attempt(seed_of(SLOT, n), (Verdict("fail", False, {}),)) for n in range(2))
    seen: list[int] = []

    def watching(slot: Slot, seed: int, work: Path) -> Path:
        seen.append(seed)
        return maker(slot, seed, work)

    record = fill(SLOT, watching, [Failing()], 4, tmp_path, prior)
    assert seen == [seed_of(SLOT, 2), seed_of(SLOT, 3)]
    assert [a.seed for a in record.attempts] == [seed_of(SLOT, n) for n in range(4)]
    assert record.attempts[:2] == prior


def test_fill_with_every_attempt_tried_makes_none(tmp_path: Path) -> None:
    prior = tuple(Attempt(seed_of(SLOT, n), (), "boom") for n in range(3))

    def never(slot: Slot, seed: int, work: Path) -> Path:
        _ = work
        raise AssertionError(f"made seed {seed} of {slot.stem}")

    record = fill(SLOT, never, [Passing()], 3, tmp_path, prior)
    assert record == SlotRecord(SLOT, prior, None, "")
