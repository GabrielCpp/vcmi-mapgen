"""The fitted odds of water on each surface tile and the corpus maps' water targets."""

from dataclasses import dataclass

OPEN_SEA_REACH = 2
"""A water tile is open sea when no water decoration blocks a tile within this many king
steps of it."""
MIN_OPEN_SEA = 9
"""The fewest tiles of one open sea the corpus counts as a sea and not a gap."""


@dataclass(frozen=True, slots=True)
class WaterTarget:
    """One corpus map's water: its share of the surface, its share of the map edge, its
    land masses above 5% of the land, the water tiles its water decoration blocks per
    water tile, the area of each island, a land piece below 5% of the land, as a share
    of the map, the share of its water that is open sea, and its open seas of at least
    ``MIN_OPEN_SEA`` tiles per water tile."""

    share: float
    edge: float
    masses: int
    dress: float = 0.0
    islands: tuple[float, ...] = ()
    clear: float = 0.0
    seas: float = 0.0


@dataclass(frozen=True, slots=True)
class WaterPriors:
    """The logistic coefficients over the water features, ``beta`` with the neighbour terms
    and ``static_beta`` without them, one target per corpus map, and how many water
    decorations of each kind the corpus maps with water hold."""

    beta: tuple[float, ...] = ()
    static_beta: tuple[float, ...] = ()
    targets: tuple[WaterTarget, ...] = ()
    dress_kinds: tuple[tuple[str, int], ...] = ()
