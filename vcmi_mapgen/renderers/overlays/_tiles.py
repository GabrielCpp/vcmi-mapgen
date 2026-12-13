"""Shared tile-classification helpers for overlays operating on a MapState:
passable-tile computation, background/structure/solo-visit object classification,
a tile -> zone lookup, and loot-zone tile detection -- reused by PocketOverlay,
PassageOverlay, GuardOverlay so each doesn't reimplement blocked-tile computation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from vcmi_mapgen.core.model import PlacedObject, Tile, Zone
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP

NB8: list[Tile] = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]

# A visitable object whose visit tile is "owned" by the structure for pocket geometry
# (excluded from passable-for-pockets even though it's walkable terrain).
STRUCTURE_PURPOSES = frozenset(
    {
        "TOWN",
        "MINE",
        "DWELLING",
        "STAT_PERMANENT",
        "BONUS_TEMP",
        "SPELL_SKILL",
        "BANK",
        "INFO",
        "OBELISK",
        "MANA",
        "QUEST_GATE",
    }
)


def passable_tiles(
    terrain: Sequence[Sequence[Terrain]], objs: Iterable[PlacedObject], level: int
) -> set[Tile]:
    """Land tiles (not water/rock) minus any object's blocking footprint on `level`."""
    land = {(x, y) for y, row in enumerate(terrain) for x, t in enumerate(row) if t.is_land}
    blocked: set[Tile] = set()
    for o in objs:
        if o.level != level:
            continue
        mask = o.footprint
        if not mask.cells:
            continue
        for tx, ty, blk in FP.anchored_cells(mask, o.x, o.y):
            if blk:
                blocked.add((tx, ty))
    return land - blocked


def classify_objects(
    objs: Iterable[PlacedObject], level: int
) -> tuple[set[Tile], set[Tile], set[Tile], set[Tile]]:
    """(background, struct_body, struct_visit, solo_visit) tile sets for `level`.

    solo_visit: structures with NO blocking body cells and exactly ONE visit tile --
    pure single-tile visitable objects (shrines, events, signs). They may sit inside
    a pocket but are never pocket entrance/wall tiles.
    """
    background: set[Tile] = set()
    struct_body: set[Tile] = set()
    struct_visit: set[Tile] = set()
    solo_visit: set[Tile] = set()
    for o in objs:
        if o.level != level:
            continue
        purpose = o.purpose
        mask = o.footprint
        if not mask.cells:
            continue
        ox, oy = o.x, o.y
        if purpose in STRUCTURE_PURPOSES or purpose == "WATER_TRANSPORT":
            visit = set(FP.interactive_cells(mask, ox, oy))
            body = {
                (cx, cy)
                for cx, cy, blk in FP.anchored_cells(mask, ox, oy)
                if blk and (cx, cy) not in visit
            }
            if purpose != "WATER_TRANSPORT" and not body and len(visit) == 1:
                solo_visit |= visit
            else:
                struct_visit |= visit
                struct_body |= body
        elif not purpose or purpose == "DECORATION":
            for cx, cy, blk in FP.anchored_cells(mask, ox, oy):
                if blk:
                    background.add((cx, cy))
    background -= struct_body | struct_visit | solo_visit
    return background, struct_body, struct_visit, solo_visit


def zone_lookup(zones: Mapping[int, Zone]) -> dict[Tile, int]:
    """tile -> zone id, from one level of TerrainStep's `Segmentation.zones`."""
    lookup: dict[Tile, int] = {}
    for zid, z in zones.items():
        for t in z.tiles_set:
            lookup[t] = zid
    return lookup


def passage_tiles(lookup: Mapping[Tile, int], passable: set[Tile]) -> set[Tile]:
    """Passable tiles that border a passable tile in a DIFFERENT zone -- the
    walkable seam between two zones."""
    passages: set[Tile] = set()
    for x, y in passable:
        zid = lookup.get((x, y), -1)
        if zid < 0:
            continue
        for dx, dy in NB8:
            nb = (x + dx, y + dy)
            if nb in passable and lookup.get(nb, -1) != zid:
                passages.add((x, y))
                break
    return passages
