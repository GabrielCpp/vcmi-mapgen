"""Tests for the seer hut quests."""

from __future__ import annotations

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.snug import snug
from vcmi_mapgen.core.model import CoverIndex, PlacedObject, Quest, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.keeper import Keepers, keeper_of
from vcmi_mapgen.core.placement.power import power
from vcmi_mapgen.core.placement.stack import Stacks
from vcmi_mapgen.core.planning.seat_plan import SeatPlan
from vcmi_mapgen.core.planning.zone_index import ZoneRecord
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.steps.loot.lands import SeatLand
from vcmi_mapgen.core.steps.loot.quests import (
    SeatHutContext,
    SeerHutContext,
    place_seat_huts,
    place_seer_hut_quests,
)


def record(zid: int, x0: int) -> ZoneRecord:
    ts = {(x, y) for x in range(x0, x0 + 12) for y in range(12)}
    return ZoneRecord(
        zid=zid,
        terrain="grass",
        ts=frozenset(ts),
        open_set=frozenset(ts),
        passable=frozenset(ts),
        reach=frozenset(ts),
    )


def test_seer_hut_asks_for_the_artifact_placed_for_it(catalog: Catalog, priors: Priors) -> None:
    records = [record(0, 0), record(1, 12)]
    pocket: set[Tile] = {t for zr in records for t in zr.ts if t[1] >= 9}
    used: set[str] = set()
    objs, quests = place_seer_hut_quests(
        catalog,
        records,
        seed=5,
        bounds=(24, 12),
        context=SeerHutContext(
            priors.gameplay[0], pocket_tiles=pocket, used_artifacts=used, ground=()
        ),
    )
    assert len(quests) == 1
    arts = [o for o in objs if o.purpose == Purpose.REWARD_PICKUP]
    huts = [o for o in objs if o.purpose == Purpose.QUEST_GATE]
    assert len(arts) == 1 and len(huts) == 1
    art = catalog.identity_of(arts[0].kind).subtype
    assert used == {art}
    quest = huts[0].payload
    assert isinstance(quest, Quest) and quest.artifact == art


def _land(seat_of_right: int) -> tuple[SeatPlan, SeatLand]:
    records = [record(0, 0), record(1, 12)]
    grid = [[0] * 12 + [seat_of_right] * 12 for _ in range(12)]
    return SeatPlan({0: grid}, owed=(0, 12000)), SeatLand(0, records, CoverIndex([]), ())


def test_a_bound_hut_and_its_artifact_stand_on_the_seat_own_land(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: the seat's hut lands on another seat's land, so the seat that is owed
    the pay cannot be the first to reach it."""
    plan, land = _land(1)
    used: set[str] = set()
    context = SeatHutContext(priors.gameplay[0], used, Stacks.of(priors, 1), (24, 12))
    made = place_seat_huts(catalog, plan, [land], context, 7)
    assert made.no_room == [] and len(made.quests) == 1
    hut = next(o for o in made.objs if o.purpose == Purpose.QUEST_GATE)
    art = next(o for o in made.objs if o.purpose == Purpose.REWARD_PICKUP)
    assert plan.seat_at(0, hut.x, hut.y) == 1 and plan.seat_at(0, art.x, art.y) == 1
    quest = hut.payload
    assert isinstance(quest, Quest) and quest.seat == 1
    assert made.quests[0].seat == 1 and made.quests[0].pay > 0
    assert quest.artifact in used


def test_the_artifact_a_bound_hut_asks_for_keeps_the_guard_of_its_own_class(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: the artifact a hut asks for carries the guard the hut's pay earns, so
    every seat meets a trinket behind a stack many times its worth."""
    plan, land = _land(1)
    stacks = Stacks.of(priors, 1)
    context = SeatHutContext(priors.gameplay[0], set(), stacks, (24, 12))
    made = place_seat_huts(catalog, plan, [land], context, 7)
    art = next(o for o in made.objs if o.purpose == Purpose.REWARD_PICKUP)
    bare = PlacedObject.at(
        catalog.identity_of(art.kind), (art.x, art.y), purpose=Purpose.REWARD_PICKUP
    )
    assert made.quests[0].pay > power(catalog, art.kind, None)
    assert keeper_of(art) == Keepers(stacks).of(catalog, bare)


def test_a_seat_with_no_land_of_its_own_is_recorded_with_no_room(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: a seat first on no tile gets a hut on someone else's land."""
    plan, land = _land(0)
    context = SeatHutContext(priors.gameplay[0], set(), Stacks.of(priors, 1), (24, 12))
    made = place_seat_huts(catalog, plan, [land], context, 7)
    assert made.no_room == [1] and made.objs == [] and made.quests == []


def walled(zid: int, x0: int) -> ZoneRecord:
    ts = {(x, y) for x in range(x0, x0 + 12) for y in range(12)}
    free = frozenset(t for t in ts if t[0] > x0 and t[1] > 2)
    return ZoneRecord(
        zid=zid, terrain="grass", ts=frozenset(ts), open_set=free, passable=free, reach=free
    )


def test_a_seer_hut_tucks_into_a_corner_with_its_front_open(
    catalog: Catalog, priors: Priors
) -> None:
    """Defect caught: the hut takes any open tile, so it stands in the middle of the way
    where hand-made maps tuck four huts in five into a hole or a corner."""
    records = [walled(0, 0), walled(1, 12)]
    walk = records[0].passable | records[1].passable
    for seed in range(1, 6):
        objs, _quests = place_seer_hut_quests(
            catalog,
            records,
            seed=seed,
            bounds=(24, 12),
            context=SeerHutContext(
                priors.gameplay[0],
                pocket_tiles={t for zr in records for t in zr.ts if t[1] >= 9},
                used_artifacts=set(),
                ground=(),
            ),
        )
        hut = next(o for o in objs if o.purpose == Purpose.QUEST_GATE)
        assert snug(hut.footprint, (hut.x, hut.y), lambda t: t not in walk), (seed, hut.x, hut.y)
        assert (hut.x - 1, hut.y + 1) in walk
