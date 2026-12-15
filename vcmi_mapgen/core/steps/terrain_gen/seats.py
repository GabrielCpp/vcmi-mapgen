"""Which level each seat is at home on, planned before any place is drawn, and the homes of
the seats that live underground."""

from __future__ import annotations

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.priors.places import PlaceStats
from vcmi_mapgen.core.priors.territories import TerritoryStats
from vcmi_mapgen.core.reading.places import PlaceRole
from vcmi_mapgen.core.steps.terrain_gen.homes import (
    CORE_SIDE,
    home_size,
    plan_homes,
    room_tiles,
)
from vcmi_mapgen.core.steps.terrain_gen.layout import Land
from vcmi_mapgen.core.steps.terrain_gen.model import FrontDraw, TerrainOptions, TerritoryFront
from vcmi_mapgen.core.steps.terrain_gen.place_draws import HOME_FLOOR
from vcmi_mapgen.core.steps.terrain_gen.place_map import label_adjacency
from vcmi_mapgen.core.steps.terrain_gen.result import LevelPlaces, PlannedPlace
from vcmi_mapgen.core.steps.terrain_gen.shapes import grow_around

SURFACE_HOMES = 3
"""A seat has room on the surface when its share of the land holds this many homes."""

CAVE_HOMES = 2
"""A seat has room underground when its share of the cave holds this many homes."""


@dataclass(frozen=True, slots=True)
class SeatLevels:
    """The seats at home on the surface and those at home underground, each in seat order."""

    above: tuple[int, ...]
    below: tuple[int, ...] = ()


def seat_levels(players: int, land: int, cave: int, rng: random.Random) -> SeatLevels:
    """The level each of ``players`` seats is at home on. Every seat starts on the ``land``
    tiles of the surface. A random one moves to the ``cave`` tiles of the largest underground
    place while a seat's share of the surface is under ``SURFACE_HOMES`` homes and the move
    gives it a larger share, of ``CAVE_HOMES`` homes at least."""
    above = list(range(players))
    below: list[int] = []
    while len(above) > 1 and land / len(above) < SURFACE_HOMES * HOME_FLOOR:
        share = cave / (len(below) + 1)
        if share < max(CAVE_HOMES * HOME_FLOOR, land / len(above)):
            break
        below.append(above.pop(rng.randrange(len(above))))
    return SeatLevels(tuple(above), tuple(sorted(below)))


def largest_place(plan: LevelPlaces) -> tuple[int, int]:
    """The place of ``plan`` with the most tiles, the lowest id on a tie, and its tiles."""
    sizes = dict.fromkeys(plan.places, 0)
    for row in plan.label:
        for z in row:
            if z >= 0:
                sizes[z] += 1
    best = min(sizes, key=lambda z: (-sizes[z], z), default=-1)
    return best, sizes.get(best, 0)


def house_below(
    plan: LevelPlaces, seats: Sequence[int], target_gap: float, rng: random.Random
) -> tuple[LevelPlaces, frozenset[Tile]]:
    """``plan`` with one home per seat of ``seats`` cut out of its largest place, each owned by
    its seat and grown around its town room, the rest of that place around them, with
    the land around each town point that must stay in its home."""
    if not seats:
        return plan, frozenset()
    host, tiles = largest_place(plan)
    cave = [[z == host for z in row] for row in plan.label]
    points = plan_homes(cave, len(seats), target_gap, rng)
    share = tiles / len(seats)
    homes = [(p, home_size(tiles, tiles, share)) for p in points]
    layout = grow_around(cave, homes, [tiles], rng)
    first = len(plan.places)
    ids = [host, *range(first, first + layout.places - 1)]
    label = [
        [ids[n] if n >= 0 else z for z, n in zip(*rows, strict=True)]
        for rows in zip(plan.label, layout.label, strict=True)
    ]
    ground = plan.places[host].dominant
    places = dict(plan.places)
    for n, z in enumerate(ids):
        home = n < len(points)
        role = PlaceRole.HOME if home else PlaceRole.MIDDLE
        places[z] = PlannedPlace(role, seats[n] if home else None, ground)
    core = frozenset(t for p in points for t in room_tiles(p, CORE_SIDE))
    return replace(plan, label=label, places=places, adjacency=label_adjacency(label)), core


def without_homes(plan: LevelPlaces) -> list[list[int]]:
    """The place label of ``plan`` with the tiles of its homes on no place."""
    homes: Collection[int] = {z for z, p in plan.places.items() if p.owner is not None}
    return [[-1 if z in homes else z for z in row] for row in plan.label]


@dataclass(frozen=True, slots=True)
class SeatedFront:
    """Another front's draw for the ``seats`` at home on this level, its homes owned by them."""

    inner: TerritoryFront
    seats: tuple[int, ...]

    def draw(
        self,
        land: Land,
        priors: tuple[PlaceStats, TerritoryStats],
        planned: int,
        seed: int,
        options: TerrainOptions,
    ) -> FrontDraw:
        """The inner draw for as many players as there are seats, owner ``i`` named
        ``seats[i]``."""
        brief = replace(options, players=len(self.seats))
        drawn = self.inner.draw(land, priors, planned, seed, brief)
        owners = [None if o is None else self.seats[o] for o in drawn.owners]
        return replace(drawn, owners=owners)
