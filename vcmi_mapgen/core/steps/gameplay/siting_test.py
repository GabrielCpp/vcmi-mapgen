import random
from types import SimpleNamespace
from typing import ClassVar, cast, final, override

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.late import LATE_DAY
from vcmi_mapgen.core.placement.site import LevelField, OpenFooting, SiteZone, ZoneSite
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.priors.spacing import SpacingFit, SpacingPriors
from vcmi_mapgen.core.reading.families import dwelling_family, family_purpose, mine_family
from vcmi_mapgen.core.reading.repeats import Kind, Spot, kind_key
from vcmi_mapgen.core.steps.gameplay.bands import Slot
from vcmi_mapgen.core.steps.gameplay.exclusion import HardRadiusExclusion, SpacingRule
from vcmi_mapgen.core.steps.gameplay.kind_pool import KindPool
from vcmi_mapgen.core.steps.gameplay.pick import Pick, Picker
from vcmi_mapgen.core.steps.gameplay.reach import Reach
from vcmi_mapgen.core.steps.gameplay.siting import (
    Codes,
    Group,
    Shape,
    Siting,
    Tier,
    TileGrid,
    Tiles,
    owner,
)
from vcmi_mapgen.core.steps.gameplay.spacing import SpotWeight

_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})


def test_the_first_player_to_arrive_owns_a_tile() -> None:
    assert owner((7, 4)) == 1
    assert owner((4, 4)) == 0
    assert owner((None, None)) is None


def _worst(rows: list[str], r: int) -> list[str]:
    """Each tile of the one-level ASCII ``rows`` replaced by the worst code within ``r`` of it,
    a digit a tile with that code and ``.`` no tile."""
    cells = [(y, x, c) for y, row in enumerate(rows) for x, c in enumerate(row) if c != "."]
    grid = TileGrid(
        (1, len(rows), max(len(r) for r in rows)),
        (
            np.zeros(len(cells), dtype=np.intp),
            np.array([y for y, _x, _c in cells], dtype=np.intp),
            np.array([x for _y, x, _c in cells], dtype=np.intp),
        ),
    )
    values: Codes = np.array([int(c) for _y, _x, c in cells], dtype=np.int64)
    got = iter(cast(list[int], grid.worst_within(values, r).tolist()))
    return ["".join(c if c == "." else str(next(got)) for c in row) for row in rows]


def test_a_tile_takes_the_worst_code_within_reach() -> None:
    assert _worst(["000001"], 2) == ["000111"]


def test_the_worst_code_spreads_across_both_axes() -> None:
    assert _worst(["111", "111", "112"], 1) == ["111", "122", "122"]


def test_a_gap_in_the_grid_does_not_stop_the_reach() -> None:
    assert _worst(["0.3"], 2) == ["3.3"]


def test_two_levels_never_mix() -> None:
    grid = TileGrid(
        (2, 1, 1),
        (
            np.array([0, 1], dtype=np.intp),
            np.array([0, 0], dtype=np.intp),
            np.array([0, 0], dtype=np.intp),
        ),
    )
    assert grid.worst_within(np.array([0, 2]), 3).tolist() == [0, 2]


class _Site:
    zid: int = 0


class _Spy(Siting):
    asked: ClassVar[list[object]] = []

    @override
    def _parts(
        self,
        dealt: str,
        site: ZoneSite,
        rows: NDArray[np.intp],
        picks: object,
    ) -> list[tuple[str, Pick, NDArray[np.intp]]]:
        self.asked.append(site)
        return []


