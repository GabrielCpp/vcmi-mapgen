"""Standing one obelisk: the sprite of the ground it stands on, its door on an open tile."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import cast, final

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, MapState, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import DECOR, Purpose
from vcmi_mapgen.core.placement.guards import Fit
from vcmi_mapgen.core.placement.site import ZONE_FOOTING, ZoneSite, door_cells
from vcmi_mapgen.core.planning.finished import FinishedLevel
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.routes import Spot

OBELISK_SALT = 0x0BE1


def free_tiles(map_state: MapState, em: EffortMap) -> NDArray[np.bool_]:
    """Per tile, level by level in reading order, whether a hero may walk on it and it is land
    no object covers, trees aside, and no guard threatens."""
    levels, size = em.flat.levels, map_state.size
    land = np.array(
        [c.is_land for lv in levels for row in map_state.terrain[lv] for c in row], dtype=np.bool_
    )
    grid = em.flat.grid
    free = land & grid.open & np.equal(grid.guard, 0)
    for o in map_state.objs:
        if o.purpose in DECOR:
            continue
        for (x, y), _role in o.footprint.at(o.x, o.y):
            if 0 <= x < size and 0 <= y < size:
                free[em.flat.index(Spot(o.level, x, y))] = False
    return free


def tiles_by_level(free: NDArray[np.bool_], em: EffortMap) -> dict[int, set[Tile]]:
    """The ``free`` tiles of each level."""
    out: dict[int, set[Tile]] = {level: set() for level in em.flat.levels}
    for tile in cast(list[int], np.flatnonzero(free).tolist()):
        spot = em.flat.spot(tile)
        out[spot.level].add((spot.x, spot.y))
    return out


@final
@dataclass(frozen=True, slots=True)
class OpenDoorFooting:
    """The zone footing with every door of the body on ``doors`` and its approach on ``tiles``,
    and no door on ``kept``, which the sprite above the door may overhang."""

    doors: AbstractSet[Tile]
    tiles: AbstractSet[Tile]
    kept: AbstractSet[Tile]

    def admits(self, site: ZoneSite, ident: Identity, anchor: Tile) -> bool:
        return ZONE_FOOTING.admits(site, ident, anchor) and all(
            t in self.doors and t not in self.kept for t in door_cells(ident.footprint, anchor)
        )

    def fit(self, site: ZoneSite, ident: Identity, anchor: Tile) -> Fit | None:
        fit = ZONE_FOOTING.fit(site, ident, anchor)
        return fit if fit is not None and fit[2] in self.tiles else None


@final
@dataclass(slots=True)
class Stander:
    """Stands obelisks on ``levels``, each with its door on one of the level's ``tiles``.
    ``objs`` holds the obelisks in placement order."""

    catalog: Catalog
    levels: Mapping[int, FinishedLevel]
    tiles: Mapping[int, AbstractSet[Tile]]
    seed: int
    objs: list[PlacedObject] = field(default_factory=list)
    _sites: dict[tuple[int, int], ZoneSite] = field(default_factory=dict)

    def stand(self, spots: Sequence[Spot]) -> Spot | None:
        """Stand one obelisk with its door on one of ``spots``, at or beside the first with
        room, and return that door, None when none has room. It keeps off the ways to every
        other door, or off the last ways alone when the level is too crowded for that."""
        doors: dict[int, set[Tile]] = {}
        for s in spots:
            doors.setdefault(s.level, set()).add((s.x, s.y))
        for crowded in (False, True):
            for spot in spots:
                obj = self._at(spot, doors[spot.level], crowded=crowded)
                if obj is not None:
                    self.objs.append(obj)
                    x, y = door_cells(obj.footprint, (obj.x, obj.y))[0]
                    return Spot(spot.level, x, y)
        return None

    def _at(self, spot: Spot, doors: AbstractSet[Tile], *, crowded: bool) -> PlacedObject | None:
        fl = self.levels.get(spot.level)
        tile = (spot.x, spot.y)
        site = None if fl is None else self._site(fl, tile)
        if fl is None or site is None:
            return None
        terrain = self.catalog.terrain_name(fl.grid[spot.y][spot.x])
        pool = self.catalog.candidates(Purpose.OBELISK, terrain)
        if not pool:
            return None
        rng = random.Random(f"{self.seed}/{OBELISK_SALT}/{spot.level}/{spot.x}/{spot.y}")
        footing = OpenDoorFooting(doors, self.tiles[spot.level], fl.last if crowded else fl.kept)
        return site.place(Purpose.OBELISK, rng.choice(pool), [tile], footing, guard=0)

    def _site(self, fl: FinishedLevel, tile: Tile) -> ZoneSite | None:
        zid = fl.zone_of.get(tile)
        if zid is None or zid not in fl.zones:
            return None
        key = (fl.level, zid)
        if key not in self._sites:
            site = ZoneSite(self.catalog, zid, fl.zones[zid], fl.lf, self.seed ^ OBELISK_SALT)
            self._sites[key] = site
        return self._sites[key]

    def placed(self) -> list[PlacedObject]:
        """Every new object, the trees planted beside the obelisks included."""
        return [o for _k, s in sorted(self._sites.items()) for o in s.objs]

    def lifted(self) -> list[PlacedObject]:
        """The trees the obelisks took the place of."""
        return [o for _k, s in sorted(self._sites.items()) for o in s.lifted]
