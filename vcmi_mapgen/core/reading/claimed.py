"""The value each player claims first: per player, the gold-equivalent value of the rewards it
reaches within a horizon of hero-days with no other player sooner, against the best player's.

An object counts at its effort with its own guard, since the claimer must beat it. Two
players reaching an object on the same day both claim it."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState, PlacedObject
from vcmi_mapgen.core.placement.keeper import keeper_strength
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.effort import Effort, EffortMap, Reach, effort_map
from vcmi_mapgen.core.reading.ground import TownKey
from vcmi_mapgen.core.reading.homes import town_spots
from vcmi_mapgen.core.reading.promise import doors
from vcmi_mapgen.core.reading.routes import RouteMap, Spot, route_map
from vcmi_mapgen.core.reading.value import ValueTable, value_of

CLAIM_DAYS = (5, 10, 20, 40)


@dataclass(frozen=True, slots=True)
class Claim:
    """One reward: its value and, per player, the days to visit it, None when that player
    never reaches it."""

    value: int
    days: tuple[int | None, ...]


def claimed(claims: Sequence[Claim], within: int) -> tuple[int, ...]:
    """Per player, the value of the rewards it reaches within ``within`` days with no other
    player sooner."""
    players = max((len(c.days) for c in claims), default=0)
    out = [0] * players
    for c in claims:
        reached = [d for d in c.days if d is not None]
        if not reached:
            continue
        first = min(reached)
        if first > within:
            continue
        for i, d in enumerate(c.days):
            if d == first:
                out[i] += c.value
    return tuple(out)


def worst_share(claims: Sequence[Claim], within: int) -> float | None:
    """The worst player's claimed value over the best player's, None when nobody claims
    anything within ``within`` days."""
    per = claimed(claims, within)
    if not per or max(per) == 0:
        return None
    return min(per) / max(per)


def owner_maps(
    catalog: Catalog,
    state: MapState,
    owners: Mapping[TownKey, int],
    toll: Sequence[int],
    route: RouteMap | None = None,
) -> list[EffortMap]:
    """One effort map per player that owns a town, in player order, each from the visit tiles
    of every town it owns, over ``route`` or the route map of ``state``."""
    route = route if route is not None else route_map(catalog, state)
    homes = {
        p: [s for o in state.objs if owners.get((o.x, o.y, o.level)) == p for s in town_spots(o)]
        for p in sorted(set(owners.values()))
    }
    return [effort_map(route, spots, toll) for spots in homes.values() if spots]


def _kept(e: Effort, ladder: Ladder, own: float) -> int:
    if own <= 0:
        return e.total
    together = math.hypot(ladder.strength(e.guard), own)
    fought = ladder.toll[max(e.guard, ladder.level_of(together))]
    return e.days + max(fought, e.total - e.days)


def keeper_days(em: Reach, door: Spot, ladder: Ladder, own: float) -> int | None:
    """The days to visit the object at ``door`` with an own guard of strength ``own``, by the
    cheapest way in: its travel days plus the toll of the heavier of the guard on that way and
    the level the two guards make together, and never less than the wait that way asks."""
    return min((_kept(e, ladder, own) for e in em.ways(door)), default=None)


def seat_days(
    maps: Sequence[Reach], o: PlacedObject, ladder: Ladder, own: float
) -> tuple[int | None, ...]:
    """Per player of ``maps``, the days to visit ``o`` with an own guard of strength ``own``,
    None when that player reaches none of its doors."""
    days: list[int | None] = []
    for em in maps:
        found = [d for door in doors(o) if (d := keeper_days(em, door, ladder, own)) is not None]
        days.append(min(found) if found else None)
    return tuple(days)


def claims_of(
    catalog: Catalog, state: MapState, maps: Sequence[Reach], ladder: Ladder
) -> list[Claim]:
    """Each reward on ``state`` some player reaches, with its value and its days per player of
    ``maps``, its own guard and its keeper counted."""
    table = ValueTable.of(catalog)
    out: list[Claim] = []
    for o in state.objs:
        value = value_of(catalog, table, o)
        if value <= 0:
            continue
        days = seat_days(maps, o, ladder, keeper_strength(catalog, o))
        if any(d is not None for d in days):
            out.append(Claim(value, days))
    return out
