"""Reliability tests for the guarded pocket caches and the scatter pickups under them."""

from collections.abc import Sequence
from dataclasses import replace

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.grid.pockets import find_pockets, find_rooms
from vcmi_mapgen.core.grid.segment import label_zones
from vcmi_mapgen.core.model import CoverIndex, Footprint, PlacedObject, Role, Tile, Zone
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.cells import legal_cells
from vcmi_mapgen.core.placement.scatter import ScatterConfig, ScatterZone, place_scatter
from vcmi_mapgen.core.planning.entrances import zone_gate_bands
from vcmi_mapgen.core.planning.guarding import ART_TIER_BY_GUARD_LEVEL
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.steps.loot import pickups as CA
from vcmi_mapgen.core.steps.loot.pocket_plan import PocketPlan
from vcmi_mapgen.core.steps.loot.pockets import occupied_tiles
from vcmi_mapgen.core.steps.loot.result import PocketOutcome


def _scatter_zone(
    ts: set[Tile], st: TerrainStats, open_set: set[Tile], prot: set[Tile]
) -> ScatterZone:
    label = label_zones({1: _zone(ts)})
    bands = [g.band for g in zone_gate_bands(ts, label, 1, open_frac=st.border_open_frac)]
    return ScatterZone(ts, 1, "grass", st, open_set, prot, bands, ())


def _pickups(catalog: Catalog, zone: ScatterZone, priors: Priors, seed: int) -> list[PlacedObject]:
    cover = CoverIndex()
    sobjs, reach = place_scatter(catalog, zone, ScatterConfig(seed=seed, cover=cover))
    record = ZoneRecord(
        zid=1,
        terrain="grass",
        ts=frozenset(zone.ts),
        open_set=frozenset(zone.open_set),
        passable=frozenset(zone.open_set),
        reach=frozenset(reach),
    )
    cobjs = CA.place_pocket_caches(
        catalog,
        [record],
        seed=seed,
        context=CA.PocketContext(
            priors.gameplay[0],
            _pockets(priors, record, sobjs),
            existing_objs=sobjs,
            cover=cover,
            ground=(),
        ),
    ).objs
    return sobjs + cobjs


def test_pickup_layer_legal_and_deterministic(catalog: Catalog, priors: Priors) -> None:

    ts = {(x, y) for x in range(30) for y in range(24)}
    G = priors.gameplay[0]
    # synthetic open field with a sealed-off pocket-ish structure: a web cross + nooks
    prot = {(x, 12) for x in range(30)} | {(15, y) for y in range(24)}
    open_set = set(ts)
    o1 = _pickups(catalog, _scatter_zone(ts, G["grass"], open_set, prot), priors, seed=6)
    o2 = _pickups(catalog, _scatter_zone(ts, G["grass"], open_set, prot), priors, seed=6)
    assert o1 == o2, "pickup layer must be seed-deterministic"
    assert o1, "a 720-tile grass zone should hold pickups"

    used: set[Tile] = set()
    no_used: set[Tile] = set()
    for o in o1:
        if o.purpose == Purpose.GUARD:
            # a guard's decorative sprite-bleed cells MAY overlap terrain or already-placed
            # cache pickups (the pocket it seals is packed by design); only its interactive
            # cell — the tile the monster actually stands on — must be free and unique
            inter = FP.interactive_cells(o.footprint, o.x, o.y)
            assert inter and used.isdisjoint(inter), "guard stand-tile must be free"
            used.update(inter)
            assert (o.x, o.y) not in prot, "guards must not sit on the mandatory web"
            continue
        cells = legal_cells(
            replace(catalog.identity_of(o.kind), footprint=o.footprint),
            (o.x, o.y),
            open_set,
            no_used,
        )
        assert cells is not None, "footprint must lie on open tiles"
        assert used.isdisjoint(cells), "pickups must not overlap each other"
        used.update(cells)


def _zone(ts: set[Tile]) -> Zone:
    return Zone(
        terrain_type=Terrain.GRASS,
        area=len(ts),
        centroid=(14.5, 11.5),
        tiles=sorted(ts),
        tiles_set=frozenset(ts),
    )


def _obj(x: int, y: int, purpose: str, kind: str) -> PlacedObject:
    return PlacedObject(
        x=x,
        y=y,
        level=0,
        purpose=purpose,
        kind=kind,
        footprint=Footprint.one(Role.VISIT),
    )


