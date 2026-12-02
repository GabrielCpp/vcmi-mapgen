"""Tests for the decisions record."""

import json
from pathlib import Path
from typing import cast

from vcmi_mapgen.cli.decisions import decisions_records, write_decisions
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.pipeline import ProviderRegistry
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.steps.gameplay.result import GameplayResult, SlotRanking, Stood
from vcmi_mapgen.core.steps.loot.army import ArmyDecision
from vcmi_mapgen.core.steps.loot.result import (
    LootResult,
    PocketDecision,
    PocketOutcome,
    QuestDecision,
)
from vcmi_mapgen.core.steps.roads.result import RoadsResult, SeatGift
from vcmi_mapgen.core.steps.sets.result import PlacedDecider, SeatDecider, SetsResult
from vcmi_mapgen.core.steps.vegetation.result import LootZones


def _registry(catalog: Catalog) -> tuple[ProviderRegistry, MapState, str | None, str | None]:
    fallback = catalog.random_artifact("treasure")
    dealt = catalog.random_artifact("relic")
    obj = PlacedObject.at(dealt, (4, 5), purpose=Purpose.REWARD_PICKUP)
    map_state = MapState(size=8, objs=[obj])
    held = HeldPrize(0, (4, 5), "grass", fallback)
    pocket = PocketDecision(
        level=0,
        zone=1,
        planned=True,
        kind="deep",
        tiles=((4, 5),),
        mouth=((4, 4),),
        outcome=PocketOutcome.UNGUARDED,
        ward=held.tile,
        ward_tier="relic",
        ward_held=True,
    )
    quest = QuestDecision(0, (4, 5), 1, (4, 5), 2, "x", 2, 9000)
    stood = Stood(0, 4, 5, "F", 0, "snug", False, 0, True, False, (4, 5), 0, 0)
    ranking = SlotRanking(0, "F", None, None, None, 0, (), (), (), 0, stood)
    ctx = ProviderRegistry()
    ctx.provide(LootResult(held=(held,), quests=(quest,), decisions=(pocket,), no_room=(3,)))
    ctx.provide(LootZones(candidates={0: frozenset({1})}))
    ctx.provide(GameplayResult({}, {}, {}, ranking=(ranking,)))
    return ctx, map_state, dealt.type, fallback.type


def test_a_held_slot_shows_the_artifact_that_finally_stands_there(catalog: Catalog) -> None:
    """Defect caught: the record names the artifact the loot step would have placed, not the
    one the sets step dealt onto the held slot."""
    ctx, map_state, dealt, fallback = _registry(catalog)
    records = decisions_records(catalog, ctx, map_state)
    pocket = next(r for r in records if r["section"] == "pocket")
    shown = cast(dict[str, object], cast(dict[str, object], pocket["ward"])["object"])
    assert shown["type"] == dealt
    assert shown["type"] != fallback
    slot = next(r for r in records if r["section"] == "gameplay")
    assert cast(dict[str, object], slot["stood"])["tile"] == [4, 5]


def test_every_line_is_one_record_led_by_its_section_and_level(
    catalog: Catalog, tmp_path: Path
) -> None:
    """Defect caught: a record spans lines or hides its section, so a grep for a tile or a
    section returns fragments instead of whole decisions."""
    ctx, map_state, _, _ = _registry(catalog)
    lines = write_decisions(tmp_path, catalog, ctx, map_state).read_text().splitlines()
    records = [cast(dict[str, object], json.loads(line)) for line in lines]
    assert [list(r)[:2] for r in records] == [["section", "level"]] * len(records)
    assert {r["section"] for r in records} == {
        "loot_candidates",
        "quest",
        "hut",
        "pocket",
        "gameplay",
    }
    assert all("[4,5]" in line for line in lines if '"section":"pocket"' in line)


