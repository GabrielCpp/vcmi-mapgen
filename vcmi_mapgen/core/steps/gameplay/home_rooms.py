"""The buildings a home kept room for, stood there before any other object takes the land."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.site import SPILL_FOOTING, SUPPLY_FOOTING, ZoneSite
from vcmi_mapgen.core.planning.rooms import HomeRoom
from vcmi_mapgen.core.steps.gameplay.allocate import Guarding

type HomeKey = tuple[int, Tile]
"""A home town by its level and its entrance."""

type HomeRooms = Mapping[HomeKey, tuple[ZoneSite, Sequence[HomeRoom]]]
"""The site of each home town and the rooms kept there."""


def _stand(site: ZoneSite, kept: HomeRoom, guarding: Guarding) -> PlacedObject | None:
    anchor = kept.room.anchor
    if anchor is None:
        return None
    site.lf.avoid = site.lf.avoid - kept.room.cells
    site.reserved -= kept.room.cells
    if kept.role == Purpose.OBELISK:
        return site.stand(Purpose.OBELISK, kept.ident, anchor, SPILL_FOOTING, 0)
    level = guarding(kept.role)
    guarded = site.stand(Purpose.MINE, kept.ident, anchor, SUPPLY_FOOTING, level)
    return guarded or site.stand(Purpose.MINE, kept.ident, anchor, SPILL_FOOTING, 0)


def waiting_walls(rooms: Iterable[HomeRoom]) -> frozenset[Tile]:
    """The tiles the buildings of ``rooms`` will block once they stand."""
    return frozenset[Tile]().union(*(r.room.blk for r in rooms))


def stand_home_rooms(homes: HomeRooms, guarding: Guarding) -> frozenset[tuple[HomeKey, str]]:
    """Stand each building of ``homes`` in its room, a mine behind a guard of ``guarding``, or
    behind none where a guard has no room or would part the home. No home gets its obelisk when
    one of them kept no room for it. Returns the home and role of each building that stands."""
    even = all(any(k.role == Purpose.OBELISK for k in kept) for _site, kept in homes.values())
    stood: set[tuple[HomeKey, str]] = set()
    for key, (site, kept) in sorted(homes.items(), key=lambda h: h[0]):
        rooms = [r for r in kept if even or r.role != Purpose.OBELISK]
        for n, room in enumerate(rooms):
            site.waiting = waiting_walls(rooms[n + 1 :])
            if _stand(site, room, guarding) is not None:
                stood.add((key, room.role))
    return frozenset(stood)
