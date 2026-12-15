from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Footprint, Identity, PlacedObject, Role
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.site import (
    LevelField,
    OpenFooting,
    SidedFooting,
    SiteZone,
    TownFooting,
    ZoneFooting,
    ZoneSite,
    openness,
    spot,
)
from vcmi_mapgen.core.priors.gameplay import TerrainStats

_TOWN = Identity(
    "town",
    "castle",
    "castle",
    Footprint(
        3,
        2,
        (
            (-2, -1, Role.BLOCKING),
            (-1, -1, Role.BLOCKING),
            (0, -1, Role.BLOCKING),
            (-2, 0, Role.BLOCKING),
            (-1, 0, Role.ENTRANCE),
            (0, 0, Role.BLOCKING),
        ),
    ),
)
_TALL = Identity(
    "town",
    "castle",
    "castle",
    Footprint(
        3,
        3,
        (
            *_TOWN.footprint.cells,
            (-2, -2, Role.OVERLAY),
            (-1, -2, Role.OVERLAY),
            (0, -2, Role.OVERLAY),
        ),
    ),
)
_ART = Identity("artifact", "x", "ava0001", Footprint.one(Role.VISIT))
_BIG = Identity(
    "artifact",
    "x",
    "ava0001",
    Footprint(
        2,
        2,
        (
            (-1, -1, Role.BLOCKING),
            (0, -1, Role.BLOCKING),
            (-1, 0, Role.BLOCKING),
            (0, 0, Role.VISIT),
        ),
    ),
)
_LOW = Identity("artifact", "x", "ava0001", _TOWN.footprint)
_HIGH = Identity("artifact", "x", "ava0001", _TALL.footprint)
_ST = TerrainStats(0, {}, {}, {}, {}, {}, [], [], [], 0.0, {})


def _site(catalog: Catalog, outside: Terrain, vegetated: bool) -> ZoneSite:
    """A 10x10 zone at the left of a 12x10 level whose two right columns are ``outside``,
    covered by trees when ``vegetated``."""
    grid = [[int(Terrain.GRASS)] * 10 + [int(outside)] * 2 for _ in range(10)]
    tree = Footprint(1, 1, ((0, 0, Role.BLOCKING),))
    objs = (
        [PlacedObject(x, y, 0, "", "tree", tree) for x in (10, 11) for y in range(10)]
        if vegetated
        else []
    )
    ts = frozenset((x, y) for x in range(10) for y in range(10))
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 0)}), ts, ts)
    return ZoneSite(catalog, 1, zone, LevelField.build(0, grid, objs), 3)


def _open_top(catalog: Catalog) -> ZoneSite:
    """A zone over rows 3 to 9 of a 12x10 open grass level: rows 0 to 2 lie outside it."""
    grid = [[int(Terrain.GRASS)] * 12 for _ in range(10)]
    ts = frozenset((x, y) for x in range(12) for y in range(3, 10))
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 9)}), ts, ts)
    return ZoneSite(catalog, 1, zone, LevelField.build(0, grid, []), 3)


def _whole(catalog: Catalog) -> ZoneSite:
    """A zone over the whole of a 12x10 open grass level."""
    grid = [[int(Terrain.GRASS)] * 12 for _ in range(10)]
    ts = frozenset((x, y) for x in range(12) for y in range(10))
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 9)}), ts, ts)
    return ZoneSite(catalog, 1, zone, LevelField.build(0, grid, []), 3)


def test_a_town_may_spill_onto_vegetation_outside_its_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert TownFooting().fit(site, _TOWN, (10, 5)) is not None


def test_a_town_never_spills_onto_water(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.WATER, vegetated=False)
    assert TownFooting().fit(site, _TOWN, (10, 5)) is None


def test_a_town_never_spills_onto_open_land_outside_its_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=False)
    assert TownFooting().fit(site, _TOWN, (10, 5)) is None


def test_a_town_approach_stays_inside_its_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert TownFooting().fit(site, _TOWN, (10, 9)) is None


def test_zone_footing_keeps_the_body_inside_the_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert ZoneFooting().fit(site, _TOWN, (10, 5)) is None


def test_a_spilling_body_may_cover_vegetation_outside_its_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert ZoneFooting().fit(site, _LOW, (10, 5)) is None
    assert ZoneFooting(spill=True).fit(site, _LOW, (10, 5)) is not None


def test_a_spilling_body_never_covers_open_land_outside_its_zone(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=False)
    assert ZoneFooting(spill=True).fit(site, _LOW, (10, 5)) is None


def test_a_spilling_sprite_may_run_past_the_map_edge(catalog: Catalog) -> None:
    site = _whole(catalog)
    assert ZoneFooting().fit(site, _HIGH, (5, 1)) is None
    assert ZoneFooting(spill=True).fit(site, _HIGH, (5, 1)) is not None


