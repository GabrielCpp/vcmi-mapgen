"""The guard stack: which creature stands guard at a guard level and how many of it."""

from __future__ import annotations

import random
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Guard, Identity, Tile
from vcmi_mapgen.core.priors.army import RATIO, WEEKLY_GROWTH, ArmyCurve
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.priors.effort import DEFAULT_TOLL

COUNT_MIN = 5
COUNT_MAX = 100
TOWN_LEVELS = 7
DAYS_PER_WEEK = 7


@dataclass(frozen=True, slots=True)
class Stack:
    """A guard ready to stand: the creature's map object and its payload."""

    ident: Identity
    guard: Guard


@dataclass(frozen=True, slots=True)
class Stacks:
    """Turns a guard level into a named stack with a starting count. The stack is as strong,
    on the day the level's toll says a seat beats it, as `RATIO` times less than the army the
    seat fields that day, and it starts weaker by the weekly growth of the weeks before. Each
    stack draws from its own stream, keyed by seed, level and tile, so no other draw moves."""

    seed: int
    toll: tuple[int, ...]
    army: ArmyCurve

    @classmethod
    def of(cls, priors: Priors, seed: int) -> Stacks:
        """The stack maker a step builds from its priors and its seed."""
        return cls(seed, priors.effort.toll, priors.army)

    @classmethod
    def default(cls, seed: int) -> Stacks:
        """The stack maker of the default toll and army, for a caller with no priors."""
        return cls(seed, DEFAULT_TOLL, ArmyCurve())

    def _days(self, level: int) -> int:
        return self.toll[max(0, min(level, len(self.toll) - 1))]

    def strength(self, level: int) -> float:
        """The strength a stack of a level has on the day its toll says a seat beats it."""
        return self.army.at(self._days(level)) / RATIO

    def starting_strength(self, level: int) -> float:
        """The strength a stack of a level has when the match starts."""
        return self.strength(level) / WEEKLY_GROWTH ** (self._days(level) // DAYS_PER_WEEK)

    def post(self, catalog: Catalog, level: int, tile: Tile) -> Stack:
        """The stack that guards `tile` at `level`: one of the creatures whose count falls in
        the usual range, or the one nearest to it. A level with no creature keeps the
        catalog's random monster."""
        creatures = [c for c in catalog.guard_creatures(level) if catalog.creature_strength(c) > 0]
        if not creatures:
            return Stack(catalog.guard(level), Guard())
        start = self.starting_strength(level)
        counts = {c: max(1, round(start / catalog.creature_strength(c))) for c in creatures}
        low = COUNT_MIN if level <= TOWN_LEVELS else 1
        kept = [c for c in creatures if low <= counts[c] <= COUNT_MAX]
        if not kept:
            kept = [min(creatures, key=lambda c: max(low - counts[c], counts[c] - COUNT_MAX))]
        rng = random.Random(f"{self.seed}/stack/{level}/{tile[0]}/{tile[1]}")
        creature = rng.choice(kept)
        return Stack(catalog.monster(creature), Guard(counts[creature]))
