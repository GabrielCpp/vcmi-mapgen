"""The army a seat fields by each day, in the strength unit the game's AI values give, and the
two factors that turn it into a guard stack."""

import math
from dataclasses import dataclass

RATIO = 2.0
WEEKLY_GROWTH = 1.1
DEFAULT_ARMY = (
    (0, 2000),
    (7, 6000),
    (14, 14000),
    (28, 45000),
    (56, 130000),
    (112, 330000),
    (168, 550000),
)


@dataclass(frozen=True, slots=True)
class ArmyCurve:
    """The army a seat fields by each day, in strength: (day, strength) points, rising."""

    points: tuple[tuple[int, int], ...] = DEFAULT_ARMY

    def at(self, day: float) -> float:
        """The strength on a day. It rises geometrically between two points, holds the first
        point's strength before day 0 and follows the last segment's rate past the last point."""
        first_day, first_strength = self.points[0]
        if day <= first_day:
            return float(first_strength)
        upper = next((i for i, (d, _s) in enumerate(self.points) if day <= d), None)
        if upper is None:
            upper = len(self.points) - 1
        (d0, s0), (d1, s1) = self.points[upper - 1], self.points[upper]
        return s0 * math.exp(math.log(s1 / s0) * (day - d0) / (d1 - d0))

    def day(self, strength: float) -> float:
        """The day a strength is fielded, the inverse of `at`. A strength at or below the first
        point's gives the first point's day, and one past the last point follows the last
        segment's rate."""
        first_day, first_strength = self.points[0]
        if strength <= first_strength:
            return float(first_day)
        upper = next((i for i, (_d, s) in enumerate(self.points) if strength <= s), None)
        if upper is None:
            upper = len(self.points) - 1
        (d0, s0), (d1, s1) = self.points[upper - 1], self.points[upper]
        return d0 + (d1 - d0) * math.log(strength / s0) / math.log(s1 / s0)


@dataclass(frozen=True, slots=True)
class Ladder:
    """The guard levels as strengths: the level's stack is `RATIO` times less than the army a
    seat fields on the day the level's toll says it beats the stack."""

    toll: tuple[int, ...]
    army: ArmyCurve

    def days(self, level: int) -> int:
        """The day the toll says a seat beats a stack of `level`."""
        return self.toll[max(0, min(level, len(self.toll) - 1))]

    def holding(self, day: int) -> int:
        """The first level whose toll is at or over `day`, the top level when none is."""
        for level in range(1, len(self.toll)):
            if self.toll[level] >= day:
                return level
        return len(self.toll) - 1

    def strength(self, level: int) -> float:
        """The strength a stack of a level has on the day its toll says a seat beats it."""
        return self.army.at(self.days(level)) / RATIO

    def level_of(self, strength: float) -> int:
        """The level whose strength is nearest in log, 0 when there is no strength."""
        if strength <= 0:
            return 0
        return min(
            range(1, len(self.toll)),
            key=lambda level: abs(math.log(strength / self.strength(level))),
        )

    def opening_day(self, strength: float) -> int:
        """The day a seat meets a stack of `strength`: the toll of the level whose strength it
        equals, else the day the army reaches `RATIO` times the strength."""
        for level in range(1, len(self.toll)):
            if math.isclose(strength, self.strength(level), rel_tol=1e-6):
                return self.toll[level]
        return round(self.army.day(RATIO * strength))
