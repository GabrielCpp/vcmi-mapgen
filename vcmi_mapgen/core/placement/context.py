"""Map conditions, context-based animation weights, and the `ContextPlacer` role."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.priors.gameplay import TerrainStats


@dataclass(frozen=True, slots=True)
class MapConditions:
    """Map-wide feature predicates derived from terrain topology."""

    has_navigable_sea: bool = False
    coastal_zids: frozenset[tuple[int, int]] = frozenset()
    has_subterrain: bool = False
    has_rivers: bool = False


class ContextPlacer(Protocol):
    """Contract every contextual placement strategy exposes for audit reachability."""

    @property
    def contexts(self) -> frozenset[PlacementContext]:
        """The placement contexts this placer handles."""
        ...

    def reachable(
        self, catalog: Catalog, conditions: MapConditions, terrains: tuple[str, ...]
    ) -> set[str]:
        """The lowercase object kinds this placer can draw under ``conditions``."""
        ...


def context_anim_weights(
    catalog: Catalog, context: PlacementContext, terrain: str, st: TerrainStats
) -> dict[str, int]:
    """Corpus animation counts on ``terrain`` restricted to identities in ``context``."""
    out: dict[str, int] = {}
    for ident in catalog.by_context(context, terrain):
        anim = ident.kind.lower()
        spec = catalog.spec(anim)
        purpose = None if spec is None else spec.purpose
        if purpose is None:
            continue
        weight = st.anim_w.get(str(purpose), {}).get(anim, 0)
        if weight > 0:
            out[anim] = weight
    return out


def context_count(
    catalog: Catalog, context: PlacementContext, terrain: str, st: TerrainStats
) -> int:
    """Total corpus placements on ``terrain`` of identities in ``context``."""
    return sum(context_anim_weights(catalog, context, terrain, st).values())