def test_scatter_places_resource_piles(catalog: Catalog, priors: Priors) -> None:
    """Unguarded scatter places resource piles, a mix of fixed and random resources, and
    a real zone always yields some."""
    ts = {(x, y) for x in range(30) for y in range(24)}
    G = priors.gameplay[0]
    prot = {(x, 12) for x in range(30)} | {(15, y) for y in range(24)}
    piles: list[PlacedObject] = []
    for seed in range(1, 10):
        objs = _pickups(catalog, _scatter_zone(ts, G["grass"], set(ts), prot), priors, seed=seed)
        piles += [o for o in objs if o.purpose == Purpose.RESOURCE_PILE]
    assert piles, "a 720-tile zone (>= LOOT_FLOOR_AREA) must yield resource piles"
    assert not any(o.cache for o in piles), "scatter piles are unguarded"
    assert any(catalog.identity_of(o.kind).type == "resource" for o in piles), (
        "fixed resource piles must appear"
    )


def _pockets(
    priors: Priors, zr: ZoneRecord, objs: Sequence[PlacedObject] = ()
) -> dict[Tile, tuple[frozenset[Tile], frozenset[Tile]]]:
    return find_pockets(zr.passable, priors.pocket_masks, occupied_tiles(objs))


def _type_of(catalog: Catalog, o: PlacedObject) -> str:
    return catalog.identity_of(o.kind).type or ""


def _field_with_room(
    room: set[Tile], mouth: set[Tile], field_w: int = 15, field_h: int = 4
) -> ZoneRecord:
    field = {(x, y) for x in range(field_w) for y in range(field_h)}
    ts = field | set(mouth) | set(room)
    return ZoneRecord(
        zid=0,
        terrain="grass",
        ts=frozenset(ts),
        open_set=frozenset(ts),
        passable=frozenset(ts),
        reach=frozenset(ts),
    )


def test_pocket_guard_level_matches_artifact_tier_exactly(catalog: Catalog, priors: Priors) -> None:
    """Level of the guard monster == level of the artifact at the deep end (user-mandated
    2026-09) -- no random +1 bump on the guard, unlike the pre-redefinition behavior."""

    room = {(5, 5), (6, 5), (5, 6), (6, 6), (5, 7), (6, 7)}  # 6-tile cavity
    zr = _field_with_room(room, {(5, 4)})
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        CA.PocketContext(priors.gameplay[0], _pockets(priors, zr), ground=()),
        3,
        (20, 20),
    )
    objs, n_pockets = fill.objs, fill.n_pockets
    assert n_pockets == 1, "fixture assumption broke: expected exactly one pocket"
    guard = next(o for o in objs if o.purpose == Purpose.GUARD)
    [art] = fill.held
    glvl = catalog.creature_level(guard.kind)
    assert glvl is not None
    want = catalog.random_artifact(ART_TIER_BY_GUARD_LEVEL[glvl - 1]).kind
    assert art.fallback.kind == want, (
        f"guard is level {glvl} but artifact animation {art.fallback.kind!r} doesn't "
        f"match that tier ({want!r})"
    )


def test_pocket_overlay_depth_is_only_recorded_for_pockets_that_actually_get_filled(
    catalog: Catalog, priors: Priors
) -> None:
    """Bug (2026-09, 'not all magenta pocket tiles are filled'): `pocket_depth_by_tile`
    -- the map PocketOverlay renders straight from -- used to be written before the
    late gates that can still `continue` out of a candidate (every pocket tile already
    claimed by an earlier pass, so `cache_spots` ends up empty; or no guard fits). A
    pocket that fails one of those gates got zero objects placed on it, yet every one
    of its tiles was still recorded as pocket depth -- painted magenta with nothing
    underneath. Fixture: pre-claim every room tile as already claimed (simulating an
    earlier pass having spent it), so the accepted-candidate gates find no cache spots
    left and the whole pocket must be dropped, both from `objs` and from `depth`."""

    room = {(5, 5), (6, 5), (5, 6), (6, 6), (5, 7), (6, 7)}  # 6-tile cavity
    zr = _field_with_room(room, {(5, 4)})
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        seed=3,
        bounds=(20, 20),
        context=CA.PocketContext(
            priors.gameplay[0], _pockets(priors, zr), cover=CoverIndex(claims=room), ground=()
        ),
    )
    objs, depth = fill.objs, fill.depth
    assert not any(o.purpose == Purpose.GUARD for o in objs)
    assert not depth, f"pocket tiles marked magenta with nothing placed: {sorted(depth)}"


