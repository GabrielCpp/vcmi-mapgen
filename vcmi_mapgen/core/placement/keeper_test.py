"""Tests for the own guard of a prize: what it needs, and how a placed prize takes it."""

import math
import random
from dataclasses import replace

import pytest

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.model import CoverIndex, Keeper, PlacedObject, Reward, Scroll
from vcmi_mapgen.core.model.artifact import MAX_GUARD_LEVEL, ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.keeper import (
    LEAST_SHARE,
    Keepers,
    keeper_of,
    keeper_strength,
    own_need,
)
from vcmi_mapgen.core.placement.late import LATE_DAY, is_late
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.power import ARTIFACT_POWER, SPLIT, price
from vcmi_mapgen.core.placement.prizes import Hold, hold_prize
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.priors.gameplay import TerrainStats

_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
REACH = frozenset((x, y) for x in range(12) for y in range(12))


def _artifact(catalog: Catalog, tier: ArtifactTier) -> PlacedObject:
    ident = catalog.random_artifact(tier)
    return PlacedObject.at(ident, (3, 3), purpose=Purpose.REWARD_PICKUP)


def _drawing(level: int, tier: ArtifactTier) -> Stacks:
    counts = tuple(1 if i == level else 0 for i in range(level + 1))
    return replace(Stacks.default(3), artifact_guards={tier: counts})


def test_an_artifact_whose_class_draws_level_zero_gets_no_keeper(catalog: Catalog) -> None:
    assert Keepers(_drawing(0, "major")).of(catalog, _artifact(catalog, "major")) is None


@pytest.mark.parametrize(("tier", "level"), [("treasure", 1), ("minor", 3), ("major", 5)])
def test_an_artifact_keeps_a_stack_of_the_level_its_class_draws(
    catalog: Catalog, tier: ArtifactTier, level: int
) -> None:
    stacks = _drawing(level, tier)
    own = _strength(catalog, Keepers(stacks).of(catalog, _artifact(catalog, tier)))
    assert stacks.ladder.level_of(own) == level
    assert own >= stacks.strength(level)


def test_a_front_guard_covering_an_artifacts_own_guard_suppresses_it(catalog: Catalog) -> None:
    """Defect caught: a minor behind a front guard that already covered its drawn level still
    kept its own stack, so heroes fought two guards for one artifact."""
    stacks = _drawing(3, "minor")
    obj = _artifact(catalog, "minor")
    assert Keepers(stacks, stacks.strength(3)).of(catalog, obj) is None
    assert Keepers(stacks, 90000.0).of(catalog, obj) is None


def test_a_front_guard_leaving_a_shortfall_sizes_an_artifacts_own_guard(catalog: Catalog) -> None:
    stacks = _drawing(3, "minor")
    obj = _artifact(catalog, "minor")
    own_full = stacks.strength(3)
    front = own_full * 0.5
    want = own_need(own_full, front, False)
    assert want >= LEAST_SHARE * own_full
    assert Keepers(stacks, front).of(catalog, obj) == stacks.keep(catalog, want, (obj.x, obj.y))


@pytest.mark.parametrize("tier", ["treasure", "minor", "major"])
def test_artifact_level_caps_levels_above_its_class(tier: ArtifactTier) -> None:
    cap = MAX_GUARD_LEVEL[tier]
    over_only = tuple(0 if i <= cap else 10 for i in range(8))
    capped = replace(Stacks.default(3), artifact_guards={tier: over_only})
    assert {capped.artifact_level(tier, (x, y)) for x in range(10) for y in range(10)} == {0}

    mixed = tuple(0 if i == 0 else (1 if i <= cap else 100) for i in range(8))
    stacks = replace(Stacks.default(3), artifact_guards={tier: mixed})
    drawn = {stacks.artifact_level(tier, (x, y)) for x in range(10) for y in range(10)}
    assert drawn
    assert all(1 <= lvl <= cap for lvl in drawn)


def test_the_artifact_level_draws_only_the_levels_its_class_has() -> None:
    stacks = replace(Stacks.default(3), artifact_guards={"minor": (1, 0, 3)})
    drawn = {stacks.artifact_level("minor", (x, y)) for x in range(10) for y in range(10)}
    assert drawn == {0, 2}
    assert stacks.artifact_level("relic", (1, 1)) == 0


