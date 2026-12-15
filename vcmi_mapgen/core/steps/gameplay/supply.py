"""Each town's own sawmill and ore pit, stood whatever already stands near it: per town and
supply resource, the first mine variant that fits on a site of the town's level with its
entrance within NEAR tiles of the town's, the town's own territory first, then its nearest
sites, a snug spot before any other."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import product

from vcmi_mapgen.core.model import Identity, PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.guards import Fit
from vcmi_mapgen.core.placement.site import (
    SUPPLY_FOOTING,
    Footing,
    SnugFooting,
    ZoneSite,
    door_cells,
)
from vcmi_mapgen.core.reading.families import mine_family
from vcmi_mapgen.core.reading.supply import NEAR, SUPPLY, apart, entrance
from vcmi_mapgen.core.steps.gameplay.allocate import Guarding, Variants, promised_guard
from vcmi_mapgen.core.steps.gameplay.home_rooms import HomeKey

type Lands = Mapping[tuple[int, int], int]
"""The territory of each zone, by its level and id."""

type Supply = Callable[[Sequence[PlacedObject]], list[tuple[str, PlacedObject]]]


@dataclass(frozen=True, slots=True)
class HomeLands:
    """The territory of each zone and the mines that stand already, by their town and
    resource."""

    lands: Lands = field(default_factory=dict[tuple[int, int], int])
    stood: frozenset[tuple[HomeKey, str]] = frozenset()


NO_LANDS = HomeLands()


@dataclass(frozen=True, slots=True)
class NearFooting:
    """The supply footing, trying only the anchors whose entrances lie within NEAR tiles of
    ``door``."""

    inner: Footing
    door: Tile

    def admits(self, site: ZoneSite, ident: Identity, anchor: Tile) -> bool:
        cells = door_cells(ident.footprint, anchor) or [anchor]
        near = all(apart(c, self.door) <= NEAR for c in cells)
        return near and self.inner.admits(site, ident, anchor)

    def fit(self, site: ZoneSite, ident: Identity, anchor: Tile) -> Fit | None:
        return self.inner.fit(site, ident, anchor)


def supply_spots(
    sites: Sequence[ZoneSite], town: PlacedObject
) -> list[tuple[ZoneSite, list[Tile]]]:
    """The sites on the town's level with tiles within NEAR of its entrance, nearest first,
    each with those tiles nearest first."""
    door = entrance(town)
    found: list[tuple[int, int, ZoneSite, list[Tile]]] = []
    for site in sites:
        if site.lf.level != town.level:
            continue
        near = sorted((d, t) for t in site.ts if (d := apart(t, door)) <= NEAR)
        if near:
            found.append((near[0][0], site.zid, site, [t for _d, t in near]))
    return [(site, tiles) for _d, _zid, site, tiles in sorted(found, key=lambda f: f[:2])]


def _stand(
    grounds: Sequence[Sequence[tuple[ZoneSite, list[Tile]]]],
    variants: Variants,
    footing: Footing,
    res: str,
    guarding: Guarding,
) -> PlacedObject | None:
    for spots, pass_footing in product(grounds, (SnugFooting(footing), footing)):
        for site, tiles in spots:
            for ident in variants(site, res):
                obj = site.place(Purpose.MINE, ident, tiles, pass_footing, guarding(res))
                if obj is not None:
                    return obj
    return None


def home_first(
    spots: Sequence[tuple[ZoneSite, list[Tile]]], town: PlacedObject, lands: Lands
) -> tuple[list[tuple[ZoneSite, list[Tile]]], list[tuple[ZoneSite, list[Tile]]]]:
    """``spots`` in the territory ``town`` stands in, which no door guard parts from it, then
    the others."""
    door = entrance(town)
    home = next((lands.get((s.lf.level, s.zid)) for s, _ in spots if door in s.ts), None)
    own = [s for s in spots if lands.get((s[0].lf.level, s[0].zid)) == home]
    return own, [s for s in spots if s not in own]


def stand_pairs(
    sites: Sequence[ZoneSite],
    variants: Variants,
    towns: Sequence[PlacedObject],
    guarding: Guarding = promised_guard,
    homes: HomeLands = NO_LANDS,
) -> list[tuple[str, PlacedObject]]:
    """One sawmill and one ore pit per town of ``towns``, in level then tile order, each
    with its family, each guarded by ``guarding``, past those ``homes`` names as standing. A
    spot on the town's own territory, snug or not, goes before any spot past a door. A town
    whose surroundings take no mine of a resource goes without."""
    stood: list[tuple[str, PlacedObject]] = []
    for town in sorted(towns, key=lambda t: (t.level, t.x, t.y)):
        spots = supply_spots(sites, town)
        footing = NearFooting(SUPPLY_FOOTING, entrance(town))
        for res in SUPPLY:
            if ((town.level, entrance(town)), res) in homes.stood:
                continue
            obj = _stand(home_first(spots, town, homes.lands), variants, footing, res, guarding)
            if obj is not None:
                stood.append((mine_family(res), obj))
    return stood
