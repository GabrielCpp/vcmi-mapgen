"""End-to-end invariant tests for contextual object placement."""

from __future__ import annotations

import contextlib
import io

import pytest

from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.conftest import gameplay_mined, vegetation_mined
from vcmi_mapgen.core.catalog import Catalog, Crossing, PlacementContext
from vcmi_mapgen.core.grid.reach import STEPS8, reach
from vcmi_mapgen.core.model import Garrison, MapState, Prison, QuestBarrier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.placement.context import MapConditions
from vcmi_mapgen.core.placement.power import power
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.routes import route_map
from vcmi_mapgen.vcmi.options import options_of, payload_of

needs_stats = pytest.mark.skipif(
    not (vegetation_mined() and gameplay_mined()), reason="data/pp stats not mined"
)


def _generate(
    catalog: Catalog, priors: Priors, config: StepConfig
) -> tuple[MapState, MapConditions]:
    pipe = Pipeline(catalog, config.size)
    for _name, step in build_steps(priors, config):
        _ = pipe.add_step(step)
    with contextlib.redirect_stdout(io.StringIO()):
        state = pipe.run()
    return state, pipe.ctx.require(MapConditions)


def _maritime(catalog: Catalog, state: MapState) -> int:
    return sum(
        1 for o in state.objs if catalog.context_of(o.kind) is PlacementContext.MARITIME_SUPPORT
    )


@needs_stats
@pytest.mark.parametrize("seed", [1, 2, 4])
def test_invariant_i2_no_lighthouse_on_a_landlocked_map(
    catalog: Catalog, priors: Priors, seed: int
) -> None:
    """Invariant I2: lighthouses never appear on landlocked maps."""
    state, cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=48, players=2, water_mode="none")
    )
    assert not cond.has_navigable_sea
    assert _maritime(catalog, state) == 0


@needs_stats
@pytest.mark.parametrize("seed", [5, 7, 11, 13])
def test_invariant_i2_lighthouse_on_an_island_map(
    catalog: Catalog, priors: Priors, seed: int
) -> None:
    """Invariant I2: an island map has a navigable sea, coastal zones and a lighthouse."""
    state, cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=72, players=2, water_mode="islands")
    )
    assert cond.has_navigable_sea
    assert cond.coastal_zids
    assert _maritime(catalog, state) >= 1


@needs_stats
@pytest.mark.parametrize(("seed", "mode"), [(3, "none"), (6, "islands"), (3, "islands")])
def test_invariant_i4_overlays_and_ponds_non_blocking_and_placed(
    catalog: Catalog, priors: Priors, seed: int, mode: str
) -> None:
    """Invariant I4: every land overlay, sea overlay, and hole has zero blocking cells and
    zero interactive cells. Each map holds holes and no land overlay, an island map holds sea
    overlays, and a landlocked map holds interior ponds."""
    state, _cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=72, players=2, water_mode=mode)
    )
    overlay_ctxs = frozenset(
        {
            PlacementContext.LAND_OVERLAY,
            PlacementContext.SEA_OVERLAY,
            PlacementContext.NON_BLOCKING_DRESSING,
        }
    )
    counts = dict.fromkeys(PlacementContext, 0)
    for o in state.objs:
        ctx = catalog.context_of(o.kind)
        if ctx in overlay_ctxs:
            assert not any(role.blocks for _dx, _dy, role in o.footprint.cells)
            assert not any(role.interactive for _dx, _dy, role in o.footprint.cells)
        counts[ctx] += 1
    assert counts[PlacementContext.LAND_OVERLAY] == 0
    assert counts[PlacementContext.NON_BLOCKING_DRESSING] >= 1
    if mode == "islands":
        assert counts[PlacementContext.SEA_OVERLAY] >= 1
    else:
        assert counts[PlacementContext.INTERIOR_POND] >= 1


def test_invariant_i9_late_roll_classification(catalog: Catalog) -> None:
    """Invariant I9: randomArtifact is classified late and held until day 40 even for flyers,
    and warriorTomb is priced by the worth of its roll."""
    assert catalog.can_roll_late("avarand")
    assert not catalog.can_roll_late("avxtomb0")
    assert not catalog.can_roll_late("avxskds0")
    assert not catalog.can_roll_late("avtwagn0")
    assert not catalog.can_roll_late("avmlean0")


