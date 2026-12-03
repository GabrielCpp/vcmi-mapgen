"""A named artifact stands at most once on a whole generated map, as a pickup or as the pay of a
hut, a box or a gift."""

from __future__ import annotations

import collections

import pytest

from vcmi_mapgen.cli.steps import StepConfig, build_steps
from vcmi_mapgen.conftest import find_install
from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Gift, PlacedObject, Quest, Reward
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.priors.bundle import Priors


def _named(catalog: Catalog, obj: PlacedObject) -> list[str]:
    ident = catalog.identity_of(obj.kind)
    names = [str(ident.subtype)] if ident.type == "artifact" else []
    match obj.payload:
        case Quest(reward=reward) | Gift(reward=reward) | (Reward() as reward):
            names.append(reward.artifact)
        case _:
            pass
    return [n for n in names if n]


@pytest.mark.skipif(find_install() is None, reason="needs the VCMI config of a local install")
def test_a_named_artifact_stands_at_most_once(catalog: Catalog, priors: Priors) -> None:
    """Defect caught: one named relic dealt to every seat, so a map held as many copies of it
    as it had players."""
    config = StepConfig(3, 48)
    pipeline = Pipeline(catalog, config.size)
    for _name, step in build_steps(priors, config):
        _ = pipeline.add_step(step)
    state = pipeline.run()
    counts = collections.Counter(n for o in state.objs for n in _named(catalog, o))
    assert {n: c for n, c in counts.items() if c > 1} == {}
