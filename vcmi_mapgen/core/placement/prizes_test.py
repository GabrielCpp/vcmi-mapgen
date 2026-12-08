import random
from collections import Counter

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.model import CoverIndex, Guard, Identity, Keeper, Reward
from vcmi_mapgen.core.model.artifact import TIERS, ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.prizes import PrizePools, basket_artifact, carry_in_guard
from vcmi_mapgen.core.priors.gameplay import TerrainStats


def _arts(catalog: Catalog) -> dict[ArtifactTier, Identity]:
    return {t: catalog.random_artifact(t) for t in TIERS}


def test_a_basket_draws_only_the_classes_it_weighs(catalog: Catalog) -> None:
    arts = _arts(catalog)
    rng = random.Random(1)
    drawn = Counter(basket_artifact(rng, arts, {"major": 1, "relic": 3}) for _ in range(400))
    assert set(drawn) == {arts["major"], arts["relic"]}
    assert drawn[arts["relic"]] > drawn[arts["major"]]


def test_an_empty_basket_draws_nothing(catalog: Catalog) -> None:
    assert basket_artifact(random.Random(1), _arts(catalog), {"minor": 0}) is None


def test_the_scroll_pool_holds_fly_and_dimension_door(catalog: Catalog) -> None:
    scrolls = PrizePools.of(catalog, "grass").chest_kind_pools[Trait.SCROLL]
    assert {"fly", "dimensionDoor"} <= {i.subtype for i in scrolls}


def _carried(catalog: Catalog, reward: Reward, seed: int) -> PlaceTarget:
    reach = frozenset((x, y) for x in range(8) for y in range(8))
    ground = [[int(Terrain.GRASS)] * 8 for _ in range(8)]
    st = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
    target = PlaceTarget(catalog, [], CoverIndex([]), reach, random.Random(seed), st, ground=ground)
    box = PrizePools.of(catalog, "grass").boxes[0]
    spec = PlaceSpec(Purpose.REWARD_PICKUP, ident=box, payload=reward, interactive_only=True)
    assert place_one(target, spec, 4, 4)
    carry_in_guard(target)
    return target


def test_a_guard_carries_the_gold_its_box_held_at_the_corpus_share(catalog: Catalog) -> None:
    """Defect caught: every gold grant behind a guard stands in a Pandora's Box, where the
    corpus gives two in three in the monster that guards it."""
    reward = Reward(gold=5000, keeper=Keeper("griffin", 12))
    carried = [_carried(catalog, reward, seed).objs for seed in range(300)]
    guards = [objs[0] for objs in carried if objs[0].purpose == Purpose.GUARD]
    assert all(len(objs) == 1 for objs in carried)
    assert 170 <= len(guards) <= 230
    assert {(g.kind, g.payload, (g.x, g.y)) for g in guards} == {
        (catalog.monster("griffin").kind, Guard(12, gold=5000), (4, 4))
    }


def test_a_box_with_more_than_gold_or_no_own_guard_stays_a_box(catalog: Catalog) -> None:
    """Defect caught: a monster takes a box whose experience it cannot hand over, or one no
    guard holds, and the grant is lost or comes free of its guard."""
    for reward in (
        Reward(gold=5000, experience=1000, keeper=Keeper("griffin", 12)),
        Reward(gold=5000),
        Reward(experience=5000, keeper=Keeper("griffin", 12)),
    ):
        for seed in range(20):
            (box,) = _carried(catalog, reward, seed).objs
            assert box.payload == reward