def test_pocket_overlay_never_marks_an_approach_reserved_tile_that_cant_receive_a_cache(
    catalog: Catalog, priors: Priors
) -> None:
    """Same class of bug as above, at single-tile granularity (real seed-7 repro,
    2026-09: a pocket's deepest tile sat right against an existing STAT_PERMANENT
    structure's approach cell). `cache_spots`/`avail` were selected against
    `global_reach8` (physically walkable), but the actual placement calls gate on the
    STRICTER `global_place` (`global_reach8 & global_open`) -- so a pocket tile that is
    walkable but reserved as another object's approach cell (excluded from open_set)
    was always destined to fail placement, yet still got recorded as pocket depth."""

    room = {(5, 5), (6, 5), (5, 6), (6, 6), (5, 7), (6, 7)}  # 6-tile cavity
    zr = _field_with_room(room, {(5, 4)})
    zr = replace(zr, open_set=zr.open_set - {(6, 7)})  # walkable (still in ts/passable/reach) but
    # reserved -- e.g. another object's approach cell
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        CA.PocketContext(priors.gameplay[0], _pockets(priors, zr), ground=()),
        3,
        (20, 20),
    )
    objs, depth = fill.objs, fill.depth
    claimed: set[Tile] = {h.tile for h in fill.held}
    for o in objs:
        for cx, cy, _b in FP.anchored_cells(o.footprint, o.x, o.y):
            claimed.add((cx, cy))
    unfilled = set(depth) - claimed
    assert not unfilled, f"pocket tiles marked magenta with nothing placed: {unfilled}"


def test_pocket_guard_never_cuts_a_town_off_from_its_own_starting_mine(
    catalog: Catalog, priors: Priors
) -> None:
    """s2-z1 diagnosis (2026-09): a pocket declared right by the castle got guarded,
    and that guard happened to seal the ONLY isthmus connecting the town to its own
    force_town sawmill, even though the sawmill already carries its own dedicated
    level-1 guard. Only the tile a guard stands on blocks; its zone of control does not
    (user-mandated 2026-09). Fixture: two open rooms joined by a single 3-tile isthmus
    (6,4)-(8,4), with a 1-tile pocket above it at (7,2)/(7,3). TOWN is in the left room,
    a sawmill MINE in the right room."""

    left = {(x, y) for x in range(6) for y in range(9)}
    right = {(x, y) for x in range(9, 15) for y in range(9)}
    isthmus = {(6, 4), (7, 4), (8, 4)}
    room = {(7, 2)}
    mouth_extra = {(7, 3)}
    ts = left | right | isthmus | room | mouth_extra

    town = _obj(2, 2, Purpose.TOWN, catalog.random_town().kind)
    mine = _obj(12, 2, Purpose.MINE, catalog.mines_by_resource("grass")["sawmill"][0].kind)
    zr = ZoneRecord(
        zid=0,
        terrain="grass",
        ts=frozenset(ts),
        open_set=frozenset(ts),
        passable=frozenset(ts),
        reach=frozenset(ts),
    )

    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        seed=3,
        bounds=(20, 20),
        context=CA.PocketContext(
            priors.gameplay[0],
            _pockets(priors, zr, [town, mine]),
            existing_objs=[town, mine],
            home_zids={0},
            ground=(),
        ),
    )
    objs = fill.objs

    stands = {
        c
        for o in objs
        if o.purpose == Purpose.GUARD
        for c in FP.interactive_cells(o.footprint, o.x, o.y)
    }
    open_tiles = ts - stands
    seen = {(0, 8)}
    frontier = [(0, 8)]
    while frontier:
        x, y = frontier.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (x + dx, y + dy)
                if n in open_tiles and n not in seen:
                    seen.add(n)
                    frontier.append(n)
    assert (14, 8) in seen, (
        f"pocket guards standing on {stands} cut the town off from its own starting mine"
    )


