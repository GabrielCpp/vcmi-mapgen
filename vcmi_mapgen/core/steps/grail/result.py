"""GrailStep's result."""

from __future__ import annotations

from dataclasses import dataclass

from vcmi_mapgen.core.model import PlacedObject


@dataclass(frozen=True, slots=True)
class GrailSite:
    """The grail on its tile, and the days each seat spends to stand on that tile, in the
    order of ``player_towns``."""

    obj: PlacedObject
    days: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class GrailResult:
    """Where the grail lies. A map with no free land tile every seat reaches has no site,
    and the game then picks the tile itself."""

    site: GrailSite | None = None
