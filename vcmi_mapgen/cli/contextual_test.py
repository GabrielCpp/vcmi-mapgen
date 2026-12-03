"""End-to-end invariant tests for contextual object placement."""

from __future__ import annotations

import contextlib
import io

import pytest

from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.conftest import gameplay_mined, vegetation_mined
from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.placement.context import MapConditions
from vcmi_mapgen.corpus.priors import load_priors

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