def test_pocket_chest_fill_uses_only_the_allowed_types(catalog: Catalog, priors: Priors) -> None:
    """The cavity's non-artifact/non-resource fill is entirely chests/pandora's box
    (treasureChest, campfire, pandoraBox) -- never scholar/corpse/spellScroll/leanTo/
    wagon/warriorTomb/denOfThieves, which "everything but an artifact" used to allow."""

    allowed = {"treasureChest", "campfire", "pandoraBox"}
    violations: list[PlacedObject] = []
    for seed in range(1, 15):
        room = {(x, y) for x in range(5, 7) for y in range(5, 9)}
        zr = _field_with_room(room, {(5, 4)})
        fill = CA.place_pocket_caches(
            catalog,
            [zr],
            CA.PocketContext(priors.gameplay[0], _pockets(priors, zr), ground=()),
            seed,
            (20, 20),
        )
        objs = fill.objs
        for o in objs:
            if (
                o.purpose == Purpose.REWARD_PICKUP
                and "artifact" not in _type_of(catalog, o).lower()
                and _type_of(catalog, o) not in allowed
            ):
                violations.append(o)
    assert violations == []


ROOM6 = {(5, 5), (6, 5), (5, 6), (6, 6), (5, 7), (6, 7)}
NO_APPROACH: frozenset[Tile] = frozenset()
NO_SEA: frozenset[Tile] = frozenset()


def _planned(
    catalog: Catalog,
    priors: Priors,
    room: set[Tile],
    approach: frozenset[Tile] = NO_APPROACH,
    sea: frozenset[Tile] = NO_SEA,
) -> CA.PocketFill:
    zr = _field_with_room(room, {(5, 4)})
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        CA.PocketContext(
            priors.gameplay[0],
            find_rooms(zr.passable, ()),
            plan=PocketPlan(frozenset({0})),
            approach=approach,
            sea=sea,
            ground=(),
        ),
        3,
        (20, 20),
    )
    return fill


def _artifacts(catalog: Catalog) -> set[str]:
    return {catalog.random_artifact(t).kind for t in ("treasure", "minor", "major", "relic")}


def _boxes(catalog: Catalog, objs: Sequence[PlacedObject]) -> list[PlacedObject]:
    boxes = catalog.types_with(Trait.REWARD_BOX)
    return [o for o in objs if _type_of(catalog, o) in boxes]


def test_a_deep_pocket_guards_an_artifact_or_a_box(catalog: Catalog, priors: Priors) -> None:
    fill = _planned(catalog, priors, ROOM6)
    guards = [o for o in fill.objs if o.purpose == Purpose.GUARD]
    assert [(g.x, g.y) for g in guards] == [(5, 4)]
    held = [h.tile for h in fill.held if h.fallback.kind in _artifacts(catalog)]
    wards = held + [(o.x, o.y) for o in _boxes(catalog, fill.objs)]
    assert wards and all(w in ROOM6 for w in wards)
    assert set(fill.depth) <= ROOM6


def test_a_deep_pocket_on_land_counts_its_guard_in_front_of_the_prize(
    catalog: Catalog, priors: Priors
) -> None:
    fill = _planned(catalog, priors, ROOM6)
    assert fill.held and all(h.front > 0 for h in fill.held)


def test_a_deep_pocket_beside_the_sea_counts_no_guard_in_front_of_the_prize(
    catalog: Catalog, priors: Priors
) -> None:
    shore = frozenset({(7, y) for y in range(5, 8)})
    fill = _planned(catalog, priors, ROOM6, sea=shore)
    assert [(g.x, g.y) for g in fill.objs if g.purpose == Purpose.GUARD] == [(5, 4)]
    assert fill.held and all(h.front == 0 for h in fill.held)


def test_a_free_pocket_beside_the_sea_counts_no_guard_in_front_of_the_prize(
    catalog: Catalog, priors: Priors
) -> None:
    zr = _field_with_room(ROOM6, {(5, 4)})
    shore = frozenset({(7, y) for y in range(5, 8)})
    dry, wet = (
        CA.place_pocket_caches(
            catalog,
            [zr],
            CA.PocketContext(priors.gameplay[0], _pockets(priors, zr), sea=sea, ground=()),
            3,
            (20, 20),
        )
        for sea in (NO_SEA, shore)
    )
    assert dry.held and all(h.front > 0 for h in dry.held)
    assert wet.held and all(h.front == 0 for h in wet.held)


