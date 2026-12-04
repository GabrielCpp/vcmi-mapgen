import numpy as np

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import CoverIndex, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.priors.spacing import SpacingFit, SpacingPriors
from vcmi_mapgen.core.reading.repeats import Kind, kind_key, kind_of
from vcmi_mapgen.core.steps.gameplay.exclusion import (
    NO_OP_EXCLUSION,
    HardRadiusExclusion,
    SpacingRule,
)
from vcmi_mapgen.core.steps.gameplay.spacing import SpotWeight


def _law(kind: Kind, p10: float = 0.5, land: int = 10000) -> SpotWeight:
    fit = SpacingFit("gamma", (3.0, 0.5), 100, p10, 2.0, 4.5, 0.0, 0.5)
    return SpotWeight(SpacingPriors({kind_key(kind): fit}), {kind: 2}, {0: land})


def test_no_op_exclusion_admits_every_cell_and_spot() -> None:
    kind: Kind = ("waterWheel", "waterWheel")
    cells = np.array([(0, 10, 10), (0, 11, 10)], dtype=np.int64)
    assert NO_OP_EXCLUSION.admits_cells(kind, Purpose.MINE, cells, [(0, 10, 10)]).tolist() == [
        True,
        True,
    ]
    assert NO_OP_EXCLUSION.refuses_spot(kind, Purpose.MINE, (0, 10, 10), [(0, 10, 10)]) is None


def test_hard_radius_exclusion_forbids_near_cells_and_admits_far_or_other_level() -> None:
    kind: Kind = ("waterWheel", "waterWheel")
    law = _law(kind, p10=0.5, land=2000)
    rule = HardRadiusExclusion(law, lambda _k, n: float(max(2, n + 1)))
    cells = np.array([(0, 15, 10), (0, 50, 10), (1, 10, 10)], dtype=np.int64)
    assert rule.admits_cells(kind, Purpose.MINE, cells, [(0, 10, 10)]).tolist() == [
        False,
        True,
        True,
    ]
    assert rule.refuses_spot(kind, Purpose.MINE, (0, 15, 10), [(0, 10, 10)]) is not None
    assert rule.refuses_spot(kind, Purpose.MINE, (0, 50, 10), [(0, 10, 10)]) is None


def test_spacing_rule_enforces_hard_radius_and_tracks_cover_rollback(catalog: Catalog) -> None:
    ident = catalog.mines_by_resource("snow")["waterWheel"][0]
    kind = kind_of(ident)
    law = _law(kind, p10=0.5, land=2000)
    spacing = SpacingRule(catalog, 0)
    covers = CoverIndex(rules=(spacing,))
    first = PlacedObject.at(ident, (10, 10), level=0, purpose=Purpose.MINE)
    near = PlacedObject.at(ident, (15, 10), level=0, purpose=Purpose.MINE)
    far = PlacedObject.at(ident, (50, 10), level=0, purpose=Purpose.MINE)

    covers.add(first)
    assert covers.accepts(near)

    spacing.arm(HardRadiusExclusion(law, lambda _k, n: float(max(2, n + 1))))
    assert not covers.accepts(near)
    assert covers.accepts(far)

    mark = covers.mark()
    covers.add(far)
    near_far = PlacedObject.at(ident, (54, 10), level=0, purpose=Purpose.MINE)
    assert not covers.accepts(near_far)
    covers.rollback(mark)
    assert covers.accepts(near_far)

    spacing.disarm()
    assert covers.accepts(near)