def test_the_same_seed_and_tile_give_the_same_keeper(catalog: Catalog) -> None:
    obj = _artifact(catalog, "relic")
    assert Keepers(Stacks.default(5)).of(catalog, obj) == Keepers(Stacks.default(5)).of(
        catalog, obj
    )


def test_keeper_strength_reads_the_pickup_and_the_box(catalog: Catalog) -> None:
    heads = catalog.creature_strength("pikeman")
    pick = _artifact(catalog, "major")
    pick.payload = Keeper("pikeman", 10)
    box = _artifact(catalog, "major")
    box.payload = Reward(gold=5, keeper=Keeper("pikeman", 4))
    bare = _artifact(catalog, "major")
    assert keeper_strength(catalog, pick) == 10 * heads
    assert keeper_strength(catalog, box) == 4 * heads
    assert keeper_strength(catalog, bare) == 0
    assert keeper_of(bare) is None


def _target(catalog: Catalog, keepers: Keepers | None, seed: int) -> PlaceTarget:
    return PlaceTarget(
        catalog, [], CoverIndex([]), REACH, random.Random(seed), _ST, keepers=keepers, ground=()
    )


def test_a_placed_artifact_takes_the_keeper(catalog: Catalog) -> None:
    ident = catalog.random_artifact("relic")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, cache=True, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3)), 1)
    assert place_one(target, spec, 4, 4)
    assert isinstance(target.objs[0].payload, Keeper)


def test_a_placed_box_keeps_its_reward_and_takes_the_keeper_beside_it(catalog: Catalog) -> None:
    boxes = [
        i
        for i in catalog.candidates(Purpose.REWARD_PICKUP, "grass")
        if i.type in catalog.types_with(Trait.REWARD_BOX)
    ]
    reward = Reward(gold=30000)
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=boxes[0], payload=reward, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3)), 1)
    assert place_one(target, spec, 4, 4)
    payload = target.objs[0].payload
    assert isinstance(payload, Reward)
    assert payload.gold == 30000
    assert payload.keeper is not None


def test_the_keeper_draws_nothing_from_the_target_stream(catalog: Catalog) -> None:
    ident = catalog.random_artifact("major")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, cache=True, interactive_only=True)
    plain, kept = _target(catalog, None, 7), _target(catalog, Keepers(Stacks.default(3)), 7)
    assert place_one(plain, spec, 4, 4) and place_one(kept, spec, 4, 4)
    assert plain.rng.getstate() == kept.rng.getstate()
    assert plain.objs[0].payload is None


def test_a_held_prize_carries_the_front_strength_of_its_target(catalog: Catalog) -> None:
    ident = catalog.random_artifact("relic")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, cache=True, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3), 4000.0), 1)
    hold = hold_prize(target, spec, [(4, 4)])
    assert hold == Hold((4, 4), ident, 4000.0)
    assert hold is not None
    assert hold.at(0, "grass").front == 4000.0
    assert not target.objs


@pytest.mark.parametrize("front", [0, 5])
def test_a_hold_with_no_keepers_has_front_zero(catalog: Catalog, front: int) -> None:
    ident = catalog.random_artifact("major")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, cache=True, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3), front) if front else None, 1)
    hold = hold_prize(target, spec, [(4, 4)])
    assert hold is not None
    assert hold.front == front


def _scroll(catalog: Catalog, spell: str) -> PlacedObject:
    return PlacedObject.at(
        catalog.spell_scroll(spell), (3, 3), purpose=Purpose.REWARD_PICKUP, payload=Scroll(spell)
    )


FLIGHT_ARTIFACTS = ("angelWings", "tomeOfAirMagic", "spellbindersHat")
FLIGHT_SPELLS = ("fly", "dimensionDoor")


def _flight(catalog: Catalog) -> list[PlacedObject]:
    pool = catalog.candidates(Purpose.REWARD_PICKUP, "grass")
    named = [i for i in pool if i.subtype in FLIGHT_ARTIFACTS]
    arts = [PlacedObject.at(i, (3, 3), purpose=Purpose.REWARD_PICKUP) for i in named]
    return arts + [_scroll(catalog, spell) for spell in FLIGHT_SPELLS]


def _late(catalog: Catalog) -> list[PlacedObject]:
    return [_artifact(catalog, "relic"), _scroll(catalog, "titanBolt"), *_flight(catalog)]


