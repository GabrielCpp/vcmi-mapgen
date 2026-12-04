"""The hero account: the hero power each seat can have by a given day, read from the artifacts,
scrolls, boxes, places and seer huts of a map.

It prices through `power` and `Catalog.hero_gain`, and counts through `Income` and
`town_account`, so the plan and the report read alike. An artifact a seer hut asks for is not
counted, since the hut takes it. A hut pays on the later of the day its seat reaches the hut and
the day it reaches the artifact the hut asks for. A hut bound to a seat and a gift event pay
that seat alone, a gift on the day the seat reaches its tile."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Gift, MapState, PlacedObject, Prison, Quest, Reward, Scroll
from vcmi_mapgen.core.placement.keeper import keeper_strength, own_need
from vcmi_mapgen.core.placement.late import is_late
from vcmi_mapgen.core.placement.power import BIG, hero_power, power, price
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.core.reading.accounts import Income
from vcmi_mapgen.core.reading.claimed import keeper_days, seat_days
from vcmi_mapgen.core.reading.effort import Reach
from vcmi_mapgen.core.reading.routes import Spot

ARTIFACT = "from-artifact"
BOX = "from-box"
PLACE = "from-place"
HUT = "from-hut"
EVENT = "from-event"


def asked_artifacts(catalog: Catalog, state: MapState) -> dict[str, PlacedObject]:
    """The artifact object each seer hut of ``state`` asks for, by artifact name."""
    names = {o.payload.artifact for o in state.objs if isinstance(o.payload, Quest)}
    kinds = {i.kind: n for n in sorted(names) if (i := catalog.artifact(n)) is not None}
    return {kinds[o.kind]: o for o in state.objs if o.kind in kinds}


def days_of(
    catalog: Catalog, maps: Sequence[Reach], ladder: Ladder, o: PlacedObject
) -> tuple[int | None, ...]:
    return seat_days(maps, o, ladder, keeper_strength(catalog, o))


def hut_days(
    catalog: Catalog,
    maps: Sequence[Reach],
    ladder: Ladder,
    hut: PlacedObject,
    artifact: PlacedObject | None,
) -> tuple[int | None, ...]:
    """Per seat, the day its hero is paid by ``hut``: the later of its days to the hut and to
    ``artifact``, the one the hut asks for, None for a seat that reaches neither or that a
    bound hut does not serve."""
    days = days_of(catalog, maps, ladder, hut)
    if artifact is not None:
        found = days_of(catalog, maps, ladder, artifact)
        days = tuple(
            None if h is None or a is None else max(h, a) for h, a in zip(days, found, strict=True)
        )
    quest = hut.payload
    if isinstance(quest, Quest) and quest.seat is not None:
        days = only_seat(days, quest.seat)
    return days


def payer_days(
    catalog: Catalog,
    maps: Sequence[Reach],
    ladder: Ladder,
    o: PlacedObject,
    asked: dict[str, PlacedObject],
) -> tuple[int | None, ...]:
    """Per seat, the day its hero is paid by ``o``: a seer hut's `hut_days`, a gift's day for its
    seat alone, any other object's days to reach it."""
    payload = o.payload
    if isinstance(payload, Quest):
        return hut_days(catalog, maps, ladder, o, asked.get(payload.artifact))
    days = days_of(catalog, maps, ladder, o)
    return only_seat(days, payload.seat) if isinstance(payload, Gift) else days


def only_seat(days: tuple[int | None, ...], seat: int) -> tuple[int | None, ...]:
    return tuple(d if i == seat else None for i, d in enumerate(days))


def is_bound(payload: object) -> bool:
    return isinstance(payload, Quest | Gift) and payload.seat is not None


def _income(catalog: Catalog, o: PlacedObject, taken: set[int]) -> tuple[int, str] | None:
    payload = o.payload
    if isinstance(payload, Quest):
        return hero_power(catalog, payload.reward), HUT
    if isinstance(payload, Gift):
        return hero_power(catalog, payload.reward), EVENT
    if isinstance(payload, Reward):
        return hero_power(catalog, payload), BOX
    if isinstance(payload, Prison):
        return power(catalog, o.kind, payload), PLACE
    if (gain := catalog.hero_gain(o.kind)) > 0:
        return gain, PLACE
    if catalog.artifact_tier(o.kind) is not None or isinstance(payload, Scroll):
        return (0 if id(o) in taken else power(catalog, o.kind, payload)), ARTIFACT
    return None


def hero_incomes(
    catalog: Catalog,
    state: MapState,
    maps: Sequence[Reach],
    ladder: Ladder,
    with_bound: bool = True,
) -> list[Income]:
    """One income per artifact, scroll, box, place and seer hut some seat of ``maps`` reaches,
    each of the hero power it gives. A hut bound to a seat and a gift are left out when
    ``with_bound`` is False."""
    asked = asked_artifacts(catalog, state)
    taken = {id(o) for o in asked.values()}
    out: list[Income] = []
    for o in state.objs:
        if is_bound(o.payload) and not with_bound:
            continue
        found = _income(catalog, o, taken)
        if found is None or found[0] <= 0:
            continue
        days = payer_days(catalog, maps, ladder, o, asked)
        if any(d is not None for d in days):
            out.append(Income(found[0], 0, days, found[1]))
    return out


def held_incomes(
    catalog: Catalog, held: Iterable[HeldPrize], maps: Sequence[Reach], ladder: Ladder
) -> list[Income]:
    """One income per prize slot a place holds back for the set dealer, priced as the artifact
    it would have put there and guarded by what that artifact's own guard will be: the slot's
    front guard and the own guard the price leaves short. A slot of no worth and a late prize,
    which no seat may hold by day 40, are left out, and so is a slot no seat reaches."""
    out: list[Income] = []
    for slot in held:
        worth = power(catalog, slot.fallback.kind, None)
        if worth <= 0 or is_late(catalog, slot.fallback.kind, None):
            continue
        need = own_need(price(worth), slot.front, worth >= BIG)
        spot = Spot(slot.level, slot.tile[0], slot.tile[1])
        days = tuple(keeper_days(em, spot, ladder, need) for em in maps)
        if any(d is not None for d in days):
            out.append(Income(worth, 0, days, ARTIFACT))
    return out


def major_first(
    catalog: Catalog, state: MapState, maps: Sequence[Reach], ladder: Ladder, day: int
) -> tuple[int, ...]:
    """Per seat, the major-class artifacts it reaches first by ``day``, a tie counting for every
    seat that ties. An artifact a seer hut asks for is not counted."""
    taken = {id(o) for o in asked_artifacts(catalog, state).values()}
    out = [0] * len(maps)
    for o in state.objs:
        if catalog.artifact_tier(o.kind) != "major" or id(o) in taken:
            continue
        days = days_of(catalog, maps, ladder, o)
        reached = [d for d in days if d is not None]
        if reached and min(reached) <= day:
            for seat, d in enumerate(days):
                out[seat] += int(d == min(reached))
    return tuple(out)