def test_a_bound_hut_shows_its_seat_and_pay_and_a_seat_without_room_shows_a_line(
    catalog: Catalog,
) -> None:
    """Defect caught: the decisions hide which seat a hut serves, what it pays and which seat
    got no hut."""
    ctx, map_state, _, _ = _registry(catalog)
    records = decisions_records(catalog, ctx, map_state)
    quest = next(r for r in records if r["section"] == "quest")
    assert (quest["seat"], quest["pay"]) == (2, 9000)
    hut = next(r for r in records if r["section"] == "hut")
    assert (hut["seat"], hut["outcome"]) == (3, "no room")


def test_a_run_stopped_early_still_writes_its_records(catalog: Catalog, tmp_path: Path) -> None:
    """Defect caught: a --stop-after run crashes on a missing result instead of writing the
    records it has."""
    assert decisions_records(catalog, ProviderRegistry(), MapState(size=4)) == []
    path = write_decisions(tmp_path, catalog, ProviderRegistry(), MapState(size=4))
    assert path.name == "decisions.jsonl" and path.read_text() == ""


def test_the_decider_record_names_the_kind_and_each_seat_tile(catalog: Catalog) -> None:
    ctx, map_state, _dealt, _fallback = _registry(catalog)
    prize = map_state.objs[0]
    ctx.provide(SetsResult(decider=PlacedDecider("angelWings", (SeatDecider(0, prize, 31, 12e3),))))
    [record] = [r for r in decisions_records(catalog, ctx, map_state) if r["section"] == "decider"]
    assert record["kind"] == "angelWings" and record["why"] is None and record["level"] == 0
    [seat] = cast(list[dict[str, object]], record["seats"])
    assert seat["tile"] == [4, 5] and seat["days"] == 31 and seat["front"] == 12000


def test_an_empty_decider_deal_says_why(catalog: Catalog) -> None:
    ctx, map_state, _dealt, _fallback = _registry(catalog)
    ctx.provide(SetsResult(decider=PlacedDecider(why="seat 2 has no far slot")))
    [record] = [r for r in decisions_records(catalog, ctx, map_state) if r["section"] == "decider"]
    assert record["kind"] is None and record["seats"] == []
    assert record["why"] == "seat 2 has no far slot"


def test_a_seat_that_got_a_gift_shows_a_gift_record_and_no_no_room_line(
    catalog: Catalog,
) -> None:
    """Defect caught: the decisions say a seat has no hut and no pay while a gift stands on its
    road."""
    ctx, map_state, _, _ = _registry(catalog)
    ctx.provide(RoadsResult((SeatGift(3, 0, (6, 7), 2400),)))
    records = decisions_records(catalog, ctx, map_state)
    gift = next(r for r in records if r["section"] == "gift")
    assert (gift["seat"], gift["tile"], gift["level"], gift["pay"]) == (3, [6, 7], 0, 2400)
    assert not any(r["section"] == "hut" for r in records)


def test_a_seat_the_roads_left_without_a_gift_keeps_its_no_room_line(catalog: Catalog) -> None:
    ctx, map_state, _, _ = _registry(catalog)
    ctx.provide(RoadsResult((), (3,)))
    records = decisions_records(catalog, ctx, map_state)
    assert [r["seat"] for r in records if r["section"] == "hut"] == [3]
    assert not any(r["section"] == "gift" for r in records)


def test_a_box_a_joiner_and_a_short_seat_show_army_records(catalog: Catalog) -> None:
    """Defect caught: the decisions hide what the army pay stood and what found no room."""
    ctx, map_state, _, _ = _registry(catalog)
    box = ArmyDecision(0, 1, (6, 7), "pikeman", 30, 5400, 2000, False)
    join = ArmyDecision(0, 1, (8, 9), "peasant", 40, 1200, 0, True)
    ctx.provide(LootResult(army=(box, join), army_short=(0, 0, 900)))
    records = decisions_records(catalog, ctx, map_state)
    army = [r for r in records if r["section"] == "army"]
    assert [(r["kind"], r["tile"], r["seat"], r["keeper"]) for r in army] == [
        ("box", [6, 7], 1, 2000),
        ("joiner", [8, 9], 1, 0),
    ]
    short = [r for r in records if r["section"] == "army_short"]
    assert [(r["seat"], r["strength"]) for r in short] == [(2, 900)]
