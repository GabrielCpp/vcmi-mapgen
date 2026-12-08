import random

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.site import LevelField, SiteZone, ZoneSite, door_cells, spot
from vcmi_mapgen.core.planning.landmarks import (
    DWELLING,
    KINDS,
    TOP_TIER,
    above_top_tier,
    kind_order,
    landmark_pool,
)
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.reading.effort import Effort
from vcmi_mapgen.core.reading.paint import Accent
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.core.steps.gameplay.landmark import (
    GAMEPLAY,
    LANDMARK_FLOOR,
    PatchFooting,
    dragon_order,
    is_bare,
    place_bare,
    place_dragon,
    place_landmark,
    place_landmarks,
)

_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})
_PATCH = frozenset((x, y) for x in range(5, 11) for y in range(5, 11))


def _site(catalog: Catalog) -> ZoneSite:
    """A 16x16 grass zone holding a 6x6 lava patch, reached from its corner."""
    grid = [
        [int(Terrain.LAVA if (x, y) in _PATCH else Terrain.GRASS) for x in range(16)]
        for y in range(16)
    ]
    ts = frozenset((x, y) for x in range(16) for y in range(16))
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 0)}), ts, ts)
    return ZoneSite(catalog, 1, zone, LevelField.build(0, grid, []), 3)


def test_kind_order_leads_with_the_draw_and_keeps_the_rest_in_order() -> None:
    firsts = set[str]()
    for seed in range(200):
        order = kind_order(random.Random(seed))
        firsts.add(order[0].name)
        assert sorted(k.name for k in order) == sorted(k.name for k in KINDS)
        assert order[1:] == [k for k in KINDS if k != order[0]]
    assert firsts == {k.name for k in KINDS}


def test_every_kind_has_a_pool_on_lava(catalog: Catalog) -> None:
    assert all(landmark_pool(catalog, kind, "lava") for kind in KINDS)


def test_patch_footing_keeps_every_door_on_the_patch(catalog: Catalog) -> None:
    site = _site(catalog)
    ident = landmark_pool(catalog, KINDS[2], "lava")[0]
    footing = PatchFooting(_PATCH)
    for anchor in sorted(site.ts):
        if spot(site, footing, ident, anchor) is not None:
            assert all(t in _PATCH for t in door_cells(ident.footprint, anchor))
    assert footing.fit(site, ident, (1, 1)) is None


def test_a_patch_at_the_floor_takes_one_landmark_on_it(catalog: Catalog) -> None:
    site = _site(catalog)
    patch = Accent(1, Terrain.LAVA, _PATCH)
    assert place_landmarks(site, [patch], 7) == 1
    landmark = site.objs[0]
    doors = door_cells(landmark.footprint, (landmark.x, landmark.y))
    assert doors
    assert all(t in _PATCH for t in doors)


def test_small_patches_and_other_zones_take_none(catalog: Catalog) -> None:
    site = _site(catalog)
    small = frozenset(sorted(_PATCH)[: LANDMARK_FLOOR - 1])
    patches = [Accent(1, Terrain.LAVA, small), Accent(2, Terrain.LAVA, _PATCH)]
    assert place_landmarks(site, patches, 7) == 0


def test_no_ordinary_pool_holds_a_dragon_dwelling(catalog: Catalog) -> None:
    for kind in KINDS:
        assert not any(above_top_tier(catalog, i) for i in landmark_pool(catalog, kind, "lava"))


def test_a_landmark_dwelling_is_never_a_fixed_dwelling_of_a_town(catalog: Catalog) -> None:
    for terrain in ("lava", "grass", "snow"):
        pool = landmark_pool(catalog, DWELLING, terrain)
        assert pool
        assert all(catalog.dwelling_faction(i.kind) is None for i in pool)


def test_the_dragon_tries_the_patches_the_homes_reach_last_first() -> None:
    near = Accent(1, Terrain.LAVA, frozenset((x, 0) for x in range(30)))
    far = Accent(2, Terrain.SNOW, frozenset((x, 9) for x in range(20)))
    small = Accent(3, Terrain.SAND, frozenset((x, 20) for x in range(LANDMARK_FLOOR - 1)))

    def effort(spot: Spot) -> Effort | None:
        return Effort(spot.y, 0, spot.y + spot.x)

    assert dragon_order({0: [near, far, small]}, effort) == [(0, far), (0, near)]
    assert dragon_order({0: [near], 1: [far]}, lambda s: None) == []


def test_the_dragon_patch_takes_a_dragon_behind_a_top_guard(catalog: Catalog) -> None:
    site = _site(catalog)
    patch = Accent(1, Terrain.LAVA, _PATCH)
    assert place_dragon({(0, 1): site}, [(0, patch)], 7) == (0, patch)
    assert place_landmarks(site, [patch], 7, patch) == 0
    dwelling = next(o for o in site.objs if o.purpose == Purpose.DWELLING)
    assert (catalog.dwelling_level(dwelling.kind) or 0) > TOP_TIER
    guards = [o for o in site.objs if o.purpose == Purpose.GUARD]
    assert [catalog.creature_level(g.kind) for g in guards] == [TOP_TIER]


def test_an_upgrader_stands_behind_a_guard_and_another_stat_building_stands_free(
    catalog: Catalog,
) -> None:
    upgraders = {i.kind for i in catalog.upgraders()}
    wide = frozenset((x, y) for x in range(2, 14) for y in range(2, 14))
    patch = Accent(1, Terrain.GRASS, wide)
    seen: dict[bool, int] = {True: 0, False: 0}
    for seed in range(120):
        site = _site(catalog)
        obj = place_landmark(site, patch, "grass", random.Random(seed))
        if obj is None or obj.purpose != Purpose.STAT_PERMANENT:
            continue
        late = obj.kind in upgraders
        guards = [o for o in site.objs if o.purpose == Purpose.GUARD]
        assert bool(guards) == late
        seen[late] += 1
    assert seen[True] and seen[False]


def test_a_bare_zone_takes_one_gameplay_object_on_its_own_ground(catalog: Catalog) -> None:
    grid = [[int(Terrain.SNOW)] * 10 for _ in range(8)]
    ts = frozenset((x, y) for x in range(10) for y in range(8))
    zone = SiteZone("snow", _ST, ts, frozenset(), frozenset({(0, 0)}), ts, ts)
    site = ZoneSite(catalog, 1, zone, LevelField.build(0, grid, []), 3)
    assert is_bare(site, [])
    landmark = place_bare(site, [[Terrain.SNOW] * 10 for _ in range(8)], 7)
    assert landmark is not None
    assert landmark.purpose in GAMEPLAY
    assert all(t in ts for t in door_cells(landmark.footprint, (landmark.x, landmark.y)))
    assert not is_bare(site, site.objs)
