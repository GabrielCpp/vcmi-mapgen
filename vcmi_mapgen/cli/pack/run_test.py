from vcmi_mapgen.cli.pack.judge import Verdict
from vcmi_mapgen.cli.pack.lineup import Recipe, Slot
from vcmi_mapgen.cli.pack.run import split_resume, summary_lines
from vcmi_mapgen.cli.pack.select import Attempt, SlotRecord


def record(index: int, water: str, shares: list[float | None], kept: bool) -> SlotRecord:
    slot = Slot(index, Recipe(36, 2, water, False))
    attempts = tuple(
        Attempt(
            n,
            (
                Verdict(
                    "reading", s is not None and s >= 0.5, {"fair_share": -1.0 if s is None else s}
                ),
            ),
        )
        for n, s in enumerate(shares)
    )
    return SlotRecord(slot, attempts, 0 if kept else None, "x" if kept else "")


def test_the_fair_share_line_counts_every_attempt_that_read_a_share() -> None:
    records = [
        record(0, "none", [0.2, 0.9], True),
        record(1, "topology", [0.4, None, 0.6], True),
    ]
    lines = summary_lines(records)
    assert "  36: 2 slots, 2 kept, 0 empty, 5 attempts" in lines
    assert "  36 none: 2 attempts, 0 errors, 1 reading, 0 play" in lines
    assert "  36: 0.200, 0.500, 0.900 over 4 attempts" in lines


def test_a_rerun_skips_kept_and_tried_out_slots_and_continues_the_rest() -> None:
    kept = record(0, "none", [0.9], True)
    out = record(1, "none", [0.1, 0.2, 0.3], False)
    part = record(2, "none", [0.1], False)
    fresh = Slot(3, Recipe(36, 2, "none", False))
    slots = [kept.slot, out.slot, part.slot, fresh]
    saved = {kept.slot.stem: kept, out.slot.stem: out, part.slot.stem: part}
    resume = split_resume(slots, saved, 3)
    assert list(resume.kept) == [kept.slot.stem]
    assert list(resume.tried_out) == [out.slot.stem]
    assert resume.to_fill == [(part.slot, part.attempts), (fresh, ())]


def test_a_higher_attempt_count_reopens_a_tried_out_slot() -> None:
    out = record(1, "none", [0.1, 0.2, 0.3], False)
    resume = split_resume([out.slot], {out.slot.stem: out}, 5)
    assert not resume.tried_out
    assert resume.to_fill == [(out.slot, out.attempts)]