def test_a_site_with_no_cap_left_gets_no_capped_object() -> None:
    full, open_ = cast(ZoneSite, cast(object, _Site())), cast(ZoneSite, cast(object, _Site()))
    spy = _Spy(
        [full, open_],
        cast(Picker, cast(object, None)),
        lambda d: d,
        random.Random(0),
        Reach(0),
        tiles=_ranked_siting([]).tiles,
    )
    spy.caps = {0: 0, 1: 1}
    spy.capped = frozenset({Purpose.DWELLING})
    tier: Tier = (0, 0, 0)
    groups: list[Group] = [
        (tier, full, np.zeros(1, dtype=np.intp)),
        (tier, open_, np.zeros(1, dtype=np.intp)),
    ]
    spy._pool = groups  # pyright: ignore[reportPrivateUsage]
    family = dwelling_family(1)
    assert family_purpose(family) == Purpose.DWELLING
    _spy_asked = _Spy.asked
    _spy_asked.clear()
    assert spy._stand(family, groups, {}) is None  # pyright: ignore[reportPrivateUsage]
    assert open_ in _spy_asked
    assert full not in _spy_asked


@final
class _Zoned:
    def __init__(self, zid: int) -> None:
        self.zid = zid
        self.lf = SimpleNamespace(level=0)


@final
class _Walk(Siting):
    @override
    def _parts(
        self,
        dealt: str,
        site: ZoneSite,
        rows: NDArray[np.intp],
        picks: object,
    ) -> list[tuple[str, Pick, NDArray[np.intp]]]:
        if site.zid == 7:
            return []
        return [(dealt, cast(Pick, cast(object, None)), rows)]

    @override
    def _try(
        self,
        family: str,
        site: ZoneSite,
        centres: list[Tile],
        pick: Pick,
        how: tuple[bool, Shape, int],
    ) -> PlacedObject | None:
        self._centre = (0, centres[1])
        return cast(PlacedObject, cast(object, SimpleNamespace(x=8, y=0)))


def _ranked_siting(sites: list[ZoneSite], cls: type[Siting] = Siting) -> Siting:
    keys = [(0, x, 0) for x in range(12)]
    tiles = Tiles(
        keys,
        np.array([0] * 6 + [1] * 6, dtype=np.intp),
        np.zeros((1, 12, 1), dtype=np.int64),
        TileGrid((1, 1, 12), (np.zeros(12, np.intp), np.zeros(12, np.intp), np.arange(12))),
    )
    return cls(
        sites,
        cast(Picker, cast(object, None)),
        lambda d: d,
        random.Random(0),
        Reach(0),
        tiles=tiles,
    )


def _two_groups() -> tuple[list[ZoneSite], list[Group], tuple[Codes, Codes]]:
    near, far = cast(ZoneSite, cast(object, _Zoned(7))), cast(ZoneSite, cast(object, _Zoned(9)))
    tier: Tier = (0, 0, 0)
    groups: list[Group] = [(tier, near, np.arange(0, 6)), (tier, far, np.arange(6, 12))]
    return [near, far], groups, (np.arange(12, dtype=np.int64) * 10, np.arange(12, dtype=np.int64))


def test_a_slot_with_nothing_standing_records_the_tiles_of_its_first_group() -> None:
    sites, groups, cols = _two_groups()
    siting = _ranked_siting(sites)
    _ = siting.note(groups, ("spread", "arrival"), cols)
    siting.record(Slot("MINE:y"), 0, None)
    (only,) = siting.ranking
    assert only.keys == ("spread", "arrival")
    assert [(t.x, t.zid) for t in only.ranked] == [(x, 7) for x in range(6)]
    assert only.ranked[1].values == (10, 1)
    assert only.stood is None


def test_a_slot_records_the_groups_it_walked_and_ranks_the_group_it_stood_in() -> None:
    sites, groups, cols = _two_groups()
    siting = _ranked_siting(sites, _Walk)
    _ = siting.note(groups, ("spread", "arrival"), cols)
    siting._pool = groups  # pyright: ignore[reportPrivateUsage]
    assert siting._stand("MINE:x", groups, {}) is not None  # pyright: ignore[reportPrivateUsage]
    slot = Slot("MINE:x", 0, 1, 2)
    siting.record(slot, 1, siting._stood)  # pyright: ignore[reportPrivateUsage]
    (got,) = siting.ranking
    assert [(g.index, g.zid, g.size, g.outcome) for g in got.groups] == [
        (0, 7, 6, "no_object"),
        (1, 9, 6, "stood"),
    ]
    assert got.groups[1].values == (60, 6)
    assert got.groups_seen == 2
    assert [(t.x, t.zid) for t in got.ranked] == [(x, 9) for x in range(6, 12)]
    stood = got.stood
    assert stood is not None
    assert (stood.group, stood.centre, stood.rank, stood.tried_at) == (1, (7, 0), 1, 0)


