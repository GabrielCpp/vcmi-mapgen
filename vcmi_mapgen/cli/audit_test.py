"""Reliability tests for the corpus variety and inventory coverage audit."""

import pytest

from vcmi_mapgen.cli.audit import (
    ACTIVE_CONTEXTS,
    ALL_PLACED_CONTEXTS,
    audit_inventory,
    audit_variety,
)
from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.conftest import gameplay_mined, vegetation_mined
from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.corpus.inventory import INVENTORY_FILE

needs_stats = pytest.mark.skipif(not vegetation_mined(), reason="data/pp stats not mined")


@needs_stats
def test_audit_variety_green(catalog: Catalog, settings: Settings) -> None:
    """Every active corpus (purpose, animation) on land must be reachable through the catalog."""
    if not gameplay_mined():
        pytest.skip("gameplay stats not mined")
    gaps = audit_variety(catalog, settings.pp_dir)
    assert gaps == [], f"variety gaps: {gaps}"


@needs_stats
def test_audit_inventory_active_green(catalog: Catalog, settings: Settings) -> None:
    """Every corpus object type across all 168 types must resolve to a reachable animation
    in an active placement context or carry an explicit exclusion reason."""
    if not (settings.pp_dir / INVENTORY_FILE).exists():
        pytest.skip("corpus_inventory.json not mined")
    assert ACTIVE_CONTEXTS == ALL_PLACED_CONTEXTS
    gaps = audit_inventory(catalog, settings.pp_dir, ALL_PLACED_CONTEXTS, include_pending=True)
    assert gaps == [], f"inventory gaps: {gaps}"


def test_open_and_contested_visitables_in_catalog(catalog: Catalog) -> None:
    """Every Slice 1 open and contested visitable type must belong to its context and appear
    in `by_context`, and `refugeeCamp` must price a positive weekly army strength."""
    open_types = {i.type for i in catalog.by_context(PlacementContext.OPEN_VISITABLE, "grass")}
    contested_types = {
        i.type for i in catalog.by_context(PlacementContext.CONTESTED_VISITABLE, "grass")
    }
    assert {
        "sanctuary",
        "altarOfSacrifice",
        "tavern",
        "tradingPostDUPLICATE",
        "freelancersGuild",
        "warMachineFactory",
    }.issubset(open_types)
    assert {"blackMarket", "refugeeCamp"}.issubset(contested_types)
    snow_types = {i.type for i in catalog.by_context(PlacementContext.OPEN_VISITABLE, "snow")}
    assert "tradingPost" in snow_types
    assert "tradingPost" not in open_types
    assert catalog.dwelling_week("avgrefg0") > 0
    assert catalog.dwelling_one("avgrefg0") > 0