def test_town_anchors_reach_past_the_zone_by_the_footprint(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert TownFooting().admits(site, _TOWN, (11, 10))
    assert not TownFooting().admits(site, _TOWN, (12, 5))


def test_a_home_town_overlay_may_lie_on_open_land_outside_its_zone(catalog: Catalog) -> None:
    site = _open_top(catalog)
    assert TownFooting().fit(site, _TALL, (5, 4)) is None
    assert TownFooting(loose_overlay=True).fit(site, _TALL, (5, 4)) is not None


def test_a_home_town_body_still_stays_on_its_zone_or_vegetation(catalog: Catalog) -> None:
    site = _open_top(catalog)
    assert TownFooting(loose_overlay=True).fit(site, _TALL, (5, 3)) is None


def test_sided_footing_keeps_the_spots_beside_a_closed_tile(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert spot(site, SidedFooting(ZoneFooting()), _ART, (9, 5)) is not None
    assert spot(site, SidedFooting(ZoneFooting()), _ART, (5, 5)) is None
    assert spot(site, ZoneFooting(), _ART, (5, 5)) is not None


def test_open_footing_stands_any_body_in_the_field(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert spot(site, SidedFooting(ZoneFooting()), _BIG, (5, 5)) is None
    assert spot(site, OpenFooting(ZoneFooting()), _BIG, (5, 5)) is not None
    assert spot(site, SidedFooting(ZoneFooting()), _ART, (5, 5)) is None
    assert spot(site, OpenFooting(ZoneFooting()), _ART, (5, 5)) is not None
    assert spot(site, OpenFooting(ZoneFooting()), _ART, (8, 5)) is not None
    assert spot(site, OpenFooting(ZoneFooting()), _ART, (9, 5)) is None


def test_openness_counts_the_open_tiles_around_a_centre(catalog: Catalog) -> None:
    site = _site(catalog, Terrain.GRASS, vegetated=True)
    assert openness(site, (5, 5), 1) == 9
    assert openness(site, (9, 5), 1) == 6
    assert openness(site, (0, 0), 1) == 4


_PAIR = Footprint(2, 1, ((0, 0, Role.BLOCKING), (1, 0, Role.BLOCKING)))
_SHRINE = Identity("artifact", "x", "ava0001", Footprint.one(Role.ENTRANCE))


def _wooded(catalog: Catalog, obj: PlacedObject) -> ZoneSite:
    """A 12x10 open grass zone holding ``obj``."""
    grid = [[int(Terrain.GRASS)] * 12 for _ in range(10)]
    ts = frozenset((x, y) for x in range(12) for y in range(10))
    zone = SiteZone("grass", _ST, ts, frozenset(), frozenset({(0, 9)}), ts, ts)
    return ZoneSite(catalog, 1, zone, LevelField.build(0, grid, [obj]), 3)


def test_a_door_takes_the_place_of_the_tree_under_it(catalog: Catalog) -> None:
    tree = PlacedObject(4, 4, 0, "", "tree", _PAIR)
    site = _wooded(catalog, tree)
    fit = ZoneFooting().fit(site, _SHRINE, (4, 4))
    assert fit is not None
    obj = site.try_commit(Purpose.STAT_PERMANENT, _SHRINE, (4, 4), fit)
    assert obj is not None
    assert site.lifted == [tree]
    planted = [o for o in site.objs if not o.purpose and (o.x, o.y) == (5, 4)]
    assert len(planted) == 1
    assert not site.lf.walkable((5, 4))
    assert all(c.obj is not tree for c in site.lf.covers.covers_at((5, 4)))


def test_a_door_never_lifts_a_gameplay_object(catalog: Catalog) -> None:
    shrine = PlacedObject(4, 4, 0, Purpose.STAT_PERMANENT, "shrine", _PAIR)
    site = _wooded(catalog, shrine)
    assert not site.liftable((4, 4))
    assert ZoneFooting().fit(site, _SHRINE, (4, 4)) is None


_ROW3 = Footprint(3, 1, ((-2, 0, Role.BLOCKING), (-1, 0, Role.BLOCKING), (0, 0, Role.BLOCKING)))


def test_the_cells_a_door_leaves_bare_take_the_largest_pieces_that_fit(catalog: Catalog) -> None:
    tree = PlacedObject(6, 4, 0, "", "tree", _ROW3)
    site = _wooded(catalog, tree)
    fit = ZoneFooting().fit(site, _SHRINE, (4, 4))
    assert fit is not None
    assert site.try_commit(Purpose.STAT_PERMANENT, _SHRINE, (4, 4), fit) is not None
    bare = {(5, 4), (6, 4)}
    planted = [
        o
        for o in site.objs
        if not o.purpose and any(t in bare for t, r in o.footprint.at(o.x, o.y) if r.blocks)
    ]
    assert len(planted) == 1
    assert not site.lf.walkable((5, 4))
    assert not site.lf.walkable((6, 4))


def test_a_tree_never_closes_the_way_round_a_building_still_to_stand(catalog: Catalog) -> None:
    """Defect caught: the trees around the sawmill leave the planned ore pit no way round."""
    site = _whole(catalog)
    site.waiting = frozenset((5, y) for y in range(1, 10))
    gap = (5, 0)
    assert not site._plant(gap)  # pyright: ignore[reportPrivateUsage]
    site.waiting = frozenset()
    assert site._plant(gap)  # pyright: ignore[reportPrivateUsage]