@final
class _Standing:
    def __init__(self, stood: dict[Kind, list[Spot]]) -> None:
        self.stood: dict[Kind, list[Spot]] = stood

    def offers(self, _family: str, _terrain: str, _st: object, _kind: Kind) -> bool:
        return True


@final
class _Grown:
    def __init__(self, zid: int) -> None:
        self.zid = zid
        self.zone = SimpleNamespace(terrain="grass")
        self.st = None


def _spread_siting(
    stood: dict[Kind, list[Spot]], law: SpotWeight | None, seed: int, caps: dict[int, int] | None
) -> Siting:
    sites = [cast(ZoneSite, cast(object, _Grown(i))) for i in (7, 9)]
    tiles = Tiles(
        [(0, x, 0) for x in range(1, 13)],
        np.array([0] * 6 + [1] * 6, dtype=np.intp),
        np.zeros((1, 12, 1), dtype=np.int64),
        TileGrid((1, 1, 13), (np.zeros(12, np.intp), np.zeros(12, np.intp), np.arange(1, 13))),
    )
    siting = Siting(
        sites,
        cast(Picker, cast(object, _Standing(stood))),
        lambda d: d,
        random.Random(seed),
        Reach(0),
        tiles=tiles,
    )
    siting.spacing = law
    siting.caps = caps
    siting.capped = frozenset({Purpose.MANA})
    return siting


def _first_tile(siting: Siting, slot: Slot) -> tuple[int, int]:
    groups = siting._groups(slot, Purpose.MANA, 0)  # pyright: ignore[reportPrivateUsage]
    assert groups
    _tier, site, rows = groups[0]
    tiles = siting.tiles
    assert tiles is not None
    return site.zid, tiles.keys[cast(list[int], rows.tolist())[0]][1]


def test_the_spread_path_never_offers_a_full_zone_while_capping() -> None:
    siting = _spread_siting({}, None, 0, {0: 0, 1: 3})
    groups = siting._groups(Slot(Purpose.MANA), Purpose.MANA, 0)  # pyright: ignore[reportPrivateUsage]
    assert {g[1].zid for g in groups} == {9}
    assert sum(len(g[2]) for g in groups) == 6
    siting._lax = True  # pyright: ignore[reportPrivateUsage]
    lax = siting._groups(Slot(Purpose.MANA), Purpose.MANA, 0)  # pyright: ignore[reportPrivateUsage]
    assert {g[1].zid for g in lax} == {7, 9}


def test_the_spread_path_is_the_same_for_a_seed() -> None:
    kind: Kind = ("mana", None)
    slot = Slot(Purpose.MANA, kind=kind)
    law = _law(kind)
    one = _first_tile(_spread_siting({kind: [(0, 0, 0)]}, law, 4, None), slot)
    two = _first_tile(_spread_siting({kind: [(0, 0, 0)]}, law, 4, None), slot)
    assert one == two


def test_the_spread_path_lands_away_from_a_copy_more_often_than_a_uniform_draw() -> None:
    kind: Kind = ("mana", None)
    slot = Slot(Purpose.MANA, kind=kind)
    law = _law(kind)
    near = sum(
        int(_first_tile(_spread_siting({kind: [(0, 0, 0)]}, law, seed, None), slot)[1] <= 2)
        for seed in range(300)
    )
    assert near / 300 < 0.5 * (2 / 12)


def _law(kind: Kind) -> SpotWeight:
    fit = SpacingFit("gamma", (3.0, 0.5), 100, 0.3, 1.4, 3.0, 0.0, 0.5)
    return SpotWeight(SpacingPriors({kind_key(kind): fit}), {kind: 2}, {0: 40})