def test_every_source_of_flight_the_map_places_is_a_late_prize(catalog: Catalog) -> None:
    """Defect caught: a scroll of fly or the angel wings stood as an early prize, so one seat
    crossed every border guard in its first weeks."""
    flight = _flight(catalog)
    assert len(flight) == len(FLIGHT_ARTIFACTS) + len(FLIGHT_SPELLS)
    assert all(is_late(catalog, o.kind, o.payload) for o in flight)


def _strength(catalog: Catalog, keeper: Keeper | None) -> float:
    assert keeper is not None
    return catalog.creature_strength(keeper.creature) * keeper.count


def test_a_late_prize_with_no_front_guard_keeps_the_holding_strength(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    holding = stacks.strength(stacks.ladder.holding(LATE_DAY))
    assert holding > price(ARTIFACT_POWER["relic"])
    for obj in _late(catalog):
        assert _strength(catalog, Keepers(stacks).of(catalog, obj)) >= holding


@pytest.mark.parametrize("share", [0.5, 1.0, 2.0])
def test_a_late_prize_keeps_the_holding_strength_whatever_stands_in_front(
    catalog: Catalog, share: float
) -> None:
    """Defect caught: a relic behind a strong front guard kept under the holding strength on
    itself, so a hero who flew past the front guard held it before `LATE_DAY`."""
    stacks = Stacks.default(3)
    holding = stacks.holding(LATE_DAY)
    for obj in _late(catalog):
        own = _strength(catalog, Keepers(stacks, share * holding).of(catalog, obj))
        assert own >= holding


def test_a_fourth_level_scroll_is_priced_as_a_major_artifact(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    keeper = Keepers(stacks).of(catalog, _scroll(catalog, "armageddon"))
    cost = price(ARTIFACT_POWER["major"])
    head = catalog.creature_strength(keeper.creature) if keeper else 0
    assert keeper is not None
    assert cost <= keeper.count * head < cost + head


def test_a_placed_fifth_level_scroll_keeps_its_spell_and_takes_a_keeper(
    catalog: Catalog,
) -> None:
    ident = catalog.spell_scroll("titanBolt")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3)), 1)
    assert place_one(target, spec, 4, 4)
    payload = target.objs[0].payload
    assert isinstance(payload, Scroll)
    assert payload.spell == "titanBolt"
    assert payload.keeper is not None
    assert keeper_of(target.objs[0]) == payload.keeper


def test_a_target_with_no_keepers_refuses_a_late_prize_and_places_a_minor_one(
    catalog: Catalog,
) -> None:
    target = _target(catalog, None, 1)
    for ident in (catalog.random_artifact("relic"), catalog.spell_scroll("titanBolt")):
        spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, interactive_only=True)
        assert not place_one(target, spec, 4, 4)
    assert not target.objs
    assert not target.cover.claims
    minor = PlaceSpec(
        Purpose.REWARD_PICKUP, ident=catalog.random_artifact("minor"), interactive_only=True
    )
    assert place_one(target, minor, 4, 4)


def test_an_object_with_a_garrison_reads_it_with_no_keeper(catalog: Catalog) -> None:
    utopia = PlacedObject.at(catalog.identity_of("avsutop0"), (3, 3), purpose=Purpose.BANK)
    assert keeper_strength(catalog, utopia) == catalog.garrison("avsutop0") > 80000
    utopia.payload = Keeper("pikeman", 2)
    assert keeper_strength(catalog, utopia) == catalog.garrison("avsutop0")


def test_a_front_guard_that_covers_the_price_needs_no_own_guard() -> None:
    assert own_need(5000.0, 5000.0, False) == 0.0
    assert own_need(5000.0, 9000.0, False) == 0.0


def test_a_big_prize_keeps_its_split_of_the_price_whatever_the_front() -> None:
    assert own_need(10000.0, 10000.0, True) == SPLIT * 10000.0
    assert own_need(10000.0, 0.0, True) == 10000.0


def test_an_own_guard_under_the_least_share_is_not_written() -> None:
    cost = 10000.0
    front = cost * math.sqrt(1 - (LEAST_SHARE * 0.9) ** 2)
    assert own_need(cost, front, False) == 0.0
    assert own_need(0.0, 0.0, True) == 0.0
    assert own_need(-5.0, 0.0, False) == 0.0


def test_the_own_guard_and_the_front_guard_make_up_the_price_together() -> None:
    assert own_need(5000.0, 3000.0, False) == pytest.approx(4000.0)
