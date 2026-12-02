"""Tests for the game-time options a payload exports."""

from vcmi_mapgen.core.model import Guard, Keeper, Pile, Reward, Scroll
from vcmi_mapgen.vcmi.options import RW_TEXT, options_of


def test_a_guard_exports_its_amount_and_fights() -> None:
    assert options_of(Guard(12)) == {"character": "savage", "neverFlees": True, "amount": 12}


def test_a_guard_without_a_count_exports_no_amount() -> None:
    assert options_of(Guard()) == {"character": "savage", "neverFlees": True}


def test_a_pile_exports_its_amount() -> None:
    assert options_of(Pile(12)) == {"amount": 12}


KEEPER = Keeper("pikeman", 40, "Pikemen")
TEXT = "Guarded by 40 Pikemen. Fight for it?"


def test_a_keeper_exports_one_guard_stack_and_the_fight_message() -> None:
    options = options_of(KEEPER)
    assert options is not None
    assert options["guards"] == [{"type": "core:pikeman", "amount": 40}]
    message = options["guardMessage"]
    assert isinstance(message, dict)
    assert message["message"] == [0]
    assert message["exactStrings"] == [TEXT]


def test_a_keeper_without_a_name_reads_its_creature() -> None:
    options = options_of(Keeper("pikeman", 3))
    assert options is not None
    message = options["guardMessage"]
    assert isinstance(message, dict)
    assert message["exactStrings"] == ["Guarded by 3 pikeman. Fight for it?"]


def test_a_box_with_a_keeper_exports_the_guards_beside_its_reward() -> None:
    options = options_of(Reward(gold=500, keeper=KEEPER))
    assert options is not None
    assert options["guards"] == [{"type": "core:pikeman", "amount": 40}]
    assert options == {**(options_of(KEEPER) or {}), "rewardable": options["rewardable"]}


def test_a_box_without_a_keeper_exports_no_guards() -> None:
    options = options_of(Reward(gold=500))
    assert options is not None
    assert "guards" not in options
    assert options["guardMessage"] == dict(RW_TEXT)


def test_a_scroll_with_a_keeper_exports_its_spell_and_the_guards() -> None:
    keeper = Keeper("pikeman", 12, "Pikemen")
    options = options_of(Scroll("titanBolt", keeper))
    assert options is not None
    assert options["spell"] == "titanBolt"
    assert options["guards"] == [{"type": "core:pikeman", "amount": 12}]
    assert "guardMessage" in options


def test_a_scroll_without_a_keeper_exports_only_its_spell() -> None:
    assert options_of(Scroll("titanBolt")) == {"spell": "titanBolt"}