def test_an_upgrader_stands_behind_the_holding_guard_whatever_guard_was_drawn(
    catalog: Catalog,
) -> None:
    ts = frozenset((x, y) for x in range(16) for y in range(16))
    grid = [[int(Terrain.GRASS)] * 16 for _ in range(16)]
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 0)}), ts, ts)
    site = ZoneSite(catalog, 1, zone, LevelField.build(0, grid, []), 3)
    siting = Siting(
        [site], Picker(catalog, random.Random(0)), lambda d: d, random.Random(0), Reach(0)
    )
    fort = next(i for i in catalog.upgraders() if catalog.allowed_on(i.kind, "grass"))
    how = (False, OpenFooting, 0)
    obj = siting._try(  # pyright: ignore[reportPrivateUsage]
        Purpose.STAT_PERMANENT, site, [(0, 0)], Pick(fort, [fort]), how
    )
    assert obj is not None
    holding = site.stacks.ladder.holding(LATE_DAY)
    guards = [o for o in site.objs if o.purpose == Purpose.GUARD]
    assert [catalog.creature_level(g.kind) for g in guards] == [holding]
    assert siting.held == [(Purpose.STAT_PERMANENT, obj, holding)]


def test_an_uncrowded_far_band_ranks_ahead_of_a_crowded_near_band() -> None:
    kind: Kind = ("mana", None)
    fit = SpacingFit("gamma", (3.0, 0.5), 100, 0.3, 1.4, 3.0, 0.0, 0.5)
    law = SpotWeight(SpacingPriors({kind_key(kind): fit}), {kind: 2}, {0: 1000})
    sites = [cast(ZoneSite, cast(object, _Grown(i))) for i in (7, 9)]
    keys = [(0, x, 0) for x in range(1, 7)] + [(0, x, 0) for x in range(50, 56)]
    days = np.array([[[2]] * 6 + [[4]] * 6], dtype=np.int64)
    tiles = Tiles(
        keys,
        np.array([0] * 6 + [1] * 6, dtype=np.intp),
        days,
        TileGrid(
            (1, 1, 56),
            (
                np.zeros(12, dtype=np.intp),
                np.zeros(12, dtype=np.intp),
                np.array([k[1] for k in keys], dtype=np.intp),
            ),
        ),
    )
    siting = Siting(
        sites,
        cast(Picker, cast(object, _Standing({kind: [(0, 1, 0)]}))),
        lambda d: d,
        random.Random(0),
        Reach(0),
        tiles=tiles,
    )
    siting._band = np.arange(6, dtype=np.int64)  # pyright: ignore[reportPrivateUsage]
    siting.spacing = law
    groups = siting._groups(Slot(Purpose.MANA, band=1, kind=kind), Purpose.MANA, 0)  # pyright: ignore[reportPrivateUsage]
    assert groups
    assert groups[0][1].zid == 9


def test_an_uncrowded_open_zone_beats_a_crowded_sided_spot_beside_a_copy(
    catalog: Catalog,
) -> None:
    size = 80
    grid = [[int(Terrain.GRASS)] * size for _ in range(size)]
    lf = LevelField.build(0, grid, [])
    zones = [
        (1, frozenset((x, y) for x in range(5, 21) for y in range(5, 21)), (5, 5)),
        (2, frozenset((x, y) for x in range(55, 71) for y in range(55, 71)), (55, 55)),
    ]
    sites = [
        ZoneSite(
            catalog,
            zid,
            SiteZone("grass", _ST, ts, frozenset(), frozenset({ent}), ts, ts),
            lf,
            3,
        )
        for zid, ts, ent in zones
    ]
    kind: Kind = ("waterWheel", "waterWheel")
    fit = SpacingFit("gamma", (3.0, 0.5), 100, 0.5, 2.0, 4.5, 0.0, 0.5)
    law = SpotWeight(SpacingPriors({"waterWheel:waterWheel": fit}), {kind: 2}, {0: 6000})
    picker = Picker(catalog, random.Random(0))
    siting = Siting(sites, picker, lambda d: d, random.Random(0), Reach(0))
    siting.spacing = law
    siting.price([])
    fam = mine_family("waterWheel")
    first = siting.stand(Slot(fam, kind=kind))
    second = siting.stand(Slot(fam, kind=kind))
    assert first is not None and second is not None
    zids: set[int] = set()
    for i in (0, 1):
        stood = siting.ranking[i].stood
        assert stood is not None
        zids.add(siting.ranking[i].groups[stood.group].zid)
    assert zids == {1, 2}


