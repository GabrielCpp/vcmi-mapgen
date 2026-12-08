"""The army pay of the seats: creature boxes, banks whose reward is creatures and one stack that
joins, each on the land its seat reaches first."""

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

type Piece = Reward | Joiner | Identity

BOX = "box"
JOINER = "joiner"
BANK = "bank"


@dataclass(frozen=True, slots=True)
class ArmyDecision:
    """One box, bank or joining stack stood for a seat: its level and tile, the creature and count
    it holds, the strength of that, the strength of the guard on it and which of the three it is.
    A bank names its kind as its creature and holds a count of 0."""

    level: int
    seat: int
    tile: Tile
    creature: str
    count: int
    strength: int
    keeper: int
    carrier: str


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


def _stand(site: _Site, land: SeatLand, made: SeatArmy, piece: Piece) -> ArmyDecision | None:
    """Stand one object for ``piece`` on the first free tile of a zone the seat is first on,
    zones and tiles in an order drawn by the site's rng. A bank keeps its own guard."""
    rng, catalog = site.rng, site.catalog
    zones = [z for z in land.records if mostly(site.plan, land.level, z, site.seat)]
    rng.shuffle(zones)
    for zr in zones:
        ident = _identity(catalog, zr, rng, piece)
        if ident is None:
            continue
        tiles = sorted(t for t in zr.reach - land.cover.claims if _holds(site, land, t))
        rng.shuffle(tiles)
        keepers = Keepers(site.context.stacks) if isinstance(piece, Reward) else None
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
        spec = _spec(ident, piece)
        for t in tiles:
            if place_one(target, spec, t[0], t[1]):
                made.objs[-1].level = land.level
                return _decision(catalog, site.seat, land.level, made.objs[-1])
    return None


def _holds(site: _Site, land: SeatLand, tile: Tile) -> bool:
    return site.plan.seat_at(land.level, tile[0], tile[1]) == site.seat


def _identity(
    catalog: Catalog, zr: ZoneRecord, rng: random.Random, piece: Piece
) -> Identity | None:
    match piece:
        case Identity():
            return piece
        case Joiner(creature=creature):
            return catalog.monster(creature)
        case Reward():
            pool = _boxes(catalog, zr)
            return rng.choice(pool) if pool else None


def _spec(ident: Identity, piece: Piece) -> PlaceSpec:
    if isinstance(piece, Identity):
        return PlaceSpec(Purpose.BANK, None, ident=ident)
    return PlaceSpec(Purpose.REWARD_PICKUP, None, ident=ident, payload=piece)


def _worth(catalog: Catalog, piece: Piece) -> int:
    if isinstance(piece, Identity):
        return catalog.bank_army(piece.kind)
    return power(catalog, "", piece)


def _decision(catalog: Catalog, seat: int, level: int, obj: PlacedObject) -> ArmyDecision:
    payload = obj.payload
    keeper = round(keeper_strength(catalog, obj))
    tile = (obj.x, obj.y)
    match payload:
        case Joiner(creature=creature, count=count):
            strength = power(catalog, obj.kind, payload)
            return ArmyDecision(level, seat, tile, creature, count, strength, keeper, JOINER)
        case Reward(creatures=((creature, count), *_)):
            strength = power(catalog, obj.kind, payload)
            return ArmyDecision(level, seat, tile, creature, count, strength, keeper, BOX)
        case _:
            strength = catalog.bank_army(obj.kind)
            return ArmyDecision(level, seat, tile, obj.kind, 0, strength, keeper, BANK)


def place_seat_army(
    catalog: Catalog,
    plan: SeatPlan,
    lands: Sequence[SeatLand],
    context: SeatContext,
    seed: int,
) -> SeatArmy:
    """For each seat the plan owes army strength, in seat order, the boxes, banks and the stack
    that joins that `army_pay` makes of it, each on a tile the plan says the seat reaches first. A
    box takes the guard `Keepers` sets on it. The zones that serve the seat are those where it is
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
        pieces: list[Piece] = [*pay.banks, *pay.boxes]
        if pay.joiner is not None:
            pieces.append(pay.joiner)
        for piece in pieces:
            stood = next((d for land in order if (d := _stand(site, land, made, piece))), None)
            if stood is None:
                made.short[seat] = made.short.get(seat, 0) + _worth(catalog, piece)
            else:
                made.decisions.append(stood)
    return made
