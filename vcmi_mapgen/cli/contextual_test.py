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
