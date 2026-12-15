"""The room a home keeps before any tree grows, for its town and for its own sawmill, ore pit
and obelisk."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.components import components, cut_off
from vcmi_mapgen.core.grid.geometry import edge_dist
from vcmi_mapgen.core.grid.reach import HERO_STEPS
from vcmi_mapgen.core.model import Identity, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.footprint import footprint_cells
from vcmi_mapgen.core.placement.ground import Ground, stands
from vcmi_mapgen.core.placement.guards import inflate_gap
from vcmi_mapgen.core.placement.site import door_cells, mend, path_to_web, walk_on_only
from vcmi_mapgen.core.reading.supply import NEAR, SUPPLY, apart

NO_TILES: frozenset[Tile] = frozenset()

type Pools = Mapping[str, Sequence[Identity]]
"""The drawings of each building, by its role, in the order they take their room."""


@dataclass(frozen=True, slots=True)
class Room:
    """The tiles one building takes: every cell with its approach, the cells and front no tree
    covers, the blocking cells, the walk from its approach to the web, and its anchor."""

    cells: frozenset[Tile]
    clear: frozenset[Tile]
    blk: frozenset[Tile]
    path: tuple[Tile, ...]
    anchor: Tile | None


NO_ROOM = Room(NO_TILES, NO_TILES, NO_TILES, (), None)


@dataclass(frozen=True, slots=True)
class HomeRoom:
    """The room kept for the building of ``role`` drawn as ``ident``."""

    role: str
    ident: Identity
    room: Room


@dataclass(frozen=True, slots=True)
class HomeLand:
    """A home zone before its buildings: its tiles, its web, the ``off`` tiles no building
    touches, the ``bands`` in front of its doors, which a building takes only when it fits
    nowhere else, the ``border`` strip a building may wall but not open, the ``walls`` already
    standing, the entrance of its town, and the terrain of its level."""

    ts: frozenset[Tile]
    prot: frozenset[Tile]
    off: frozenset[Tile]
    bands: frozenset[Tile]
    border: frozenset[Tile]
    walls: frozenset[Tile]
    door: Tile
    ground: Ground

    @property
    def open(self) -> frozenset[Tile]:
        """The tiles a hero walks, the border aside, where a wall may close."""
        return (self.ts - self.border | self.prot) - self.walls

    def without(self, blk: Iterable[Tile]) -> frozenset[Tile] | None:
        """The web led round ``blk``, or None when no walk rejoins what ``blk`` cuts."""
        cut = frozenset(blk)
        if not cut & self.prot:
            return self.prot
        web = mend(self.prot, cut, self.open - cut)
        parted = _pieces(web) > _pieces(self.prot)
        return None if parted else frozenset(web)

    def keep(self, room: Room) -> HomeLand:
        """The land once ``room`` is kept, the web led round its walls and joined to its
        front."""
        off = set(self.off)
        inflate_gap(off, room.clear)
        web = self.without(room.blk) or self.prot
        return replace(
            self,
            prot=web | frozenset(room.path),
            off=frozenset(off),
            walls=self.walls | room.blk,
        )


def _pieces(tiles: AbstractSet[Tile]) -> int:
    return len(set(components(tiles, HERO_STEPS).values()))


def _front(ident: Identity, approach: Tile) -> list[Tile]:
    x, y = approach
    return [(x, y + k) for k in range(3 if walk_on_only(ident.footprint) else 2)]


def _room_at(land: HomeLand, ident: Identity, anchor: Tile) -> Room | None:
    allc, blk, approach = footprint_cells(ident.footprint, *anchor)
    if approach is None:
        return None
    doors = door_cells(ident.footprint, anchor) or [anchor]
    if any(apart(c, land.door) > NEAR for c in doors):
        return None
    front = _front(ident, approach)
    side = len(land.ground)
    held = frozenset([*allc, *front])
    if any(not (0 <= x < side and 0 <= y < side) for x, y in held):
        return None
    if (held - frozenset(blk)) & land.border:
        return None
    if held & land.off or not held <= land.ts or frozenset(front) & frozenset(blk):
        return None
    if cut_off(land.open - frozenset(blk)) > cut_off(land.open):
        return None
    path = path_to_web(front[-1], land.prot - frozenset(blk), land.open - frozenset(blk))
    if not path or land.without(blk) is None:
        return None
    return Room(held, held, frozenset(blk), (*front, *path), anchor)


def _anchors(land: HomeLand) -> Iterator[Tile]:
    depth = edge_dist(land.ts)
    yield from sorted(land.ts, key=lambda t: (depth[t], apart(t, land.door), t))


def home_pools(catalog: Catalog, terrain: str) -> Pools:
    """The drawings of each building a home on ``terrain`` keeps room for, by its role."""
    mines = catalog.mines_by_resource(terrain)
    return {
        **{res: mines.get(res, []) for res in SUPPLY},
        Purpose.OBELISK: catalog.candidates(Purpose.OBELISK, terrain),
    }


def home_rooms(
    catalog: Catalog, land: HomeLand, pools: Pools
) -> tuple[tuple[HomeRoom, ...], frozenset[Tile]]:
    """A room for one building of each role of ``pools`` within NEAR tiles of the town's
    entrance, the one nearest the edge of the land first, where its back rests on the border
    trees, and the web led round them. A role that finds no room is left out."""
    found: list[HomeRoom] = []
    for role, idents in pools.items():
        room = _first_room(catalog, land, role, idents)
        if room is not None:
            found.append(room)
            land = land.keep(room.room)
    return tuple(found), land.prot


def _first_room(
    catalog: Catalog, land: HomeLand, role: str, idents: Sequence[Identity]
) -> HomeRoom | None:
    anchors = list(_anchors(land))
    for ground in (replace(land, off=land.off | land.bands), land):
        for ident in idents:
            for anchor in anchors:
                room = _room_at(ground, ident, anchor)
                if room is not None and stands(catalog, ident, anchor, land.ground):
                    return HomeRoom(role, ident, room)
    return None
