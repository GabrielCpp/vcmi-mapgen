import random

import pytest

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.priors.counts import (
    MINE_CURVE,
    TOWN_CURVE,
    CountCurve,
    FamilyCurves,
    FamilyFit,
)
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.reading.families import dwelling_family, mine_family
from vcmi_mapgen.core.reading.mines import MapMeasure
from vcmi_mapgen.core.steps.gameplay.quota import (
    Abundance,
    CountRule,
    CurveRule,
    Group,
    MapCount,
    RateRule,
    family_quota,
    group_rules,
    paired,
    split,
)

ORE, WOOD, MILL = mine_family("orePit"), mine_family("sawmill"), mine_family("windmill")
GEMS, SULFUR = mine_family("gemPond"), mine_family("sulfurDune")


def _stats(tiles: int, counts: dict[str, int]) -> TerrainStats:
    return TerrainStats(tiles, counts, {}, {}, {}, {}, [], [], [], 0.0, {})


def test_the_rate_rule_follows_the_corpus_rate_per_tile() -> None:
    st = _stats(100, {Purpose.BANK: 5})
    assert RateRule([(200, st), (200, st)], Purpose.BANK).expected() == 20


def test_the_curve_rule_reads_the_curve_at_the_map_measure() -> None:
    curve = CountCurve(0.0, 0.5, 1.0)
    assert CurveRule(curve, MapMeasure(400, 2)).expected() == 40


def test_the_density_multiplier_scales_every_count() -> None:
    st = _stats(100, {Purpose.BANK: 10})
    groups = [Group((Purpose.BANK,), RateRule([(100, st)], Purpose.BANK))]
    assert family_quota(groups, {}, Abundance(0.5, 0.0), 0, random.Random(1))[Purpose.BANK] == 5


def test_standing_towns_count_inside_the_town_quota() -> None:
    st = _stats(100, {Purpose.TOWN: 3})
    groups = [Group((Purpose.TOWN,), RateRule([(100, st)], Purpose.TOWN))]
    assert family_quota(groups, {}, Abundance(1.0, 0.0), 2, random.Random(1))[Purpose.TOWN] == 1


def test_split_gives_the_remainder_to_the_largest_fractions() -> None:
    assert split(5, {"a": 1.0, "b": 1.0, "c": 2.0}) == {"a": 1, "b": 1, "c": 3}


def test_split_shares_evenly_when_every_weight_is_zero() -> None:
    assert split(4, {"a": 0.0, "b": 0.0}) == {"a": 2, "b": 2}


def test_resource_mines_follow_the_curve_and_split_by_corpus_count() -> None:
    corpus = {GEMS: [3, 3], SULFUR: [1, 1]}
    count = MapCount([], MapMeasure(64, 1), ["gemPond", "sulfurDune"], corpus)
    groups = group_rules(CountCurve(0.0, 0.5, 0.0), TOWN_CURVE, count)
    quota = family_quota(groups, corpus, Abundance(1.0, 0.0), 0, random.Random(1))
    assert (quota[GEMS], quota[SULFUR]) == (6, 2)


def test_the_town_pair_stays_out_of_the_mine_quota() -> None:
    corpus = {ORE: [3], WOOD: [3], GEMS: [3]}
    count = MapCount([], MapMeasure(64, 1), ["orePit", "sawmill", "gemPond"], corpus)
    groups = group_rules(CountCurve(0.0, 0.5, 0.0), TOWN_CURVE, count)
    quota = family_quota(groups, corpus, Abundance(1.0, 0.0), 0, random.Random(1))
    assert (ORE in quota, WOOD in quota, quota[GEMS]) == (False, False, 8)


def test_each_town_takes_its_pair_off_the_mine_quota() -> None:
    groups = [Group((GEMS,), CurveRule(CountCurve(0.0, 0.5, 0.0), MapMeasure(64, 1)), 2)]
    assert family_quota(groups, {}, Abundance(1.0, 0.0), 3, random.Random(1))[GEMS] == 2


def test_the_paired_families_are_the_ones_towns_take_off() -> None:
    corpus = {ORE: [3], GEMS: [3], MILL: [1]}
    count = MapCount([], MapMeasure(64, 1), ["orePit", "gemPond", "windmill"], corpus)
    assert paired(group_rules(MINE_CURVE, TOWN_CURVE, count)) == {GEMS}


