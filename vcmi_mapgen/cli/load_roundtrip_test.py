"""A generated map written to a `.vmap` and loaded back claims what the in-memory map claims."""

import contextlib
import io
from pathlib import Path
from typing import cast

import pytest

from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.conftest import corpus_tiler, find_install
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Keeper, MapState, Reward
from vcmi_mapgen.core.pipeline import ProviderRegistry
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.claimed import Claim, claims_of, owner_maps
from vcmi_mapgen.core.reading.places import owners_of
from vcmi_mapgen.renderers.vmap import VmapRenderer
from vcmi_mapgen.vcmi.catalog.adapter import VcmiCatalog
from vcmi_mapgen.vcmi.load import load_map, map_owners


def _by_seat_order(claims: list[Claim]) -> list[tuple[int, tuple[int, ...]]]:
    """Each claim's value with its days sorted, so two seat orders compare equal."""
    return sorted((c.value, tuple(sorted(-1 if d is None else d for d in c.days))) for c in claims)


@pytest.mark.skipif(find_install() is None, reason="VCMI install not available")
def test_a_loaded_generated_map_claims_what_the_in_memory_map_claims(
    catalog: Catalog, priors: Priors, tmp_path: Path
) -> None:
    state = MapState(size=36)
    ctx = ProviderRegistry()
    with contextlib.redirect_stdout(io.StringIO()):
        for _name, step in build_steps(priors, StepConfig(seed=5, size=36)):
            step.inject(ctx)
            step.run(catalog, state)
    mods = cast(VcmiCatalog, catalog).mods
    renderer = VmapRenderer(str(tmp_path), corpus_tiler(), find_install(), mods)
    path = renderer.render(state, "round.vmap", name="round")
    ladder = Ladder(priors.effort.toll, priors.army)
    made = claims_of(
        catalog, state, owner_maps(catalog, state, owners_of(state), ladder.toll), ladder
    )
    loaded = load_map(path)
    back = claims_of(
        catalog, loaded, owner_maps(catalog, loaded, map_owners(path), ladder.toll), ladder
    )
    assert any(isinstance(o.payload, Keeper | Reward) for o in loaded.objs)
    assert _by_seat_order(back) == _by_seat_order(made)
