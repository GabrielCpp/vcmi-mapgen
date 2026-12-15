"""The home sites, planned on the bare land before any shape grows: each seat gets the room
its town needs, as far by walking from the other seats as a few draws find."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.grid.reach import STEPS4, distances
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.steps.terrain_gen.layout import Land, main_land, roomy
from vcmi_mapgen.core.steps.terrain_gen.place_draws import HOME_FLOOR

HOME_DRAWS = 12
"""How many sets of sites the plan tries before it settles for the widest."""

CORE_SIDE = 7
"""The width of the land around a town point that never leaves its home."""

HOME_ROOM = 215
"""The least tiles a home place grows to: what its town, sawmill, ore pit and obelisk need
inside an uneven round outline."""

SITE_CANDIDATES = 10
"""How many random sites each seat after the first chooses among."""


@dataclass(frozen=True, slots=True)
class Homes:
    """Player ``i`` is at home in place ``places[i]``, its town room centred on
    ``points[i]``. ``gap`` is the least walking distance between two points over the side."""

    places: tuple[int, ...]
    points: tuple[Tile, ...]
    gap: float


def room_side() -> int:
    """The width of the land a home town needs, and the least gap between two town points."""
    return math.ceil(math.sqrt(HOME_FLOOR))


def room_tiles(point: Tile, side: int) -> frozenset[Tile]:
    """The disc ``side`` tiles wide centred on ``point``."""
    h = side // 2
    x, y = point
    return frozenset(
        (x + dx, y + dy)
        for dx in range(-h, h + 1)
        for dy in range(-h, h + 1)
        if math.hypot(dx, dy) <= side / 2
    )


def home_size(cap: int, budget: float, share: float) -> int:
    """The tiles one home place is planned at: its corpus size ``cap``, held under the
    ``budget`` of its territory and half the land ``share`` of one seat, so land to fight
    over is left between two homes, and never under ``HOME_ROOM``."""
    return max(HOME_ROOM, round(min(cap, budget, share / 2)))


def _clear(site: Tile, taken: Sequence[Tile]) -> bool:
    side = room_side()
    return all(max(abs(site[0] - x), abs(site[1] - y)) >= side for x, y in taken)


def _pick(
    pool: Sequence[Tile], near: Sequence[dict[Tile, int]], taken: Sequence[Tile], rng: random.Random
) -> Tile:
    free = [t for t in pool if _clear(t, taken)]
    picks = rng.sample(free, min(SITE_CANDIDATES, len(free))) if free else list(pool)
    return max(picks, key=lambda t: (min((d.get(t, 0) for d in near), default=0), t))


def plan_homes(land: Land, k: int, target_gap: float, rng: random.Random) -> tuple[Tile, ...]:
    """The town point of each of ``k`` seats on the largest mass of ``land``, in seat order,
    fewer only when the mass holds fewer tiles. Every point is the middle of a square of
    nearly all land, ``room_side`` tiles wide or the widest the mass holds. Each draw starts
    from a random site and adds the farthest by walking among a few random ones, its square
    clear of the others where one is. The first draw of clear squares whose sites stand
    ``target_gap`` of the side apart wins, else the widest of those drawn, clear ones first."""
    mass = main_land(land)
    walk = frozenset((x, y) for y, row in enumerate(mass) for x, v in enumerate(row) if v)
    pool = next(
        (sorted(r) for side in range(room_side(), 1, -2) if len(r := roomy(mass, side)) >= k),
        sorted(walk),
    )
    best: tuple[bool, float, tuple[Tile, ...]] = (False, -1.0, ())
    for _ in range(HOME_DRAWS):
        sites: list[Tile] = []
        near: list[dict[Tile, int]] = []
        gap = math.inf
        clear = True
        while len(sites) < min(k, len(pool)):
            site = _pick([t for t in pool if t not in sites], near, sites, rng)
            gap = min([gap, *(d.get(site, 0) / len(land) for d in near)])
            clear = clear and _clear(site, sites)
            sites.append(site)
            near.append(distances(walk, [site], STEPS4))
        if (clear, gap) > best[:2]:
            rng.shuffle(sites)
            best = (clear, gap, tuple(sites))
        if clear and gap >= target_gap:
            break
    return best[2]
