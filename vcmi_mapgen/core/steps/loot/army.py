"""The army pay of the seats: creature boxes and one stack that joins, each on the land its seat
reaches first."""

import random
from collections.abc import Sequence
from dataclasses import dataclass, field

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.model import Identity, Joiner, PlacedObject, Reward, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.keeper import Keepers, keeper_strength
from vcmi_mapgen.core.placement.place import PlaceSpec, PlaceTarget, place_one
from vcmi_mapgen.core.placement.power import power
from vcmi_mapgen.core.placement.rewards import army_pay
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.steps.loot.lands import SeatContext, SeatLand, mostly


@dataclass(frozen=True, slots=True)
class ArmyDecision:
    """One box or joining stack stood for a seat: its level and tile, the creature and count it
    holds, the strength of that and the strength of the guard on it."""

    level: int
    seat: int
    tile: Tile
    creature: str
    count: int
    strength: int
    keeper: int
    joins: bool


@dataclass(slots=True)
class SeatArmy:
    """What `place_seat_army` made: the objects, one decision per object and, per seat, the
    strength it was owed and no tile took."""

    objs: list[PlacedObject] = field(default_factory=list)
    decisions: list[ArmyDecision] = field(default_factory=list)
    short: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Site:
    catalog: Catalog
    plan: SeatPlan
    context: SeatContext
    seat: int
    rng: random.Random


def _boxes(catalog: Catalog, zr: ZoneRecord) -> list[Identity]:
    boxes = catalog.types_with(Trait.REWARD_BOX)
    return sorted(
        (i for i in catalog.candidates(Purpose.REWARD_PICKUP, zr.terrain) if i.type in boxes),
        key=lambda i: i.kind,
    )


def _stand(
    site: _Site, land: SeatLand, made: SeatArmy, payload: Reward | Joiner
) -> ArmyDecision | None:
    """Stand one object with ``payload`` on the first free tile of a zone the seat is first on,
    zones and tiles in an order drawn by the site's rng."""
    rng, catalog = site.rng, site.catalog
    zones = [z for z in land.records if mostly(site.plan, land.level, z, site.seat)]
    rng.shuffle(zones)
    for zr in zones:
        ident = _identity(catalog, zr, rng, payload)
        if ident is None:
            continue
        tiles = sorted(t for t in zr.reach - land.cover.claims if _holds(site, land, t))
        rng.shuffle(tiles)
        keepers = Keepers(site.context.stacks) if isinstance(payload, Reward) else None
        target = PlaceTarget(
            catalog,
            made.objs,
            land.cover,
            zr.reach,
            rng,
            site.context.gameplay[zr.terrain],
            bounds=site.context.bounds,
            keepers=keepers,
            ground=land.ground,
        )
        spec = PlaceSpec(Purpose.REWARD_PICKUP, None, ident=ident, payload=payload)
        for t in tiles:
            if place_one(target, spec, t[0], t[1]):
                made.objs[-1].level = land.level
                return _decision(catalog, site.seat, land.level, made.objs[-1])
    return None


def _holds(site: _Site, land: SeatLand, tile: Tile) -> bool:
    return site.plan.seat_at(land.level, tile[0], tile[1]) == site.seat


def _identity(
    catalog: Catalog, zr: ZoneRecord, rng: random.Random, payload: Reward | Joiner
) -> Identity | None:
    if isinstance(payload, Joiner):
        return catalog.monster(payload.creature)
    pool = _boxes(catalog, zr)
    return rng.choice(pool) if pool else None


def _decision(catalog: Catalog, seat: int, level: int, obj: PlacedObject) -> ArmyDecision:
    payload = obj.payload
    if isinstance(payload, Joiner):
        creature, count = payload.creature, payload.count
    else:
        assert isinstance(payload, Reward)
        creature, count = payload.creatures[0]
    return ArmyDecision(
        level,
        seat,
        (obj.x, obj.y),
        creature,
        count,
        power(catalog, obj.kind, payload),
        round(keeper_strength(catalog, obj)),
        isinstance(payload, Joiner),
    )


def place_seat_army(
    catalog: Catalog,
    plan: SeatPlan,
    lands: Sequence[SeatLand],
    context: SeatContext,
    seed: int,
) -> SeatArmy:
    """For each seat the plan owes army strength, in seat order, the boxes and the stack that
    joins that `army_pay` makes of it, each on a tile the plan says the seat reaches first. A box
    takes the guard `Keepers` sets on it. The zones that serve the seat are those where it is
    first on at least half of the passable tiles, taken level by level in an order drawn from the
    seed and the seat. A seat's ``short`` is the strength of what found no tile."""
    made = SeatArmy()
    for seat, owed in enumerate(plan.army_owed):
        if owed <= 0:
            continue
        rng = random.Random(seed ^ 0xA7B3 ^ seat)
        pay = army_pay(catalog, rng, owed)
        site = _Site(catalog, plan, context, seat, rng)
        order = [
            land for land in lands if any(mostly(plan, land.level, z, seat) for z in land.records)
        ]
        rng.shuffle(order)
        payloads: list[Reward | Joiner] = [*pay.boxes]
        if pay.joiner is not None:
            payloads.append(pay.joiner)
        for payload in payloads:
            stood = next((d for land in order if (d := _stand(site, land, made, payload))), None)
            if stood is None:
                made.short[seat] = made.short.get(seat, 0) + power(catalog, "", payload)
            else:
                made.decisions.append(stood)
    return made