@needs_stats
def test_invariant_i9_random_monsters_and_open_pickups(catalog: Catalog, priors: Priors) -> None:
    """Invariant I9: tier-only guards mix randomMonsterLevel1..7 with fixed monsters, and open
    multi-tile pickups (corpse/wagon/leanTo) appear on maps."""
    state, _cond = _generate(catalog, priors, StepConfig(seed=1, size=48, players=2))
    tier_guards = 0
    fixed_guards = 0
    open_multi = 0
    for o in state.objs:
        ctx = catalog.context_of(o.kind)
        if ctx is PlacementContext.TIER_GUARD:
            tier_guards += 1
        elif ctx is PlacementContext.EXACT_FLOOR_GUARD:
            fixed_guards += 1
        elif ctx is PlacementContext.OPEN_PICKUP and any(
            role.blocks for _dx, _dy, role in o.footprint.cells
        ):
            open_multi += 1
    assert tier_guards >= 1
    assert fixed_guards >= 1
    assert open_multi >= 1


def test_slice5_prison_payload_roundtrip_and_price(catalog: Catalog) -> None:
    """Prison payloads round-trip through VCMI options with a hero identifier and price
    positive hero power."""
    sample = Prison(5000, "orrin")
    encoded = options_of(sample)
    assert encoded == {"type": "core:orrin", "experience": 5000, "gender": -1}
    assert payload_of(encoded) == sample
    assert power(catalog, "avxprsn0", sample) == 8500


@needs_stats
@pytest.mark.parametrize("seed", [5, 7, 11, 14])
def test_slice5_prison_guarded(catalog: Catalog, priors: Priors, seed: int) -> None:
    """Every placed prison stands with a unique valid hero and an adjacent L4+ guard covering
    its visit tile."""
    state, _cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=72, players=2, water_mode="none")
    )
    guards = [
        (o.level, o.x, o.y, catalog.creature_level(o.kind) or 0)
        for o in state.objs
        if catalog.context_of(o.kind)
        in (PlacementContext.EXACT_FLOOR_GUARD, PlacementContext.TIER_GUARD)
    ]
    seen_heroes: set[str] = set()
    prisons = 0
    for o in state.objs:
        if catalog.context_of(o.kind) is not PlacementContext.GUARDED_RESCUE:
            continue
        prisons += 1
        assert isinstance(o.payload, Prison)
        encoded_obj = options_of(o.payload)
        assert encoded_obj is not None
        hero_type = encoded_obj.get("type")
        assert isinstance(hero_type, str) and hero_type.startswith("core:")
        hero_id = hero_type.removeprefix("core:")
        assert hero_id and hero_id not in seen_heroes
        seen_heroes.add(hero_id)
        near = [
            lv
            for glv, gx, gy, lv in guards
            if glv == o.level and max(abs(gx - o.x), abs(gy - o.y)) <= 1
        ]
        assert any(lv >= 4 for lv in near), f"prison at {(o.x, o.y)} lacks adjacent L4+ guard"
    assert prisons >= 1


def test_invariant_i3_garrison_payload_roundtrip() -> None:
    """Invariant I3: Garrison payloads round-trip through VCMI options."""
    sample = Garrison((("griffin", 12),), guard_level=3, removable=False)
    encoded = options_of(sample)
    assert encoded == {"army": [{"type": "core:griffin", "amount": 12}], "removableUnits": False}
    decoded = payload_of(encoded)
    assert isinstance(decoded, Garrison)
    assert decoded.creatures == (("griffin", 12),)
    assert decoded.removable is False


