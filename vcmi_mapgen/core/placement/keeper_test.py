"""Tests for the own guard of a prize: what it needs, and how a placed prize takes it."""

import random

import pytest

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.model import CoverIndex, Keeper, PlacedObject, Reward
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.keeper import DECIDER_DAY, Keepers, keeper_of, keeper_strength
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.power import ARTIFACT_POWER, BIG, SPLIT, price
from vcmi_mapgen.core.placement.prizes import Hold, hold_prize
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.priors.gameplay import TerrainStats

_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
REACH = frozenset((x, y) for x in range(12) for y in range(12))


def _artifact(catalog: Catalog, tier: str) -> PlacedObject:
    ident = catalog.random_artifact(tier)  # pyright: ignore[reportArgumentType]
    return PlacedObject.at(ident, (3, 3), purpose=Purpose.REWARD_PICKUP)


def test_a_prize_that_stays_free_gets_no_keeper(catalog: Catalog) -> None:
    assert Keepers(Stacks.default(3)).of(catalog, _artifact(catalog, "treasure")) is None


def test_a_small_prize_with_no_front_guard_keeps_its_whole_price(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    cost = price(ARTIFACT_POWER["minor"])
    keeper = Keepers(stacks).of(catalog, _artifact(catalog, "minor"))
    assert keeper is not None
    head = catalog.creature_strength(keeper.creature)
    assert cost <= keeper.count * head < cost + head


def test_a_front_guard_that_meets_the_price_leaves_a_small_prize_no_keeper(
    catalog: Catalog,
) -> None:
    stacks = Stacks.default(3)
    front = price(ARTIFACT_POWER["minor"])
    assert Keepers(stacks, front).of(catalog, _artifact(catalog, "minor")) is None


def test_a_big_prize_keeps_its_share_whatever_stands_in_front(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    cost = price(ARTIFACT_POWER["major"])
    assert ARTIFACT_POWER["major"] >= BIG
    keeper = Keepers(stacks, cost).of(catalog, _artifact(catalog, "major"))
    assert keeper is not None
    assert keeper.count * catalog.creature_strength(keeper.creature) >= SPLIT * cost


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
        catalog, [], CoverIndex([]), REACH, random.Random(seed), _ST, keepers=keepers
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
    ident = catalog.random_artifact("relic")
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
    ident = catalog.random_artifact("relic")
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=ident, cache=True, interactive_only=True)
    target = _target(catalog, Keepers(Stacks.default(3), front) if front else None, 1)
    hold = hold_prize(target, spec, [(4, 4)])
    assert hold is not None
    assert hold.front == front


def _decider(catalog: Catalog) -> PlacedObject:
    deciders = catalog.deciders()
    if not deciders:
        pytest.skip("no VCMI install")
    return PlacedObject.at(deciders[0], (3, 3), purpose=Purpose.REWARD_PICKUP)


def test_a_decider_with_no_front_guard_keeps_the_dated_strength(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    keeper = Keepers(stacks).of(catalog, _decider(catalog))
    assert keeper is not None
    head = catalog.creature_strength(keeper.creature)
    dated = stacks.dated(DECIDER_DAY)
    assert dated <= keeper.count * head < dated + head
    assert dated > price(ARTIFACT_POWER["relic"])


def test_a_decider_keeps_its_share_whatever_stands_in_front(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    dated = stacks.dated(DECIDER_DAY)
    keeper = Keepers(stacks, dated).of(catalog, _decider(catalog))
    assert keeper is not None
    assert keeper.count * catalog.creature_strength(keeper.creature) >= SPLIT * dated


def test_a_relic_that_is_no_decider_keeps_its_own_price(catalog: Catalog) -> None:
    stacks = Stacks.default(3)
    keeper = Keepers(stacks).of(catalog, _artifact(catalog, "relic"))
    assert keeper is not None
    head = catalog.creature_strength(keeper.creature)
    cost = price(ARTIFACT_POWER["relic"])
    assert cost <= keeper.count * head < cost + head
