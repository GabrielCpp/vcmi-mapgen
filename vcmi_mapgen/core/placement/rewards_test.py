"""Tests for the one reward builder and the payloads built on it."""

import random
from typing import cast

import pytest

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Reward
from vcmi_mapgen.core.placement.late import is_late
from vcmi_mapgen.core.placement.power import hero_power
from vcmi_mapgen.core.placement.rewards import (
    BOX_COUNT,
    BOX_MOST,
    JOIN_MOST,
    PANDORA_TIER,
    SEERHUT_TIER,
    army_pay,
    draw_reward,
    hut_pay,
    pandora_reward,
    seerhut_quest,
    teach_pay,
)
from vcmi_mapgen.core.priors.effort import RewardTier

CREATURES = {1: ["peasant"], 6: ["angel"], 7: ["archangel"]}
STACKS = RewardTier((0, 0, 1), (1000,), (5000,), (2, 4), (6, 7))


def test_draw_reward_is_seed_deterministic() -> None:
    for tier in (PANDORA_TIER, SEERHUT_TIER):
        a = draw_reward(random.Random(4), tier, CREATURES)
        assert a == draw_reward(random.Random(4), tier, CREATURES)


def test_a_stack_comes_from_one_of_the_tier_levels() -> None:
    rng = random.Random(2)
    names = {draw_reward(rng, STACKS, CREATURES).creatures[0][0] for _ in range(40)}
    assert names == {"angel", "archangel"}


def test_a_stack_with_no_creature_of_its_level_pays_experience() -> None:
    reward = draw_reward(random.Random(2), STACKS, {1: ["peasant"]})
    assert reward == Reward(experience=5000)


def test_seer_hut_tier_pays_above_the_pandora_tier() -> None:
    assert min(SEERHUT_TIER.gold) > min(PANDORA_TIER.gold)
    assert max(SEERHUT_TIER.experience) > max(PANDORA_TIER.experience)
    assert SEERHUT_TIER.creatures[1] > PANDORA_TIER.creatures[1]


def test_seer_hut_stack_is_worth_its_gold() -> None:
    rng = random.Random(3)
    creatures = {1: ["peasant"], 4: ["swordsman"], 5: ["monk"]}
    stacks = [
        r.creatures[0][0]
        for r in (draw_reward(rng, SEERHUT_TIER, creatures) for _ in range(200))
        if r.creatures
    ]
    assert stacks and set(stacks) == {"swordsman", "monk"}


def test_pandora_stack_is_worth_its_gold() -> None:
    rng = random.Random(3)
    creatures = {1: ["peasant"], 2: ["archer"], 3: ["griffin"]}
    stacks = [
        r.creatures[0][0]
        for r in (draw_reward(rng, PANDORA_TIER, creatures) for _ in range(200))
        if r.creatures
    ]
    assert stacks and set(stacks) == {"archer", "griffin"}


def test_payloads_share_one_rewardable_shape() -> None:
    pandora = pandora_reward(random.Random(1), CREATURES)
    quest = seerhut_quest(random.Random(1), "shieldOfTheDwarvenLords", CREATURES)
    assert quest.artifact == "shieldOfTheDwarvenLords"
    assert isinstance(pandora, Reward) and isinstance(quest.reward, Reward)


def _tier(catalog: Catalog, name: str) -> str | None:
    found = catalog.artifact(name)
    return None if found is None else catalog.artifact_tier(found.kind)


@pytest.mark.parametrize(
    ("owed", "major", "minor", "points"),
    [(16000, 1, 0, 4), (11500, 1, 0, 1), (6500, 0, 1, 1), (6000, 0, 0, 4), (1500, 0, 0, 1)],
)
def test_a_hut_pays_an_artifact_then_points_then_experience(
    catalog: Catalog, owed: int, major: int, minor: int, points: int
) -> None:
    pay = hut_pay(catalog, random.Random(3), owed, set())
    tier = _tier(catalog, pay.artifact)
    assert (tier == "major", tier == "minor") == (bool(major), bool(minor))
    assert sum(pay.primary) == min(points, 4)
    assert hero_power(catalog, pay) <= owed + 300


def test_a_hut_pays_experience_in_steps_of_five_hundred_up_to_five_thousand(
    catalog: Catalog,
) -> None:
    for owed in range(1500, 16001, 250):
        pay = hut_pay(catalog, random.Random(owed), owed, set())
        assert pay.experience % 500 == 0
        assert pay.experience <= 5000
        assert hero_power(catalog, pay) <= owed + 300


