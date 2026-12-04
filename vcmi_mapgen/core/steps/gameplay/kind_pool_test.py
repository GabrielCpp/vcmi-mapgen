import random
from types import SimpleNamespace
from typing import cast

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.site import ZoneSite
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.reading.families import dwelling_family
from vcmi_mapgen.core.reading.repeats import kind_of
from vcmi_mapgen.core.steps.gameplay.bands import Slot
from vcmi_mapgen.core.steps.gameplay.kind_pool import KindPool
from vcmi_mapgen.core.steps.gameplay.pick import Picker


def _sites(*terrains: str, anim_w: dict[str, dict[str, int]] | None = None) -> list[ZoneSite]:
    st = TerrainStats(0, {}, anim_w or {}, {}, {}, {}, [], [], [], 0.0, {})
    return [
        cast(
            ZoneSite,
            cast(
                object,
                SimpleNamespace(
                    ts=[(x, 0) for x in range(10)], zone=SimpleNamespace(terrain=t), st=st
                ),
            ),
        )
        for t in terrains
    ]


def _slots() -> list[Slot]:
    return [Slot(Purpose.BONUS_TEMP)] * 12 + [Slot(dwelling_family(3), None, 1, 4)] * 4


def test_the_kind_pool_is_deterministic_for_a_seed(catalog: Catalog) -> None:
    sites = _sites("grass", "dirt")
    slots = _slots()
    one = KindPool.build(Picker(catalog, random.Random(1)), sites, slots, random.Random(5))
    two = KindPool.build(Picker(catalog, random.Random(1)), sites, slots, random.Random(5))
    assert [one.draw(s.family) for s in slots] == [two.draw(s.family) for s in slots]


def test_a_kind_no_terrain_offers_is_never_drawn(catalog: Catalog) -> None:
    sites = _sites("grass")
    picker = Picker(catalog, random.Random(1))
    offered = set(picker.kinds(Purpose.BONUS_TEMP, "grass", sites[0].st))
    pool = KindPool.build(picker, sites, [Slot(Purpose.BONUS_TEMP)] * 40, random.Random(2))
    drawn = {pool.draw(Purpose.BONUS_TEMP) for _ in range(40)}
    assert drawn <= offered


def test_exhausting_a_kind_retires_it_and_substitutes_siblings(catalog: Catalog) -> None:
    sites = _sites("grass")
    picker = Picker(catalog, random.Random(1))
    pool = KindPool.build(picker, sites, [Slot(Purpose.BONUS_TEMP)] * 10, random.Random(2))
    first = pool.draw(Purpose.BONUS_TEMP)
    assert first is not None
    pool.exhaust(Purpose.BONUS_TEMP, first)
    rest = {pool.draw(Purpose.BONUS_TEMP) for _ in range(30)}
    assert first not in rest
    assert None not in rest


def test_exhausting_every_kind_returns_none(catalog: Catalog) -> None:
    sites = _sites("subterra")
    picker = Picker(catalog, random.Random(1))
    pool = KindPool.build(picker, sites, [Slot(Purpose.MANA)], random.Random(2))
    assert pool.draw(Purpose.MANA) is None


def test_expected_count_includes_standing_copies_and_scales_past_one(catalog: Catalog) -> None:
    picker = Picker(catalog, random.Random(1))
    ident = catalog.candidates(Purpose.BONUS_TEMP, "grass")[0]
    picker.use(ident, PlacedObject(3, 3, 0, Purpose.BONUS_TEMP, ident.kind, ident.footprint))
    pool = KindPool.build(picker, _sites("grass"), [Slot(Purpose.BONUS_TEMP)] * 9, random.Random(2))
    kind = kind_of(ident)
    assert pool.expected_counts[kind] > 1.0
    assert pool.expected(kind, 1) >= 2.0
    assert pool.expected(("rare", "kind"), 1) == 2.0
