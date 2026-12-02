"""Tests for the game-time options a payload exports."""

from vcmi_mapgen.core.model import (
    Gift,
    Guard,
    Joiner,
    JsonValue,
    Keeper,
    Pile,
    Quest,
    Reward,
    Scroll,
)
from vcmi_mapgen.vcmi.options import RW_TEXT, SEAT_TEXTS, options_of, payload_of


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


def _info(options: dict[str, JsonValue] | None) -> dict[str, JsonValue]:
    assert options is not None
    block = options["rewardable"]
    assert isinstance(block, dict)
    info = block["info"]
    assert isinstance(info, list)
    entry = info[0]
    assert isinstance(entry, dict)
    reward = entry["reward"]
    assert isinstance(reward, dict)
    return reward


def _quest_block(options: dict[str, JsonValue] | None) -> dict[str, JsonValue]:
    assert options is not None
    block = options["quest"]
    assert isinstance(block, dict)
    return block


def test_a_reward_exports_its_primary_points_artifact_and_spells() -> None:
    reward = Reward(primary=(1, 0, 2, 0), artifact="ringOfLife", spells=("haste", "slow"))
    out = _info(options_of(reward))
    assert out["primary"] == [1, 0, 2, 0]
    assert out["artifacts"] == ["core:ringOfLife"]
    assert out["spells"] == ["core:haste", "core:slow"]


def test_a_reward_without_them_exports_no_artifact_and_no_spell() -> None:
    out = _info(options_of(Reward(gold=500)))
    assert out["primary"] == [0, 0, 0, 0]
    assert "artifacts" not in out
    assert "spells" not in out


def test_a_hut_bound_to_a_seat_exports_its_colour_and_its_own_texts() -> None:
    block = _quest_block(options_of(Quest("ringOfLife", Reward(experience=500), 2)))
    limiter = block["limiter"]
    assert isinstance(limiter, dict)
    assert limiter["colors"] == ["tan"]
    for key, text in SEAT_TEXTS.items():
        assert block[key] == {**RW_TEXT, "message": [0], "exactStrings": [text]}


def test_an_unbound_hut_exports_no_colour_and_empty_texts() -> None:
    block = _quest_block(options_of(Quest("ringOfLife", Reward(experience=500))))
    limiter = block["limiter"]
    assert isinstance(limiter, dict)
    assert "colors" not in limiter
    for key in SEAT_TEXTS:
        assert block[key] == dict(RW_TEXT)


def test_a_hut_reads_back_with_its_reward_and_seat() -> None:
    reward = Reward(experience=2500, primary=(0, 1, 0, 1), artifact="ringOfLife", spells=("haste",))
    for quest in (Quest("capeOfVelocity", reward, 3), Quest("capeOfVelocity", Reward(gold=900))):
        assert payload_of(options_of(quest)) == quest


def test_a_reward_reads_back_with_its_new_fields() -> None:
    reward = Reward(500, 30, (("pikeman", 4),), None, (1, 1, 0, 0), "ringOfLife", ("haste",))
    assert payload_of(options_of(reward)) == reward


def test_a_gift_exports_its_colour_and_the_event_keys_beside_its_reward() -> None:
    out = options_of(Gift(Reward(experience=1500, primary=(1, 0, 0, 0)), 2))
    assert out is not None
    assert out["availableFor"] == ["tan"]
    assert (out["humanActivable"], out["aIActivable"], out["removeAfterVisit"]) == (True,) * 3
    assert "rewardable" in out and "guards" not in out


def test_a_gift_reads_back_as_a_gift_with_its_reward_and_seat() -> None:
    """Defect caught: the load reads a generated event as a plain box that pays every seat."""
    for seat in (0, 3):
        gift = Gift(Reward(experience=2500, primary=(0, 1, 0, 1)), seat)
        assert payload_of(options_of(gift)) == gift


def test_an_event_that_is_not_for_one_colour_reads_as_a_box() -> None:
    """Defect caught: a corpus event open to every player reads as a gift."""
    reward = Reward(experience=500)
    out = options_of(Gift(reward, 1))
    assert out is not None
    open_to_all = {k: v for k, v in out.items() if k != "availableFor"}
    assert payload_of(open_to_all) == reward
    two: dict[str, JsonValue] = {**out, "availableFor": ["red", "blue"]}
    assert payload_of(two) == reward


def test_a_joiner_exports_a_compliant_stack_that_does_not_grow() -> None:
    assert options_of(Joiner("pikeman", 9)) == {
        "character": "compliant",
        "noGrowing": True,
        "amount": 9,
    }


def test_a_joiner_reads_back_and_a_guard_does_not_read_as_one() -> None:
    joiner = Joiner("pikeman", 9)
    assert payload_of(options_of(joiner), "pikeman") == joiner
    assert payload_of(options_of(Guard(9)), "pikeman") == Guard(9)