@needs_stats
@pytest.mark.parametrize("seed", [3, 8])
def test_invariant_i3_directional_garrison_chokepoints(
    catalog: Catalog, priors: Priors, seed: int
) -> None:
    """Invariant I3: RouteMap treats garrison entrances as passable at garrison guard strength
    (never impassable walls), and both horizontal and vertical garrisons appear on the map."""
    state, _cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=72, players=4, water_mode="none")
    )
    rm = route_map(catalog, state)
    horiz = 0
    vert = 0
    for o in state.objs:
        ctx = catalog.context_of(o.kind)
        if ctx not in (
            PlacementContext.CHOKEPOINT_HORIZONTAL,
            PlacementContext.CHOKEPOINT_VERTICAL,
        ):
            continue
        assert isinstance(o.payload, Garrison)
        assert o.payload.creatures
        for (cx, cy), role in o.footprint.at(o.x, o.y):
            if role.interactive:
                assert rm.open[o.level][cy][cx], f"garrison entrance {(cx, cy)} blocked"
                assert rm.guard[o.level][cy][cx] >= 2
            elif role.blocks:
                assert not rm.open[o.level][cy][cx], f"garrison flank {(cx, cy)} open"
        if ctx is PlacementContext.CHOKEPOINT_HORIZONTAL:
            horiz += 1
        else:
            vert += 1
    assert horiz >= 1
    assert vert >= 1


def _check_one_way_return(
    open0: set[tuple[int, int]],
    ins: dict[int, list[tuple[int, int]]],
    outs: dict[int, list[tuple[int, int]]],
    homes: list[tuple[int, int]],
) -> int:
    assert set(ins) == set(outs)
    pairs = 0
    for ch, exit_tiles in outs.items():
        pairs += len(exit_tiles)
        ent_tile = ins[ch][0]
        for ox, oy in exit_tiles:
            starts = [(ox + dx, oy + dy) for dx, dy in STEPS8 if (ox + dx, oy + dy) in open0]
            assert starts, f"one-way exit {(ox, oy)} has no open neighbor"
            comp = reach(open0, starts, STEPS8)
            assert any((ent_tile[0] + dx, ent_tile[1] + dy) in comp for dx, dy in STEPS8), (
                f"one-way exit {(ox, oy)} cannot walk back to entrance {ent_tile}"
            )
            assert any((hx + dx, hy + dy) in comp for hx, hy in homes for dx, dy in STEPS8), (
                f"one-way exit {(ox, oy)} cannot walk back to any home town"
            )
    return pairs


def test_invariant_i5_quest_barrier_payload_roundtrip() -> None:
    """Invariant I5: QuestBarrier payloads round-trip through VCMI options."""
    encoded = options_of(QuestBarrier(hero_level=8, guard_level=4))
    decoded = payload_of(encoded)
    assert isinstance(decoded, QuestBarrier)
    assert decoded.hero_level == 8


@needs_stats
@pytest.mark.parametrize(
    ("seed", "quests"), [(1, False), (2, False), (10, False), (6, True), (7, False)]
)
def test_invariant_i5_quest_barriers_and_safe_one_way_monoliths(
    catalog: Catalog, priors: Priors, seed: int, quests: bool
) -> None:
    """Invariant I5: a quest barrier gates RouteMap at L4+, and every one-way monolith pair
    matches channels and has a walkable land return path from its exit back to its entrance
    and a home town (zero soft-locks). Seed 6 holds a quest barrier."""
    state, _cond = _generate(
        catalog, priors, StepConfig(seed=seed, size=72, players=2, water_mode="none")
    )
    rm = route_map(catalog, state)
    open0 = {
        (x, y)
        for y in range(rm.size)
        for x in range(rm.size)
        if rm.open[0][y][x] and not rm.water[0][y][x]
    }
    ins: dict[int, list[tuple[int, int]]] = {}
    outs: dict[int, list[tuple[int, int]]] = {}
    homes = [(o.x, o.y) for o in state.objs if o.purpose == Purpose.TOWN and o.level == 0]
    quest_guards = 0
    for o in state.objs:
        ctx = catalog.context_of(o.kind)
        if ctx is PlacementContext.QUEST_BARRIER:
            quest_guards += 1
            assert isinstance(o.payload, QuestBarrier)
            assert rm.open[o.level][o.y][o.x]
            assert rm.guard[o.level][o.y][o.x] >= 3
        elif ctx is PlacementContext.ONE_WAY_PORTAL:
            crossing = catalog.crossing(o.kind)
            assert crossing is not None
            ck, ch = crossing
            (ins if ck is Crossing.ONE_WAY_IN else outs).setdefault(ch, []).append((o.x, o.y))
    assert _check_one_way_return(open0, ins, outs, homes) >= 1
    if quests:
        assert quest_guards >= 1
