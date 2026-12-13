"""One level once its gameplay objects stand: the zones as a later step may still build on them,
with the approaches and the rules every new body keeps."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from vcmi_mapgen.core.grid.components import components
from vcmi_mapgen.core.grid.reach import HERO_STEPS
from vcmi_mapgen.core.model import MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement.keep_out import KeepOutRule
from vcmi_mapgen.core.placement.site import LevelField, PlacedZone, SiteZone
from vcmi_mapgen.core.placement.ways import kept_rules
from vcmi_mapgen.core.planning.zone_plan import PlanLevel
from vcmi_mapgen.core.priors.gameplay import GameplayStats

LAST_WAYS = 2


@dataclass(frozen=True, slots=True)
class Kept:
    """The tiles of one level no new body may close: the ways promised to the players and the
    loot zones earlier steps claimed."""

    ways: AbstractSet[Tile]
    claims: frozenset[Tile]


@dataclass(frozen=True, slots=True)
class FinishedLevel:
    """What a level offers once its gameplay objects stand: its terrain grid, its objects, the
    zone of each tile, what each zone brings to placement, the level field the sites share and
    the approaches every new body keeps off. ``last`` holds the approaches of the doors with
    ``LAST_WAYS`` or fewer, which a body on a crowded level still keeps off."""

    level: int
    grid: Sequence[Sequence[int]]
    objs: Sequence[PlacedObject]
    zone_of: Mapping[Tile, int]
    zones: Mapping[int, SiteZone]
    lf: LevelField
    kept: frozenset[Tile]
    last: frozenset[Tile] = frozenset()


def door_ways(
    objs: Sequence[PlacedObject], unwalkable: AbstractSet[Tile], size: int
) -> list[frozenset[Tile]]:
    """For the door of every object with a purpose, the walkable tiles on the map beside it.
    Guards have none: a hero fights a guard on its own tile."""
    out: list[frozenset[Tile]] = []
    for o in objs:
        if not o.purpose or o.purpose in (
            Purpose.DECORATION,
            Purpose.TERRAIN_MODIFIER,
            Purpose.GUARD,
        ):
            continue
        out += [
            frozenset(
                t
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                if 0 <= (t := (x + dx, y + dy))[0] < size
                and 0 <= t[1] < size
                and t not in unwalkable
            )
            for (x, y), role in o.footprint.at(o.x, o.y)
            if role.interactive
        ]
    return out


def approaches(ways: Iterable[AbstractSet[Tile]]) -> frozenset[Tile]:
    """Every tile of ``ways``, the ways to each door."""
    return frozenset(t for way in ways for t in way)


def last_approaches(ways: Iterable[AbstractSet[Tile]]) -> frozenset[Tile]:
    """The tiles of ``ways`` beside a door with ``LAST_WAYS`` of them or fewer."""
    return approaches(way for way in ways if len(way) <= LAST_WAYS)


def landings(
    passable: AbstractSet[Tile],
    prot: AbstractSet[Tile],
    grid: Sequence[Sequence[int]],
    unwalkable: AbstractSet[Tile],
) -> frozenset[Tile]:
    """The tiles where a hero steps onto each part of a zone's walkable land that the zone's
    web never reaches: the tiles beside water, or beside walkable land of another zone."""
    size = len(grid)
    comp = components(set(passable), HERO_STEPS)
    webbed = {comp[t] for t in prot if t in comp}
    out: set[Tile] = set()
    for t in passable:
        if comp[t] in webbed:
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (t[0] + dx, t[1] + dy)
                if n in passable or not (0 <= n[0] < size and 0 <= n[1] < size):
                    continue
                if grid[n[1]][n[0]] == Terrain.WATER or n not in unwalkable:
                    out.add(t)
    return frozenset(out)


def finished_level(
    map_state: MapState,
    plan: tuple[int, PlanLevel],
    placed: Mapping[int, PlacedZone],
    stats: GameplayStats,
    keep: Kept,
) -> FinishedLevel:
    """The level ``plan`` names as ``map_state`` holds it now. ``placed`` is each zone after
    the gameplay step, and a zone it lacks takes no new body."""
    level, planned = plan
    grid = map_state.terrain[level]
    objs = [o for o in map_state.objs if o.level == level]
    rules = (*kept_rules(map_state, level, keep.ways), KeepOutRule(keep.claims))
    lf = LevelField.build(level, grid, objs, rules=rules)
    zones: dict[int, SiteZone] = {}
    for zid, zone in planned.zones.items():
        pz = placed.get(zid)
        if pz is None:
            continue
        passable = pz.passable - lf.unwalkable
        zones[zid] = SiteZone(
            zone.terrain,
            stats[zone.terrain],
            zone.ts,
            zone.ent_bands,
            pz.prot | landings(passable, pz.prot, grid, lf.unwalkable),
            pz.open_set - lf.occupied,
            passable,
        )
    zone_of = {t: zid for zid, z in planned.zones.items() for t in z.ts}
    ways = door_ways(objs, lf.unwalkable, len(grid))
    return FinishedLevel(
        level, grid, objs, zone_of, zones, lf, approaches(ways), last_approaches(ways)
    )
