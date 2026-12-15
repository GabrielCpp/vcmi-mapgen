"""Reliability tests for core.planning.entrances (gate bands, entrance planning)."""

from vcmi_mapgen.core.grid.segment import label_zones
from vcmi_mapgen.core.model import Tile, Zone
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.guards import guard_spaced
from vcmi_mapgen.core.planning import entrances as ZF
from vcmi_mapgen.core.reading.borders import AdjacencyKind


def _zone(ts: set[Tile], centroid: tuple[float, float], area: int, terrain_type: int) -> Zone:
    return Zone(
        terrain_type=Terrain(terrain_type),
        area=area,
        centroid=centroid,
        tiles=sorted(ts),
        tiles_set=frozenset(ts),
    )


def test_zone_gate_bands_wide_and_protected() -> None:
    """Zone gates are corpus-wide BANDS of the contact front, and the protected web keeps
    the whole band vegetation-free — borders must never collapse to a 1-tile corridor."""
    # two 12x10 zones side by side: the contact front is the full 10-tile column
    ts1 = {(x, y) for x in range(12) for y in range(10)}
    ts2 = {(x, y) for x in range(12, 24) for y in range(10)}
    zones = {
        1: _zone(ts1, (5.5, 4.5), 120, 2),
        2: _zone(ts2, (17.5, 4.5), 120, 3),
    }
    label = label_zones(zones)
    bands = ZF.zone_gate_bands(ts1, label, 1, open_frac=0.5)
    fronts = [g for g in bands if all(t[0] == 11 for t in g.band)]
    assert fronts, "zone 1 must have a band on its contact front with zone 2"
    rep, band = fronts[0].rep, fronts[0].band
    assert len(band) >= 5, f"open_frac=0.5 of a 10-tile front is 5 tiles, got {len(band)}"
    assert rep in band and all(t in ts1 for t in band)
    # a tiny open_frac still keeps the minimum width
    bands_min = ZF.zone_gate_bands(ts1, label, 1, open_frac=0.01)
    band_min = next(g.band for g in bands_min if all(t[0] == 11 for t in g.band))
    assert len(band_min) >= 3, "bands never collapse below min_w"
    # determinism
    assert ZF.zone_gate_bands(ts1, label, 1, open_frac=0.5) == bands


def test_plan_entrances_aligned_and_few() -> None:
    """Entrance plan: 1 crossing for a short front, 2 for a long one, both sides' bands
    aligned (4-adjacent across the border), <=ENTRANCE_W tiles per side, deterministic."""
    # short front: two 12x10 zones -> exactly ONE entrance for the pair
    ts1 = {(x, y) for x in range(12) for y in range(10)}
    ts2 = {(x, y) for x in range(12, 24) for y in range(10)}
    zones = {
        1: _zone(ts1, (5.5, 4.5), 120, 2),
        2: _zone(ts2, (17.5, 4.5), 120, 3),
    }
    plan = ZF.plan_entrances(label_zones(zones))
    assert len(plan[1]) == 1 and len(plan[2]) == 1, "10-tile front gets a single entrance"
    rep1, band1, other1 = plan[1][0]
    rep2, band2, other2 = plan[2][0]
    assert other1 == 2 and other2 == 1
    assert rep1 in band1 and band1 <= ts1 and len(band1) <= ZF.ENTRANCE_W
    assert rep2 in band2 and band2 <= ts2 and len(band2) <= ZF.ENTRANCE_W
    assert abs(rep1[0] - rep2[0]) + abs(rep1[1] - rep2[1]) == 1, (
        "the two sides' reps must be 4-adjacent (aligned crossing)"
    )
    assert plan == ZF.plan_entrances(label_zones(zones)), "planner must be deterministic"

    # long front: 30-tile contact column -> two entrances, far apart
    ts3 = {(x, y) for x in range(12) for y in range(30)}
    ts4 = {(x, y) for x in range(12, 24) for y in range(30)}
    zl = {
        1: _zone(ts3, (5.5, 14.5), 360, 2),
        2: _zone(ts4, (17.5, 14.5), 360, 3),
    }
    plan2 = ZF.plan_entrances(label_zones(zl))
    assert len(plan2[1]) == ZF.MAX_ENTRANCES, "30-tile front earns a second entrance"
    (ra, _, _), (rb, _, _) = plan2[1]
    assert max(abs(ra[0] - rb[0]), abs(ra[1] - rb[1])) >= ZF.MIN_ENTRANCE_SEP, (
        "the two entrances of one pair must not crowd each other"
    )


def _strip_label() -> list[list[int]]:
    return [[x // 8 for x in range(24)] for _y in range(10)]


def test_all_passages_is_the_plan_over_every_pair() -> None:
    label = _strip_label()
    passages = ZF.all_passages(label)
    assert passages.entrances == ZF.plan_entrances(label)
    assert passages.open_pairs == frozenset()


def test_every_kind_gets_its_own_passages() -> None:
    label = _strip_label()
    kinds = {(0, 1): AdjacencyKind.GATED, (1, 2): AdjacencyKind.OPEN}
    passages = ZF.plan_passages(label, kinds)
    assert passages.open_pairs == {(1, 2)}
    assert passages.entrances[0] == ZF.plan_entrances(label)[0]
    (_rep, band, other), *rest = [e for e in passages.entrances[2]]
    assert other == 1 and not rest
    assert band == {(16, y) for y in range(10)}
    gated = [e for e in passages.entrances[1] if e.other == 0]
    assert len(gated) == 1 and len(gated[0].band) == ZF.ENTRANCE_W


def test_a_closed_or_unknown_pair_gets_no_passage() -> None:
    label = _strip_label()
    passages = ZF.plan_passages(label, {(0, 1): AdjacencyKind.CLOSED})
    assert all(not ents for ents in passages.entrances.values())
    assert set(passages.entrances) == {0, 1, 2}


def test_a_door_pair_gets_its_count_of_one_tile_doors() -> None:
    label = [[x // 8 for x in range(24)] for _y in range(30)]
    kinds = {(0, 1): AdjacencyKind.GATED, (1, 2): AdjacencyKind.GATED}
    passages = ZF.plan_passages(label, kinds, doors={(0, 1): 2}, gated_w=1)
    doors = [e for e in passages.entrances[0] if e.other == 1]
    assert len(doors) == 2 and all(len(e.band) == ZF.DOOR_W for e in doors)
    gated = [e for e in passages.entrances[1] if e.other == 2]
    assert gated and all(len(e.band) == 1 for e in gated)


def test_the_doors_of_two_pairs_keep_a_guard_apart() -> None:
    """Defect caught: two doors meet at a corner and only one of them can take its guard."""
    label = [[0 if x < 8 else 1 if y < 4 else 2 for x in range(12)] for y in range(16)]
    pairs = [(0, 1), (0, 2), (1, 2)]
    kinds = dict.fromkeys(pairs, AdjacencyKind.GATED)
    passages = ZF.plan_passages(label, kinds, doors=dict.fromkeys(pairs, 1))
    posts = {
        pair: [e.rep for zid in pair for e in passages.entrances[zid] if e.other in pair]
        for pair in pairs
    }
    assert all(len(reps) == 2 for reps in posts.values())
    for pair in pairs:
        others = [t for p in pairs if p != pair for t in posts[p]]
        assert all(guard_spaced(t, others) for t in posts[pair])