def test_producers_take_the_mine_rate_times_their_corpus_share() -> None:
    st = _stats(100, {Purpose.MINE: 10})
    corpus = {GEMS: [3], MILL: [1]}
    count = MapCount([(200, st)], MapMeasure(200, 2), ["gemPond", "windmill"], corpus)
    groups = group_rules(MINE_CURVE, TOWN_CURVE, count)
    assert [g.families for g in groups[1:3]] == [(GEMS,), (MILL,)]
    assert groups[2].rule.expected() == 5


def test_towns_follow_the_town_curve() -> None:
    count = MapCount([], MapMeasure(400, 2), [], {})
    groups = group_rules(MINE_CURVE, CountCurve(0.0, 0.5, 1.0), count)
    assert groups[0].rule.expected() == 40


def _rule_of(groups: list[Group], family: str) -> CountRule:
    return next(g.rule for g in groups if family in g.families)


def test_a_fitted_purpose_follows_each_family_curve() -> None:
    st = _stats(100, {Purpose.BANK: 10})
    count = MapCount([(400, st)], MapMeasure(400, 2), [], {Purpose.BANK: [3]})
    fits = FamilyCurves(100, {Purpose.BANK: FamilyFit(CountCurve(0.0, 0.5, 1.0))})
    groups = group_rules(MINE_CURVE, TOWN_CURVE, count, fits)
    assert _rule_of(groups, Purpose.BANK).expected() == 40


def test_a_purpose_missing_a_family_curve_keeps_the_corpus_rate() -> None:
    st = _stats(100, {Purpose.DWELLING: 10})
    corpus = {dwelling_family(1): [3], dwelling_family(2): [3]}
    count = MapCount([(400, st)], MapMeasure(400, 2), [], corpus)
    fits = FamilyCurves(100, {dwelling_family(1): FamilyFit(CountCurve(0.0, 1.0, 0.0))})
    groups = group_rules(MINE_CURVE, TOWN_CURVE, count, fits)
    rule = _rule_of(groups, dwelling_family(1))
    assert isinstance(rule, RateRule)
    assert rule.expected() == 40


def test_a_family_the_corpus_never_saw_needs_no_curve() -> None:
    corpus = {dwelling_family(1): [3]}
    count = MapCount([], MapMeasure(400, 2), [], corpus)
    fits = FamilyCurves(100, {dwelling_family(1): FamilyFit(CountCurve(0.0, 1.0, 0.0))})
    groups = group_rules(MINE_CURVE, TOWN_CURVE, count, fits)
    assert _rule_of(groups, dwelling_family(1)).expected() == pytest.approx(400)
    assert all(dwelling_family(2) not in g.families for g in groups)


def test_terrain_restricted_producers_scale_only_with_their_eligible_terrain(
    catalog: Catalog,
) -> None:
    ww_snow = catalog.mines_by_resource("snow")["waterWheel"][0].kind.lower()
    wm_snow = catalog.mines_by_resource("snow")["windmill"][0].kind.lower()
    wm_sand = catalog.mines_by_resource("sand")["windmill"][0].kind.lower()
    sand_st = TerrainStats(
        1000, {Purpose.MINE: 5}, {Purpose.MINE: {wm_sand: 1}}, {}, {}, {}, [], [], [], 0.0, {}
    )
    snow_st = TerrainStats(
        1000,
        {Purpose.MINE: 5},
        {Purpose.MINE: {ww_snow: 1, wm_snow: 1}},
        {},
        {},
        {},
        [],
        [],
        [],
        0.0,
        {},
    )
    ww, wm = mine_family("waterWheel"), mine_family("windmill")
    corpus = {ww: [400], wm: [750], GEMS: [700]}
    count = MapCount(
        [(16000, sand_st), (500, snow_st)],
        MapMeasure(16500, 4),
        ["gemPond", "waterWheel", "windmill"],
        corpus,
        catalog,
        ("sand", "snow"),
    )
    groups = group_rules(MINE_CURVE, TOWN_CURVE, count)
    assert _rule_of(groups, ww).expected() == pytest.approx(0.5)
    assert _rule_of(groups, wm).expected() == pytest.approx(16.5)