def test_a_hut_owed_under_a_point_pays_no_point_and_the_experience_it_can() -> None:
    pay = hut_pay(cast("Catalog", cast("object", None)), random.Random(1), 1000, set())
    assert pay == Reward(experience=1000, primary=(0, 0, 0, 0))


def test_a_hut_artifact_is_never_a_late_prize_or_a_used_name(catalog: Catalog) -> None:
    taken: set[str] = set()
    for seed in range(60):
        pay = hut_pay(catalog, random.Random(seed), 16000, taken)
        assert pay.artifact
        found = catalog.artifact(pay.artifact)
        assert found is not None
        assert not is_late(catalog, found.kind, None)
        assert pay.artifact in taken
    assert len(taken) == 60


def test_a_hut_pay_is_seed_deterministic_and_takes_its_name_into_used(catalog: Catalog) -> None:
    first: set[str] = set()
    second: set[str] = set()
    assert hut_pay(catalog, random.Random(9), 14000, first) == hut_pay(
        catalog, random.Random(9), 14000, second
    )
    assert first == second != set()


def test_a_hut_with_every_artifact_of_its_class_used_pays_without_one(catalog: Catalog) -> None:
    used = set(catalog.artifacts("major")) | set(catalog.artifacts("minor"))
    pay = hut_pay(catalog, random.Random(2), 16000, used)
    assert pay.artifact == ""
    assert hero_power(catalog, pay) <= 16300


def test_a_teach_pay_never_hands_over_an_artifact_and_stays_within_what_is_owed(
    catalog: Catalog,
) -> None:
    """Defect caught: a gift pays an artifact, which a seat with no room for its hut may not
    carry."""
    for owed in range(0, 16001, 250):
        pay = teach_pay(random.Random(owed), owed)
        assert pay.artifact == "" and not pay.spells and pay.gold == 0
        assert sum(pay.primary) <= 4 and pay.experience <= 5000 and pay.experience % 500 == 0
        assert hero_power(catalog, pay) <= owed + 300


def test_a_teach_pay_is_seed_deterministic() -> None:
    assert teach_pay(random.Random(4), 6000) == teach_pay(random.Random(4), 6000)


def _strength(catalog: Catalog, creature: str, count: int) -> int:
    return catalog.creature_strength(creature) * count


def test_a_joiner_takes_a_quarter_of_what_is_owed_up_to_the_cap(catalog: Catalog) -> None:
    small = army_pay(catalog, random.Random(1), 8000).joiner
    assert small is not None
    assert abs(_strength(catalog, small.creature, small.count) - 2000) <= catalog.creature_strength(
        small.creature
    )
    big = army_pay(catalog, random.Random(1), 24000).joiner
    assert big is not None
    assert _strength(catalog, big.creature, big.count) <= JOIN_MOST + catalog.creature_strength(
        big.creature
    )


def test_an_army_pay_under_four_thousand_has_no_joiner_and_pays_boxes(catalog: Catalog) -> None:
    pay = army_pay(catalog, random.Random(1), 3900)
    assert pay.joiner is None and len(pay.boxes) == 1


def test_an_army_pay_splits_the_rest_into_boxes_of_at_most_the_box_strength(
    catalog: Catalog,
) -> None:
    pay = army_pay(catalog, random.Random(3), 24000)
    assert len(pay.boxes) == BOX_COUNT
    for box in pay.boxes:
        creature, count = box.creatures[0]
        assert _strength(catalog, creature, count) <= BOX_MOST + catalog.creature_strength(creature)
    assert len(army_pay(catalog, random.Random(3), 9000).boxes) == 2


def test_an_army_pay_is_seed_deterministic(catalog: Catalog) -> None:
    assert army_pay(catalog, random.Random(5), 15000) == army_pay(catalog, random.Random(5), 15000)


def test_large_map_hut_and_army_pays_scale_past_small_map_caps(catalog: Catalog) -> None:
    hut = hut_pay(catalog, random.Random(7), 30000, set())
    assert hero_power(catalog, hut) >= 29000
    assert hero_power(catalog, hut) <= 30300
    gift = teach_pay(random.Random(7), 26000)
    assert hero_power(catalog, gift) >= 25000
    army = army_pay(catalog, random.Random(7), 40000)
    total_strength = sum(
        _strength(catalog, c, n) for box in army.boxes for c, n in box.creatures
    ) + (0 if army.joiner is None else _strength(catalog, army.joiner.creature, army.joiner.count))
    assert total_strength >= 38000
