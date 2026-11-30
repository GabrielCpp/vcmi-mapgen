from vcmi_mapgen.cli.pack.judge import Verdict
from vcmi_mapgen.cli.pack.lineup import Recipe, Slot
from vcmi_mapgen.cli.pack.run import summary_lines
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
