"""Tests for the power of a prize and its price."""

from typing import final

from vcmi_mapgen.core.model import (
    Footprint,
    Guard,
    Identity,
    Keeper,
    Prison,
    Reward,
    Role,
    Scroll,
)
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.placement.power import (
    ARTIFACT_POWER,
    BIG,
    POINT_POWER,
    SPELL_POWER,
    SPLIT,
    front_floor,
    guard_floor,
    hero_power,
    power,
    price,
)

KINDS: dict[str, ArtifactTier] = {"avarnd3": "major", "avawolf": "treasure"}
HEADS = {"pikeman": 80, "griffin": 351}
SPELLS = {"titanBolt": 5, "armageddon": 4, "haste": 1}


@final
class _Catalog:
    def artifact(self, name: str) -> Identity | None:
        if name != "angelicAlliance":
            return None
        return Identity("artifact", name, "avarnd3", Footprint.one(Role.VISIT))

    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        return KINDS.get(kind.lower())

    def creature_strength(self, creature: str) -> int:
        return HEADS.get(creature, 0)

    def spell_level(self, spell: str) -> int:
        return SPELLS.get(spell, 0)

    def can_roll_late(self, _kind: str) -> bool:
        return False

    def rolls_prize(self, kind: str) -> bool:
        return kind == "avxtomb0"

    def hero_gain(self, kind: str) -> int:
        return 6000 if kind == "avxtomb0" else 0


def _power(kind: str, payload: Guard | Keeper | Prison | Reward | Scroll | None = None) -> int:
    return power(_Catalog(), kind, payload)  # pyright: ignore[reportArgumentType]


def test_an_artifact_has_its_class_power_random_or_named() -> None:
    assert _power("avarnd3") == ARTIFACT_POWER["major"]
    assert _power("AvaWolf") == ARTIFACT_POWER["treasure"]


def test_a_keeper_does_not_change_an_artifacts_power() -> None:
    assert _power("avarnd3", Keeper("pikeman", 10)) == ARTIFACT_POWER["major"]


def test_a_box_has_gold_experience_and_creatures() -> None:
    reward = Reward(gold=1000, experience=1000, creatures=(("pikeman", 10), ("griffin", 2)))
    assert _power("pandoraBox", reward) == 1000 + 1200 + 800 + 702


def test_a_box_with_a_keeper_has_the_power_of_its_reward() -> None:
    assert _power("pandoraBox", Reward(gold=3000, keeper=Keeper("pikeman", 5))) == 3000


def test_other_objects_have_no_power() -> None:
    assert _power("avtrndm0") == 0
    assert _power("avmonst1", Guard(5)) == 0
    assert _power("pandoraBox", Reward()) == 0


def test_the_class_prices_follow_the_rule() -> None:
    assert [price(ARTIFACT_POWER[t]) for t in ("treasure", "minor", "major", "relic")] == [
        0,
        4000,
        11500,
        31500,
    ]


def test_a_prize_whose_cost_is_under_two_thousand_is_free() -> None:
    assert price(2999) == 0
    assert price(3000) == 2000
    assert price(0) == 0


def test_big_starts_at_a_major() -> None:
    assert ARTIFACT_POWER["major"] == BIG


def test_a_front_stack_meets_the_price_of_a_small_prize_and_a_share_of_a_big_one() -> None:
    assert front_floor(ARTIFACT_POWER["treasure"]) == 0
    assert front_floor(ARTIFACT_POWER["minor"]) == 4000
    assert front_floor(ARTIFACT_POWER["major"]) == SPLIT * 11500
    assert front_floor(ARTIFACT_POWER["relic"]) == SPLIT * 31500


def test_the_guard_in_front_of_an_artifact_stands_at_no_floor() -> None:
    """Defect caught: the front guard of a major stood at the floor of its price, a level
    over the corpus, while the artifact kept a stack of its own as well."""
    cat = _Catalog()
    assert guard_floor(cat, "avarnd3", None) == 0  # pyright: ignore[reportArgumentType]
    box = Reward(gold=30000)
    assert guard_floor(cat, "avtbox0", box) == front_floor(30000)  # pyright: ignore[reportArgumentType]


def test_a_scroll_has_the_power_of_its_spell_level() -> None:
    assert _power("avascrl0", Scroll("titanBolt")) == ARTIFACT_POWER["relic"]
    assert _power("avascrl0", Scroll("armageddon")) == ARTIFACT_POWER["major"]
    assert _power("avascrl0", Scroll("haste")) == 0
    assert _power("avascrl0", Scroll("unknown")) == 0


def test_a_reward_prices_its_points_experience_artifact_and_spell_levels() -> None:
    reward = Reward(experience=1000, primary=(1, 0, 1, 0), artifact="angelicAlliance")
    assert hero_power(_Catalog(), reward) == round(1200 + 2 * POINT_POWER + ARTIFACT_POWER["major"])  # pyright: ignore[reportArgumentType]
    taught = Reward(spells=("titanBolt", "haste", "unknown"))
    assert hero_power(_Catalog(), taught) == 6 * SPELL_POWER  # pyright: ignore[reportArgumentType]


def test_an_artifact_the_catalog_does_not_know_adds_no_power() -> None:
    assert hero_power(_Catalog(), Reward(artifact="nothing")) == 0  # pyright: ignore[reportArgumentType]


def test_a_hut_has_the_power_of_what_it_pays_besides_its_gold_and_stacks() -> None:
    reward = Reward(gold=2000, primary=(0, 0, 0, 2))
    assert _power("avaseer", reward) == 2000 + 2 * POINT_POWER


def test_a_prize_the_game_rolls_has_the_worth_of_its_roll() -> None:
    assert _power("avxtomb0") == 6000
    assert _power("avawolf") == ARTIFACT_POWER["treasure"]


def test_a_guard_has_the_worth_of_the_treasure_it_carries() -> None:
    guard = Guard(5, gold=1500, artifact="angelicAlliance")
    assert _power("avmonst1", guard) == 1500 + ARTIFACT_POWER["major"]


def test_a_prison_adds_the_strength_of_its_army() -> None:
    bare = _power("avxprsn0", Prison(1000, "orrin"))
    armed = _power("avxprsn0", Prison(1000, "orrin", (("griffin", 4),)))
    assert armed - bare == 4 * 351
