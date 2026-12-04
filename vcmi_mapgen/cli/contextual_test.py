"""End-to-end invariant tests for contextual object placement."""

from __future__ import annotations

import contextlib
import io

import pytest

from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.conftest import gameplay_mined, vegetation_mined
from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model import Prison
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.placement.context import MapConditions
from vcmi_mapgen.core.placement.power import power
from vcmi_mapgen.corpus.priors import load_priors
from vcmi_mapgen.vcmi.options import options_of, payload_of

needs_stats = pytest.mark.skipif(not vegetation_mined(), reason="data/pp stats not mined")


@needs_stats
def test_invariant_i2_lighthouse_only_with_navigable_sea(
    catalog: Catalog, settings: Settings
) -> None:
    """Invariant I2: lighthouses never appear on landlocked maps and can appear on island maps."""
    if not gameplay_mined():
        pytest.skip("gameplay stats not mined")
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    for seed in (1, 2, 3):
        pipe = Pipeline(catalog, 48)
        for _name, step in build_steps(
            priors, StepConfig(seed=seed, size=48, players=2, water_mode="none")
        ):
            _ = pipe.add_step(step)
        with contextlib.redirect_stdout(io.StringIO()):
            state = pipe.run()
        cond = pipe.ctx.require(MapConditions)
        assert not cond.has_navigable_sea
        maritime = [
            o for o in state.objs if catalog.context_of(o.kind) is PlacementContext.MARITIME_SUPPORT
        ]
        assert maritime == []
    found = 0
    for seed in (5, 7, 11, 13):
        pipe = Pipeline(catalog, 72)
        for _name, step in build_steps(
            priors, StepConfig(seed=seed, size=72, players=2, water_mode="islands")
        ):
            _ = pipe.add_step(step)
        with contextlib.redirect_stdout(io.StringIO()):
            state = pipe.run()
        cond = pipe.ctx.require(MapConditions)
        assert cond.has_navigable_sea
        assert cond.coastal_zids
        found += sum(
            1 for o in state.objs if catalog.context_of(o.kind) is PlacementContext.MARITIME_SUPPORT
        )
    assert found >= 1


@needs_stats
def test_invariant_i4_overlays_and_ponds_non_blocking_and_placed(
    catalog: Catalog, settings: Settings
) -> None:
    """Invariant I4: every land overlay, sea overlay, and hole has zero blocking cells and
    zero interactive cells, and interior ponds / overlays / holes appear across generated maps."""
    if not gameplay_mined():
        pytest.skip("gameplay stats not mined")
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    overlay_ctxs = frozenset(
        {
            PlacementContext.LAND_OVERLAY,
            PlacementContext.SEA_OVERLAY,
            PlacementContext.NON_BLOCKING_DRESSING,
        }
    )
    land_mods = 0
    sea_mods = 0
    holes = 0
    ponds = 0
    for seed, mode in ((1, "none"), (5, "islands"), (7, "islands")):
        pipe = Pipeline(catalog, 72)
        for _name, step in build_steps(
            priors, StepConfig(seed=seed, size=72, players=2, water_mode=mode)
        ):
            _ = pipe.add_step(step)
        with contextlib.redirect_stdout(io.StringIO()):
            state = pipe.run()
        for o in state.objs:
            ctx = catalog.context_of(o.kind)
            if ctx in overlay_ctxs:
                assert not any(role.blocks for _dx, _dy, role in o.footprint.cells)
                assert not any(role.interactive for _dx, _dy, role in o.footprint.cells)
            if ctx is PlacementContext.LAND_OVERLAY:
                land_mods += 1
            elif ctx is PlacementContext.SEA_OVERLAY:
                sea_mods += 1
            elif ctx is PlacementContext.NON_BLOCKING_DRESSING:
                holes += 1
            elif ctx is PlacementContext.INTERIOR_POND:
                ponds += 1
    assert land_mods >= 1
    assert sea_mods >= 1
    assert holes >= 1
    assert ponds >= 1


@needs_stats
def test_invariant_i9_random_monsters_and_late_roll_pickups(
    catalog: Catalog, settings: Settings
) -> None:
    """Invariant I9: tier-only guards mix randomMonsterLevel1..7 with fixed monsters,
    warriorTomb/randomArtifact are classified late and held until day 40 even for flyers,
    and open multi-tile pickups (corpse/wagon/leanTo) appear on maps."""
    if not gameplay_mined():
        pytest.skip("gameplay stats not mined")
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    assert catalog.can_roll_late("avarand")
    assert catalog.can_roll_late("avxtomb0")
    assert not catalog.can_roll_late("avxskds0")
    assert not catalog.can_roll_late("avtwagn0")
    assert not catalog.can_roll_late("avmlean0")
    tier_guards = 0
    fixed_guards = 0
    open_multi = 0
    for seed in (1, 2, 3):
        pipe = Pipeline(catalog, 48)
        for _name, step in build_steps(priors, StepConfig(seed=seed, size=48, players=2)):
            _ = pipe.add_step(step)
        with contextlib.redirect_stdout(io.StringIO()):
            state = pipe.run()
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


@needs_stats
def test_slice5_prison_roundtrip_guarded_and_priced(catalog: Catalog, settings: Settings) -> None:
    """Prison payloads round-trip through VCMI options, price positive hero power, and every
    placed prison stands with an adjacent L4+ guard covering its visit tile."""
    encoded = options_of(Prison(5000))
    assert encoded == {"experience": 5000, "gender": -1}
    assert payload_of(encoded) == Prison(5000)
    assert power(catalog, "avxprsn0", Prison(5000)) == 8500
    if not gameplay_mined():
        pytest.skip("gameplay stats not mined")
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    prisons = 0
    for seed in (1, 5, 7, 11, 13):
        pipe = Pipeline(catalog, 72)
        for _name, step in build_steps(
            priors, StepConfig(seed=seed, size=72, players=2, water_mode="none")
        ):
            _ = pipe.add_step(step)
        with contextlib.redirect_stdout(io.StringIO()):
            state = pipe.run()
        guards = [
            (o.level, o.x, o.y, catalog.creature_level(o.kind) or 0)
            for o in state.objs
            if catalog.context_of(o.kind)
            in (PlacementContext.EXACT_FLOOR_GUARD, PlacementContext.TIER_GUARD)
        ]
        for o in state.objs:
            if catalog.context_of(o.kind) is not PlacementContext.GUARDED_RESCUE:
                continue
            prisons += 1
            assert isinstance(o.payload, Prison)
            near = [
                lv
                for glv, gx, gy, lv in guards
                if glv == o.level and max(abs(gx - o.x), abs(gy - o.y)) <= 1
            ]
            assert any(lv >= 4 for lv in near), f"prison at {(o.x, o.y)} lacks adjacent L4+ guard"
    assert prisons >= 1
