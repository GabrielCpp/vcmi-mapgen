import random

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model.artifact import ArtifactSet, ArtifactTier
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.steps.sets.conftest import slot_at
from vcmi_mapgen.core.steps.sets.deal import (
    Dealer,
    deal_one,
    deal_sets,
    eligible_slots,
    set_quota,
)
from vcmi_mapgen.core.steps.sets.slots import NO_HOME, slot_tier


def test_one_set_per_72_square_counting_both_levels() -> None:
    assert set_quota(1, 36) == 1
    assert set_quota(1, 72) == 1
    assert set_quota(2, 72) == 2
    assert set_quota(2, 144) == 8


def test_only_reached_slots_with_a_tier_are_eligible() -> None:
    slots = [
        slot_at(0, 4, 50, 0, "relic"),
        slot_at(1, 1, 10, 1, "treasure"),
        slot_at(2, 2, 15, 0, "minor"),
        slot_at(3, 4, 0, NO_HOME, "major"),
        slot_at(4, 3, 25, 0, None),
    ]
    assert [s.held.tile for s in eligible_slots(slots)] == [(0, 0), (1, 0), (2, 0)]


def test_a_treasure_set_never_takes_higher_tier_slots() -> None:
    ring = ArtifactSet("ringOfTheMagi", ("collar", "ring", "cape"))
    tiers: dict[str, ArtifactTier] = {
        "collar": "treasure",
        "ring": "treasure",
        "cape": "treasure",
    }
    high_only = [
        slot_at(0, 4, 50, 0, "relic"),
        slot_at(1, 3, 30, 1, "major"),
        slot_at(2, 3, 25, 0, "major"),
    ]
    assert deal_sets(Dealer([ring], tiers, 1), high_only, random.Random(1)) == []


def test_a_treasure_set_prefers_natural_bands_and_spreads_over_homes() -> None:
    ring = ArtifactSet("ringOfTheMagi", ("collar", "ring", "cape"))
    tiers: dict[str, ArtifactTier] = {
        "collar": "treasure",
        "ring": "treasure",
        "cape": "treasure",
    }
    slots = [
        slot_at(0, 4, 60, 0, "treasure"),
        slot_at(1, 1, 12, 0, "treasure"),
        slot_at(2, 1, 10, 1, "treasure"),
        slot_at(3, 2, 20, 0, "treasure"),
    ]
    deal = deal_one(ring, slots, tiers)
    assert deal is not None
    assert [s.held.tile for s, _ in deal.parts] == [(2, 0), (1, 0), (3, 0)]


def test_mixed_tier_set_matches_every_part_to_its_slot_tier_and_spreads_homes() -> None:
    tiers: dict[str, ArtifactTier] = {
        "t": "treasure",
        "m": "minor",
        "M": "major",
        "r": "relic",
    }
    slots = [
        slot_at(0, 4, 60, 0, "relic"),
        slot_at(1, 3, 40, 0, "major"),
        slot_at(2, 3, 35, 1, "major"),
        slot_at(3, 2, 20, 1, "minor"),
        slot_at(4, 1, 10, 0, "treasure"),
        slot_at(5, 1, 8, 1, "treasure"),
    ]
    deal = deal_one(ArtifactSet("mix", ("t", "m", "M", "r")), slots, tiers)
    assert deal is not None
    by_part = {p: s for s, p in deal.parts}
    assert all(by_part[p].tier == tiers[p] for p in tiers)
    assert by_part["r"].held.tile == (0, 0)
    assert by_part["M"].held.tile == (2, 0)
    assert by_part["m"].held.tile == (3, 0)
    assert by_part["t"].held.tile == (4, 0)


def test_deals_stop_at_the_quota_and_use_each_slot_once() -> None:
    sets = [ArtifactSet("pair", ("p", "q")), ArtifactSet("trio", ("r", "s", "t"))]
    tiers: dict[str, ArtifactTier] = {
        "p": "major",
        "q": "major",
        "r": "major",
        "s": "major",
        "t": "major",
    }
    slots = [slot_at(x, 4, 40 - x, x % 2, "major") for x in range(6)]
    deals = deal_sets(Dealer(sets, tiers, 2), slots, random.Random(1))
    assert sorted(d.name for d in deals) == ["pair", "trio"]
    used = [s.held.tile for d in deals for s, _ in d.parts]
    assert len(used) == len(set(used)) == 5


def test_no_set_is_dealt_when_too_few_slots_fit_it() -> None:
    sets = [ArtifactSet("trio", ("r", "s", "t"))]
    tiers: dict[str, ArtifactTier] = {"r": "major", "s": "major", "t": "major"}
    slots = [
        slot_at(0, 4, 40, 0, "major"),
        slot_at(1, 4, 30, 1, "major"),
        slot_at(2, 2, 5, 0, "treasure"),
    ]
    assert deal_sets(Dealer(sets, tiers, 1), slots, random.Random(1)) == []


def test_slot_tier_reads_tiered_and_untiered_random_artifacts(catalog: Catalog) -> None:
    for tier in ("treasure", "minor", "major", "relic"):
        ident = catalog.random_artifact(tier)
        assert slot_tier(catalog, HeldPrize(0, (1, 1), "grass", ident)) == tier
    untiered = [
        i
        for i in catalog.by_context(PlacementContext.GUARDED_PICKUP, "grass")
        if catalog.artifact_tier(i.kind) is None and catalog.can_roll_late(i.kind)
    ]
    assert untiered
    assert slot_tier(catalog, HeldPrize(0, (1, 1), "grass", untiered[0])) == "relic"
