"""The guard stack: which creature stands guard at a guard level and how many of it."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, field

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Guard, Identity, Keeper, Tile
from vcmi_mapgen.core.model.artifact import MAX_GUARD_LEVEL, ArtifactTier
from vcmi_mapgen.core.priors.army import WEEKLY_GROWTH, ArmyCurve, Ladder
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.priors.effort import DEFAULT_ARTIFACT_GUARDS, DEFAULT_TOLL

COUNT_MIN = 5
COUNT_MAX = 100
TOWN_LEVELS = 7
DAYS_PER_WEEK = 7
RANDOM_MONSTER_SHARE = 0.35


type Pick = tuple[str, int]


@dataclass(frozen=True, slots=True)
class Stack:
    """A guard ready to stand: the creature's map object and its payload."""

    ident: Identity
    guard: Guard


@dataclass(frozen=True, slots=True)
class Stacks:
    """Turns a guard level into a named stack with a starting count. The stack is as strong,
    on the day the level's toll says a seat beats it, as `RATIO` times less than the army the
    seat fields that day, and it starts weaker by the weekly growth of the weeks before. A
    floor above the level's strength raises the stack to the floor. Each stack draws from its
    own stream, keyed by seed, level and tile, so no other draw moves. `artifact_guards` holds
    per artifact class the corpus count of pickups at each level of the guard next to them."""

    seed: int
    ladder: Ladder
    artifact_guards: Mapping[ArtifactTier, tuple[int, ...]] = field(
        default_factory=lambda: DEFAULT_ARTIFACT_GUARDS
    )

    @classmethod
    def of(cls, priors: Priors, seed: int) -> Stacks:
        """The stack maker a step builds from its priors and its seed."""
        return cls(seed, Ladder(priors.effort.toll, priors.army), priors.effort.guards)

    @classmethod
    def default(cls, seed: int) -> Stacks:
        """The stack maker of the default toll and army, for a caller with no priors."""
        return cls(seed, Ladder(DEFAULT_TOLL, ArmyCurve()))

    def strength(self, level: int) -> float:
        """The strength a stack of a level has on the day its toll says a seat beats it."""
        return self.ladder.strength(level)

    def holding(self, day: int) -> float:
        """The strength of the least guard no seat beats before `day`."""
        return self.strength(self.ladder.holding(day))

    def starting_strength(self, level: int) -> float:
        """The strength a stack of a level has when the match starts."""
        return self.strength(level) / WEEKLY_GROWTH ** (self.ladder.days(level) // DAYS_PER_WEEK)

    def level_for(self, level: int, floor: float = 0.0) -> int:
        """The level of the stack `post` makes at `level` and `floor`."""
        if floor <= self.strength(level):
            return level
        return max(level, self.ladder.level_of(floor))

    def ahead(self, level: int, floor: float = 0.0) -> float:
        """The strength, on its opening day, of the stack `post` makes at `level` and `floor`,
        0 when no guard stands."""
        return 0.0 if level <= 0 else max(self.strength(level), floor)

    def post(
        self,
        catalog: Catalog,
        level: int,
        tile: Tile,
        floor: float = 0.0,
        *,
        allow_random: bool = False,
    ) -> Stack:
        """The stack that guards `tile` at `level`: one of the creatures whose count falls in
        the usual range, or the one nearest to it. A `floor` above the level's strength lifts
        the stack to the level of that strength, its count rounded up so the stack never
        stands under the floor. When `allow_random` is True and `floor` is zero on a tier
        1..7 guard, a match-start random monster of that tier is mixed in at
        `RANDOM_MONSTER_SHARE`. A level with no creature keeps the catalog's random monster."""
        tier = self.level_for(level, floor)
        raised = floor > self.strength(level)
        if raised:
            weeks = self.ladder.opening_day(floor) // DAYS_PER_WEEK
            start = floor / WEEKLY_GROWTH**weeks
        else:
            start = self.starting_strength(level)
        rng = random.Random(f"{self.seed}/stack/{level}/{tile[0]}/{tile[1]}")
        if (
            allow_random
            and floor == 0.0
            and 1 <= tier <= TOWN_LEVELS
            and rng.random() < RANDOM_MONSTER_SHARE
        ):
            return Stack(catalog.guard(tier), Guard())
        pick = _pick(catalog, tier, start, rng, up=raised)
        if pick is None:
            return Stack(catalog.guard(tier), Guard())
        return Stack(catalog.monster(pick[0]), Guard(pick[1]))

    def artifact_level(self, tier: ArtifactTier, tile: Tile) -> int:
        """The level of the guard set on an artifact of class `tier` at `tile`, drawn from
        the corpus spread of its class capped at `MAX_GUARD_LEVEL`, 0 for none. One draw of
        the tile's own stream."""
        counts = self.artifact_guards.get(tier, ())
        cap = MAX_GUARD_LEVEL.get(tier)
        if cap is not None:
            counts = counts[: cap + 1]
        if not any(counts):
            return 0
        rng = random.Random(f"{self.seed}/artifact/{tile[0]}/{tile[1]}")
        return rng.choices(range(len(counts)), weights=counts)[0]

    def keep(self, catalog: Catalog, strength: float, tile: Tile) -> Keeper | None:
        """The stack set on a pickup at `tile` to a total `strength`, or None when no creature
        fits. It does not grow, so its count is not deflated. The count is rounded up, so
        the stack never stands under `strength`."""
        level = self.ladder.level_of(strength)
        if level == 0:
            return None
        rng = random.Random(f"{self.seed}/keeper/{tile[0]}/{tile[1]}")
        pick = _pick(catalog, level, strength, rng, up=True)
        if pick is None:
            return None
        return Keeper(pick[0], pick[1], catalog.creature_name(pick[0]))


def _pick(
    catalog: Catalog, level: int, strength: float, rng: random.Random, *, up: bool = False
) -> Pick | None:
    """One creature of a level's tier and its count for `strength`, kept in the usual range
    where one fits, or None when the tier has no creature with a strength. The count is the
    nearest whole one, or the next whole one with `up`."""
    creatures = [c for c in catalog.guard_creatures(level) if catalog.creature_strength(c) > 0]
    if not creatures:
        return None
    whole = math.ceil if up else round
    counts = {c: max(1, whole(strength / catalog.creature_strength(c))) for c in creatures}
    low = COUNT_MIN if level <= TOWN_LEVELS else 1
    kept = [c for c in creatures if low <= counts[c] <= COUNT_MAX]
    if not kept:
        kept = [min(creatures, key=lambda c: max(low - counts[c], counts[c] - COUNT_MAX))]
    creature = rng.choice(kept)
    return creature, counts[creature]
