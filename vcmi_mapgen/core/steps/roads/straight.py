"""Straight joins: a road that steps from one tile to the next by a corner alone shows as a row
of dots in the game, so the step lifts the decorations off a tile beside both and lays the
road on it. A road the layer laid across a decoration lifts it too."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import DECOR
from vcmi_mapgen.core.model.road import Road

STEPS = tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


@dataclass(frozen=True, slots=True)
class Straightened:
    """The roads with every join a lift could open laid along a side, the decorations
    lifted for it, and the walkable tiles once they are gone."""

    roads: dict[Tile, Road]
    lifted: tuple[PlacedObject, ...]
    walk: frozenset[Tile]


def _connected(roads: AbstractSet[Tile], u: Tile, v: Tile) -> bool:
    seen = {u}
    todo = deque([u])
    while todo:
        x, y = todo.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (x + dx, y + dy)
            if n == v:
                return True
            if n in roads and n not in seen:
                seen.add(n)
                todo.append(n)
    return False


def completes_square(roads: AbstractSet[Tile], t: Tile) -> bool:
    """Whether laying a road on ``t`` fills a 2x2 square with tiles already in ``roads``."""
    x, y = t
    return any(
        (x + dx, y) in roads and (x, y + dy) in roads and (x + dx, y + dy) in roads
        for dx in (-1, 1)
        for dy in (-1, 1)
    )


def corner_joins(roads: AbstractSet[Tile]) -> list[tuple[Tile, Tile]]:
    """Each two road tiles that touch by a corner alone, in tile order."""
    out: list[tuple[Tile, Tile]] = []
    for x, y in sorted(roads):
        for dy in (1, -1):
            v = (x + 1, y + dy)
            if v in roads and (x + 1, y) not in roads and (x, y + dy) not in roads:
                out.append(((x, y), v))
    return out


def _regions(walk: AbstractSet[Tile], zoc: AbstractSet[Tile]) -> dict[Tile, int]:
    label: dict[Tile, int] = {}
    for start in sorted(walk - zoc):
        if start in label:
            continue
        n = len(label)
        label[start] = n
        todo = deque([start])
        while todo:
            x, y = todo.popleft()
            for dx, dy in STEPS:
                t = (x + dx, y + dy)
                if t in walk and t not in zoc and t not in label:
                    label[t] = n
                    todo.append(t)
    return label


class _Ground:
    def __init__(
        self,
        walk: AbstractSet[Tile],
        zoc: AbstractSet[Tile],
        open_land: AbstractSet[Tile],
        objs: Sequence[PlacedObject],
    ) -> None:
        self.walk: set[Tile] = set(walk)
        self.zoc: AbstractSet[Tile] = zoc
        self.open_land: AbstractSet[Tile] = open_land
        self.region: dict[Tile, int] = _regions(walk, zoc)
        self.blockers: dict[Tile, list[PlacedObject]] = {}
        self.covered: dict[Tile, list[PlacedObject]] = {}
        for obj in objs:
            for t, role in obj.footprint.at(obj.x, obj.y):
                if role.blocks or role.interactive or obj.purpose in DECOR:
                    self.covered.setdefault(t, []).append(obj)
                if role.blocks:
                    self.blockers.setdefault(t, []).append(obj)

    def bare(self, t: Tile) -> bool:
        return t in self.walk and all(o.purpose in DECOR for o in self.covered.get(t, []))

    def opening(self, side: Tile) -> tuple[list[PlacedObject], set[Tile]] | None:
        """The decorations to lift so ``side`` turns walkable and the tiles that turn
        walkable with it, or None when anything but decorations or the sprite of another
        object covers it, it is no open land, or the opening would join two regions a guard
        or a wall keeps apart."""
        if side not in self.open_land or side in self.walk:
            return None
        covers = self.covered.get(side, [])
        if not covers or any(o.purpose not in DECOR for o in covers):
            return None
        gone = list({id(o): o for o in self.blockers.get(side, [])}.values())
        ids = {id(o) for o in gone}
        freed = {
            t
            for o in gone
            for t, role in o.footprint.at(o.x, o.y)
            if role.blocks
            and t in self.open_land
            and all(id(b) in ids for b in self.blockers.get(t, []))
        }
        if side not in freed:
            return None
        touched = {
            self.region[n]
            for x, y in freed
            for dx, dy in STEPS
            if (n := (x + dx, y + dy)) in self.region and n not in freed
        }
        if len(touched) > 1:
            return None
        return gone, freed

    def lift(self, gone: Sequence[PlacedObject], freed: AbstractSet[Tile]) -> None:
        ids = {id(o) for o in gone}
        for index in (self.blockers, self.covered):
            for t in {t for o in gone for t, _ in o.footprint.at(o.x, o.y)}:
                index[t] = [o for o in index.get(t, []) if id(o) not in ids]
        self.walk |= freed
        near = {
            self.region[n]
            for x, y in freed
            for dx, dy in STEPS
            if (n := (x + dx, y + dy)) in self.region
        }
        if near:
            region = min(near)
            for t in freed - set(self.zoc):
                self.region[t] = region


def liftable(
    walk: AbstractSet[Tile],
    zoc: AbstractSet[Tile],
    open_land: AbstractSet[Tile],
    objs: Sequence[PlacedObject],
) -> frozenset[Tile]:
    """The tiles off ``walk`` a road may cross by lifting the decorations on them: open land
    decorations alone cover, where the lift joins no two regions a guard or a wall keeps
    apart."""
    ground = _Ground(walk, zoc, open_land, objs)
    return frozenset(t for t in open_land - set(walk) if ground.opening(t) is not None)


def straighten(
    roads: Mapping[Tile, Road],
    walk: AbstractSet[Tile],
    zoc: AbstractSet[Tile],
    open_land: AbstractSet[Tile],
    objs: Sequence[PlacedObject],
) -> Straightened:
    """Lift the decorations off each road tile off ``walk`` that a lift opens, then lay each
    corner join of ``roads`` along a side. ``walk`` is the walkable land, ``zoc``
    the tiles beside a guard or inside a gate, ``open_land`` the land no gate blocks and
    ``objs`` the level's objects. Of the two tiles beside a join, the one whose decorations free the
    fewest tiles is lifted and joins the road. A join stays as it is when neither side holds
    decorations
    alone, or when freeing a side would open a way past a guard or between two places a
    wall keeps apart."""
    ground = _Ground(walk, zoc, open_land, objs)
    out = dict(roads)
    lifted: list[PlacedObject] = []
    for t in sorted(out.keys() - ground.walk):
        if (opened := ground.opening(t)) is not None:
            ground.lift(*opened)
            lifted.extend(opened[0])
    tried: set[tuple[Tile, Tile]] = set()
    while todo := [j for j in corner_joins(out.keys()) if j not in tried]:
        for u, v in todo:
            tried.add((u, v))
            if (u[0], v[1]) in out or (v[0], u[1]) in out:
                continue
            if _connected(out.keys(), u, v):
                continue
            sides = [s for s in ((v[0], u[1]), (u[0], v[1])) if not completes_square(out.keys(), s)]
            if not sides:
                continue
            open_side = next((s for s in sides if ground.bare(s)), None)
            if open_side is not None:
                out[open_side] = out[u]
                continue
            found = [(len(o[1]), s, o) for s in sides if (o := ground.opening(s)) is not None]
            if not found:
                continue
            _, side, (gone, freed) = min(found, key=lambda f: (f[0], f[1]))
            ground.lift(gone, freed)
            lifted.extend(gone)
            out[side] = out[u]
    return Straightened(out, tuple(lifted), frozenset(ground.walk))
