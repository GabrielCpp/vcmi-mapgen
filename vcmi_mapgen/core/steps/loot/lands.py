"""The land a seat's own pay stands on: a level's zones and its cover, and the zones where the
seat is first on most of the walkable tiles."""

from collections.abc import Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.model import CoverIndex
from vcmi_mapgen.core.placement.ground import Ground
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.priors.gameplay import GameplayStats


@dataclass(frozen=True, slots=True)
class SeatLand:
    """One level a seat's pay may stand on: its zone records, its cover and its terrain grid."""

    level: int
    records: Sequence[ZoneRecord]
    cover: CoverIndex
    ground: Ground


@dataclass(frozen=True, slots=True)
class SeatContext:
    """What a seat's army pay is placed with: the placement statistics, the stacks that post
    its guards and the map bounds."""

    gameplay: GameplayStats
    stacks: Stacks
    bounds: tuple[int, int] | None = None


def mostly(plan: SeatPlan, level: int, zr: ZoneRecord, seat: int) -> bool:
    """Whether the plan has ``seat`` first on at least half of the walkable tiles of ``zr``."""
    mine = sum(plan.seat_at(level, x, y) == seat for x, y in zr.passable)
    return bool(zr.passable) and 2 * mine >= len(zr.passable)