def test_hard_exclusion_refuses_stacking_when_no_legal_tile_remains(
    catalog: Catalog,
) -> None:
    size = 30
    grid = [[int(Terrain.SNOW)] * size for _ in range(size)]
    spacing = SpacingRule(catalog, 0)
    lf = LevelField.build(0, grid, [], rules=(spacing,))
    ts = frozenset((x, y) for x in range(4, 24) for y in range(4, 24))
    site = ZoneSite(
        catalog, 1, SiteZone("snow", _ST, ts, frozenset(), frozenset({(4, 4)}), ts, ts), lf, 3
    )
    kind: Kind = ("waterWheel", "waterWheel")
    fit = SpacingFit("gamma", (3.0, 0.5), 100, 0.776, 2.0, 4.777, 0.0, 0.5)
    law = SpotWeight(SpacingPriors({"waterWheel:waterWheel": fit}), {kind: 2}, {0: 4000})
    rule = HardRadiusExclusion(law, lambda _k, n: float(max(2, n + 1)))
    spacing.arm(rule)
    picker = Picker(catalog, random.Random(0))
    fam = mine_family("waterWheel")
    pool = KindPool.build(
        picker, [site], [Slot(fam), Slot(fam), Slot(Purpose.BONUS_TEMP)], random.Random(0)
    )
    siting = Siting([site], picker, lambda d: d, random.Random(0), Reach(0))
    siting.spacing = law
    siting.exclusion = rule
    siting.pool = pool
    siting.price([])
    assert siting.stand(Slot(fam)) is not None
    assert siting.stand(Slot(fam)) is None
    assert siting.stand(Slot(Purpose.BONUS_TEMP)) is not None
    assert siting.stand(Slot(fam)) is None
    assert siting.ranking[-1].stood is None
    assert siting.spacing_shortfall[fam] == 2


def test_kind_pool_substitutes_sibling_kind_when_first_kind_exhausts_spacing(
    catalog: Catalog,
) -> None:
    size = 30
    grid = [[int(Terrain.GRASS)] * size for _ in range(size)]
    spacing = SpacingRule(catalog, 0)
    lf = LevelField.build(0, grid, [], rules=(spacing,))
    ts = frozenset((x, y) for x in range(4, 24) for y in range(4, 24))
    site = ZoneSite(
        catalog, 1, SiteZone("grass", _ST, ts, frozenset(), frozenset({(4, 4)}), ts, ts), lf, 3
    )
    fit = SpacingFit("gamma", (3.0, 0.5), 100, 0.8, 2.0, 5.0, 0.0, 0.5)
    priors = SpacingPriors(pools={Purpose.BONUS_TEMP: fit})
    picker = Picker(catalog, random.Random(0))
    slots = [Slot(Purpose.BONUS_TEMP)] * 3
    pool = KindPool.build(picker, [site], slots, random.Random(0))
    law = SpotWeight(priors, pool.expected_counts, {0: 5000})
    rule = HardRadiusExclusion(law, lambda k, _n: pool.expected(k, len(picker.stood.get(k, ()))))
    spacing.arm(rule)
    siting = Siting([site], picker, lambda d: d, random.Random(0), Reach(0))
    siting.spacing = law
    siting.exclusion = rule
    siting.pool = pool
    siting.price([])
    placed = [siting.stand(s) for s in slots]
    assert all(p is not None for p in placed)
    kinds = {catalog.identity_of(p[1].kind).type for p in placed if p is not None}
    assert len(kinds) == 3
