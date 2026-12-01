"""Tests for the game-time options a payload exports."""

from vcmi_mapgen.core.model import Guard
from vcmi_mapgen.vcmi.options import options_of


def test_a_guard_exports_its_amount_and_fights() -> None:
    assert options_of(Guard(12)) == {"character": "savage", "neverFlees": True, "amount": 12}


def test_a_guard_without_a_count_exports_no_amount() -> None:
    assert options_of(Guard()) == {"character": "savage", "neverFlees": True}
