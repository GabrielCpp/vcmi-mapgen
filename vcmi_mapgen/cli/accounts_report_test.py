"""The accounts report on literal readings."""

import json
from typing import cast

from vcmi_mapgen.cli.accounts_report import (
    ArmyReading,
    HeroReading,
    HomeReading,
    MapAccounts,
    SeatHut,
    first_seat,
    json_line,
    text_lines,
)
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.reading.flyer import LoneFlyer
from vcmi_mapgen.core.steps.loot.home import PayDecision

READING = MapAccounts(
    3,
    72,
    2,
    1.234,
    SeatPlan(
        {},
        ((100, 300), (500, 900), (1000, 3000)),
        (500.4, 500.4),
        (1.2, 0.8),
        army=((0, 0), (0, 2000), (0, 4000)),
        army_owed=(0, 3000),
    ),
    {14: (100, 200), 28: (300, 600), 40: (500, 1000)},
    {14: (150, 150), 28: (450, 450), 40: (800, 800)},
    {"mine": (1, 2), "pile": (3, 4), "pickup": (5, 6)},
    (700, 900),
    9,
    2,
    HeroReading(
        {14: (0, 4000), 28: (0, 6000), 40: (0, 9000)},
        {14: (0, 5000), 28: (0, 7000), 40: (0, 10000)},
        (SeatHut(3000, 12, ""), SeatHut(0, None, "no room")),
        (SeatHut(0, None, "no gift"), SeatHut(1800, 9, "")),
        (1, 0),
    ),
    ArmyReading(
        {14: (0, 1000), 28: (0, 2000), 40: (0, 5000)}, (0, 2900), (0, 100), (0, 2), (0, 1), (0, 0)
    ),
    HomeReading(
        (PayDecision(0, 8, (("gold", 50),), (), 50, 0), PayDecision(0, 15, (), (3, 3, 3), 0, 300)),
        {14: (100, 200), 28: (400, 600), 40: (700, 1000)},
        {14: (0, 1000), 28: (0, 2000), 40: (0, 4000)},
    ),
    (
        LoneFlyer({14: (150, 5150), 28: (450, 8450), 40: (7400, 14800)}, 47),
        LoneFlyer({14: (150, 5150), 28: (450, 8450), 40: (800, 16000)}, None),
    ),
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


def test_a_seat_with_a_gift_shows_its_pay_day_beside_the_hut() -> None:
    """Defect caught: the report shows a seat with no hut as unpaid while a gift pays it."""
    lines = text_lines(READING)
    assert any("hut seat 1" in line and "gift pays 1800 on day 9" in line for line in lines)
    assert not any("hut seat 0" in line and "gift" in line for line in lines)
    got = cast("dict[str, object]", json.loads(json_line(READING)))
    assert got["gifts"] == [
        {"pay": 0, "day": None, "reason": "no gift"},
        {"pay": 1800, "day": 9, "reason": ""},
    ]


def test_the_army_rows_and_the_sum_of_the_three_accounts_are_reported() -> None:
    """Defect caught: the report hides the army account or sums the wrong accounts."""
    got = cast("dict[str, object]", json.loads(json_line(READING)))
    assert got["army"] == {"14": [0, 1000], "28": [0, 2000], "40": [0, 5000]}
    assert got["army_owed"] == [0, 3000] and got["army_short"] == [0, 100]
    assert got["army_stood"] == [0, 2900] and got["army_boxes"] == [0, 2]
    assert got["sum"] == {"14": [150, 5150], "28": [450, 8450], "40": [800, 14800]}
    lines = text_lines(READING)
    assert any("army seat 1 owed 3000 stood 2900 short 100 boxes 2 joiners 1" in x for x in lines)
    assert sum(x.startswith("  sum day") for x in lines) == 3


def test_the_home_pays_are_reported_beside_the_floor() -> None:
    """Defect caught: the report counts the home pay in the accounts but never shows it."""
    got = cast("dict[str, object]", json.loads(json_line(READING)))
    assert got["seats"] == 2 and got["floor"] == 0.5
    assert got["pay_resources"] == {"14": [50, 0], "28": [50, 0], "40": [50, 0]}
    assert got["pay_creatures"] == {"14": [0, 0], "28": [300, 0], "40": [300, 0]}
    assert got["sum_unpaid"] == {"14": [100, 5200], "28": [400, 8600], "40": [700, 14000]}
    assert got["town_unpaid"] == {"14": [100, 200], "28": [400, 600], "40": [700, 1000]}
    lines = text_lines(READING)
    assert "  pay seat 0 days 8 15 resources worth 50 creatures strength 300" in lines
    assert any("before the home pay [100, 5200]" in x and "floor 0.5" in x for x in lines)


def test_each_seat_s_flight_is_reported_beside_its_walk() -> None:
    """Defect caught: the report shows what a flyer gains without what the same seat walks to."""
    lines = text_lines(READING)
    assert any(
        "flyer seat 0 from day 28: day 40 7400 walking 800" in x
        and "share 0.029 walking 0.029" in x
        and "first late prize day 47" in x
        for x in lines
    )
    assert any(
        "flyer seat 1 from day 28: day 40 16000 walking 14800" in x and "late prize none" in x
        for x in lines
    )
    got = cast("dict[str, object]", json.loads(json_line(READING)))
    assert got["flight_day"] == 28
    assert got["flyer"] == [
        {"sum40": [7400, 14800], "share": 150 / 5150, "late": 47},
        {"sum40": [800, 16000], "share": 150 / 5150, "late": None},
    ]
