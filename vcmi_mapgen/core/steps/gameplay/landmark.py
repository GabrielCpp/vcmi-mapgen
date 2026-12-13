"""Accent landmarks: every accent patch of ``LANDMARK_FLOOR`` tiles or more holds one gold
mine, abandoned mine, permanent stat building or dwelling, its entrance on the patch. A
town's dwelling stands only as a random one. The first kind is drawn by the corpus patch mix,
and the others follow in list order when the patch has no room for it. A gold mine stands
only where the gold rule admits it. The patch the homes reach last holds a dragon dwelling
instead, guarded at the top level. A zone whose land still holds no gameplay object once
the map-wide pass ends gets one landmark on its own ground."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import final

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import FLANKED, Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.fallback import smaller
from vcmi_mapgen.core.placement.guards import Fit
from vcmi_mapgen.core.placement.late import late_guard
from vcmi_mapgen.core.placement.site import ZoneSite, door_cells
from vcmi_mapgen.core.planning.landmarks import (
    GOLD_MINE,
    TOP_TIER,
    above_top_tier,
    kind_order,
    landmark_pool,
)
from vcmi_mapgen.core.reading.effort import Effort
from vcmi_mapgen.core.reading.paint import Accent
from vcmi_mapgen.core.reading.routes import Spot

LANDMARK_FLOOR = 20
LANDMARK_SALT = 0x1A4D
GAMEPLAY = frozenset(FLANKED) - {Purpose.INFO, Purpose.OBELISK}

type Admits = Callable[[Spot], bool]


def dragon_pool(catalog: Catalog, terrain: str) -> list[Identity]:
    """The dwellings on ``terrain`` that recruit above the top tier."""
    return [i for i in catalog.candidates(Purpose.DWELLING, terrain) if above_top_tier(catalog, i)]


def dragon_order(
    levels: Mapping[int, Sequence[Accent]], effort: Callable[[Spot], Effort | None]
) -> list[tuple[int, Accent]]:
    """The patches at or above the floor that a home reaches, the costliest to reach first,
    each priced at its cheapest tile, the larger patch first on a tie."""
    ranked: list[tuple[tuple[int, int, Tile], int, Accent]] = []
    for level, patches in sorted(levels.items()):
        for patch in patches:
            if patch.size < LANDMARK_FLOOR:
                continue
            found = [e.total for x, y in patch.tiles if (e := effort(Spot(level, x, y)))]
            if found:
                x, y = min(patch.tiles)
                ranked.append(((-min(found), -patch.size, (x, y)), level, patch))
    return [(level, patch) for _, level, patch in sorted(ranked, key=lambda r: (r[0], r[1]))]


def patch_rng(seed: int, level: int, patch: Accent) -> random.Random:
    """The draw of one patch, the same whichever zone order reaches it."""
    x, y = min(patch.tiles)
    return random.Random(seed ^ LANDMARK_SALT ^ (level * 7919) ^ (x * 104729 + y))


def spot_order(tiles: frozenset[Tile], ident: Identity) -> list[Tile]:
    """The patch tiles nearest the anchor that centres ``ident`` on the patch first."""
    cx = sum(x for x, _ in tiles) / len(tiles) + (ident.footprint.width - 1) / 2.0
    cy = sum(y for _, y in tiles) / len(tiles) + (ident.footprint.height - 1) / 2.0
    return sorted(tiles, key=lambda t: ((t[0] - cx) ** 2 + (t[1] - cy) ** 2, t))


@final
@dataclass(frozen=True, slots=True)
class PatchFooting:
    """The zone footing with every door cell of the body on the patch."""

    patch: frozenset[Tile]
    mine: bool = False

    def admits(self, site: ZoneSite, ident: Identity, anchor: Tile) -> bool:
        fw, fh = ident.footprint.width, ident.footprint.height
        x, y = anchor
        near = any((x - dx, y - dy) in self.patch for dx in range(fw) for dy in range(fh))
        return near and anchor in site.ts

    def fit(self, site: ZoneSite, ident: Identity, anchor: Tile) -> Fit | None:
        if not all(t in self.patch for t in door_cells(ident.footprint, anchor)):
            return None
        return site.fit(ident, anchor, self.mine)


def place_landmark(
    site: ZoneSite,
    patch: Accent,
    terrain: str,
    rng: random.Random,
    gold: Admits | None = None,
) -> PlacedObject | None:
    """Stand one landmark on ``patch``, whose ground is ``terrain``: the drawn kind first, a
    smaller object of the same kind next, then the next kind. A place that upgrades an army
    stands behind the guard that holds it until day 40. A gold mine keeps its entrance
    on the patch tiles ``gold`` admits, and gives way to the next kind when none is left."""
    for kind in kind_order(rng):
        pool = landmark_pool(site.catalog, kind, terrain)
        tiles = patch.tiles
        if kind == GOLD_MINE and gold is not None:
            tiles = frozenset(t for t in tiles if gold(Spot(site.lf.level, *t)))
        if not pool or not tiles:
            continue
        footing = PatchFooting(tiles, kind.purpose == Purpose.MINE)
        first = rng.choice(pool)
        for ident in (first, *smaller(site, pool, first)):
            guard = late_guard(site.catalog, site.stacks, ident)
            obj = site.place(kind.purpose, ident, spot_order(tiles, ident), footing, guard)
            if obj is not None:
                return obj
    return None


def stand_dragon(
    site: ZoneSite, patch: Accent, terrain: str, rng: random.Random
) -> PlacedObject | None:
    """Stand one dragon dwelling on ``patch`` behind a top-level guard, None when the
    terrain offers none or none fits."""
    pool = dragon_pool(site.catalog, terrain)
    if not pool:
        return None
    footing = PatchFooting(patch.tiles, mine=True)
    first = rng.choice(pool)
    for ident in (first, *smaller(site, pool, first)):
        order = spot_order(patch.tiles, ident)
        obj = site.place(Purpose.DWELLING, ident, order, footing, guard=TOP_TIER)
        if obj is not None:
            return obj
    return None


def place_dragon(
    sites: Mapping[tuple[int, int], ZoneSite], order: Sequence[tuple[int, Accent]], seed: int
) -> tuple[int, Accent] | None:
    """Stand one dragon dwelling on the first patch of ``order`` with room for it, and return
    that patch. None when no patch has room."""
    for level, patch in order:
        site = sites.get((level, patch.place))
        if site is None:
            continue
        terrain = site.catalog.terrain_name(int(patch.terrain))
        if stand_dragon(site, patch, terrain, patch_rng(seed, level, patch)) is not None:
            return level, patch
        x, y = min(patch.tiles)
        print(f"  zone {site.zid}: no dragon dwelling fits the {terrain} patch at {(x, y)}")
    return None


def place_landmarks(
    site: ZoneSite,
    patches: Sequence[Accent],
    seed: int,
    skip: Accent | None = None,
    gold: Admits | None = None,
) -> int:
    """Stand one landmark on each of the zone's patches at or above the floor but ``skip``,
    the largest first, each gold mine on the tiles ``gold`` admits, and return how many
    stood. A patch with no room logs why."""
    placed = 0
    big = [p for p in patches if p.place == site.zid and p.size >= LANDMARK_FLOOR and p != skip]
    for patch in sorted(big, key=lambda p: (-p.size, min(p.tiles))):
        x, y = min(patch.tiles)
        terrain = site.catalog.terrain_name(int(patch.terrain))
        if place_landmark(site, patch, terrain, patch_rng(seed, site.lf.level, patch), gold):
            placed += 1
            continue
        print(
            f"  zone {site.zid}: no landmark fits the {terrain} patch at {(x, y)} "
            + f"({patch.size} tiles)"
        )
    return placed


def is_bare(site: ZoneSite, objs: Sequence[PlacedObject]) -> bool:
    """Whether none of ``objs`` is a gameplay object with its door on the zone's land."""
    return not any(
        t in site.ts
        for o in objs
        if o.purpose in GAMEPLAY
        for t, role in o.footprint.at(o.x, o.y)
        if role.interactive
    )


def place_bare(
    site: ZoneSite, ground: Sequence[Sequence[Terrain]], seed: int
) -> PlacedObject | None:
    """Stand one landmark on a bare zone, on its most common terrain, and log when none fits."""
    terrain = Counter(ground[y][x] for x, y in site.ts).most_common(1)[0][0]
    patch = Accent(site.zid, terrain, frozenset(site.ts))
    name = site.catalog.terrain_name(int(terrain))
    obj = place_landmark(site, patch, name, patch_rng(seed, site.lf.level, patch))
    if obj is None:
        print(f"  zone {site.zid}: no landmark fits the bare zone at {min(site.ts)}")
    return obj