def test_a_deep_pocket_behind_an_approach_tile_is_filled_without_a_guard(
    catalog: Catalog, priors: Priors
) -> None:
    fill = _planned(catalog, priors, ROOM6, frozenset({(5, 4)}))
    assert not any(o.purpose == Purpose.GUARD for o in fill.objs)
    assert fill.objs and all((o.x, o.y) in ROOM6 for o in fill.objs)
    [decision] = fill.decisions
    assert decision.outcome == PocketOutcome.UNGUARDED


def test_a_deep_nook_holding_a_door_is_guarded_and_nothing_stands_on_the_door(
    catalog: Catalog, priors: Priors
) -> None:
    door = (6, 7)
    fill = _planned(catalog, priors, ROOM6, frozenset({door}))
    [decision] = fill.decisions
    assert decision.outcome == PocketOutcome.GUARDED
    assert any(o.purpose == Purpose.GUARD for o in fill.objs)
    standing = {(o.x, o.y) for o in fill.objs} | {h.tile for h in fill.held}
    assert door not in standing


def test_a_shallow_pocket_is_filled_without_a_guard(catalog: Catalog, priors: Priors) -> None:
    fill = _planned(catalog, priors, {(5, 5)})
    objs, depth = fill.objs, fill.depth
    assert not any(o.purpose == Purpose.GUARD for o in objs)
    assert not any(o.kind in _artifacts(catalog) for o in objs)
    assert [(o.x, o.y) for o in objs] == [(5, 5)]
    assert set(depth) == {(5, 5)}


def test_a_deep_pocket_records_its_guard_and_its_tiles(catalog: Catalog, priors: Priors) -> None:
    """Defect caught: a guarded pocket whose decision loses the guard tile, its level or the
    pocket tiles, so decisions.jsonl cannot say why a guard stands there."""
    fill = _planned(catalog, priors, ROOM6)
    [decision] = fill.decisions
    guard = next(o for o in fill.objs if o.purpose == Purpose.GUARD)
    assert decision.outcome == PocketOutcome.GUARDED
    assert decision.planned and decision.kind == "deep" and decision.zone == 0
    assert decision.guard is not None and decision.guard[0] == (guard.x, guard.y)
    assert decision.guard[1] == catalog.creature_level(guard.kind)
    assert set(decision.tiles) == ROOM6
    assert decision.ward is not None and decision.ward_held
    assert ((guard.x, guard.y), Purpose.GUARD) in decision.placed


def test_a_shallow_pocket_records_unguarded(catalog: Catalog, priors: Priors) -> None:
    """Defect caught: a shallow pocket reported as guarded or as empty."""
    [decision] = _planned(catalog, priors, {(5, 5)}).decisions
    assert decision.outcome == PocketOutcome.UNGUARDED
    assert decision.kind == "shallow" and decision.guard is None


def test_a_pocket_outside_every_zone_records_no_zone(catalog: Catalog, priors: Priors) -> None:
    """Defect caught: a blob dropped for lack of a zone leaves no record, so the pockets of a
    map cannot be counted against the blobs found."""
    zr = replace(_field_with_room(ROOM6, {(5, 4)}), ts=frozenset())
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        CA.PocketContext(priors.gameplay[0], find_rooms(zr.passable, ()), ground=()),
        3,
        (20, 20),
    )
    [decision] = fill.decisions
    assert decision.outcome == PocketOutcome.NO_ZONE and decision.zone is None
    assert not fill.objs


def test_every_blob_records_one_decision(catalog: Catalog, priors: Priors) -> None:
    """Defect caught: a decision skipped on an early return, so the count of decisions
    drifts from the count of pockets found."""
    room = ROOM6 | {(x + 6, y) for x, y in ROOM6}
    zr = _field_with_room(room, {(5, 4), (11, 4)}, field_w=20)
    fill = CA.place_pocket_caches(
        catalog,
        [zr],
        CA.PocketContext(
            priors.gameplay[0],
            find_rooms(zr.passable, ()),
            plan=PocketPlan(frozenset({0})),
            ground=(),
        ),
        3,
        (30, 30),
    )
    assert len(fill.decisions) == fill.n_pockets >= 1
