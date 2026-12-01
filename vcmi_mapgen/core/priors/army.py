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
