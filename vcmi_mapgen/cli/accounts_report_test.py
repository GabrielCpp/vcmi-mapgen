"""The accounts report on literal readings."""

import json
from typing import cast

from vcmi_mapgen.cli.accounts_report import MapAccounts, first_seat, json_line, text_lines
from vcmi_mapgen.core.planning.seat_plan import SeatPlan

READING = MapAccounts(
    3,
    72,
    2,
    1.234,
    SeatPlan({}, ((100, 300), (500, 900), (1000, 3000)), (500.4, 500.4), (1.2, 0.8)),
    {14: (100, 200), 28: (300, 600), 40: (500, 1000)},
    {14: (150, 150), 28: (450, 450), 40: (800, 800)},
    {"mine": (1, 2), "pile": (3, 4), "pickup": (5, 6)},
    (700, 900),
    9,
    2,
)


def test_the_first_seat_is_the_only_one_with_the_least_days_inside_the_horizon() -> None:
    assert first_seat([5, 3, None]) == 1
    assert first_seat([3, 3, 9]) is None
    assert first_seat([41, None]) is None
    assert first_seat([None, None]) is None


def test_the_json_line_carries_every_field_of_the_reading() -> None:
    got = cast("dict[str, object]", json.loads(json_line(READING)))
    assert got["seed"] == 3 and got["seconds"] == 1.23
    assert got["forecast"] == {
        "mines": {"14": [100, 300], "28": [500, 900], "40": [1000, 3000]},
        "piles": [500, 500],
        "factor": [1.2, 0.8],
    }
    assert got["before"] == {"14": [100, 200], "28": [300, 600], "40": [500, 1000]}
    assert got["after"] == {"14": [150, 150], "28": [450, 450], "40": [800, 800]}
    assert got["share_before"] == {"14": 0.5, "28": 0.5, "40": 0.5}
    assert got["share_after"] == {"14": 1.0, "28": 1.0, "40": 1.0}
    assert got["found_piles_plain"] == [700, 900]
    assert got["dealt"] == 9 and got["missed"] == 2
    assert got["split40"] == {"mine": [1, 2], "pile": [3, 4], "pickup": [5, 6]}


def test_the_text_names_each_seat_and_each_day() -> None:
    lines = text_lines(READING)
    assert "dealt 9 missed 2" in lines[0]
    assert sum(line.startswith("  seat") for line in lines) == 2
    assert sum(line.startswith("  day") for line in lines) == 4
