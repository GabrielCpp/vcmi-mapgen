from typing import cast

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import (
    Footprint,
    Gift,
    Identity,
    MapState,
    Payload,
    PlacedObject,
    Quest,
    Reward,
    Role,
)
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.power import ARTIFACT_POWER
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.accounts import town_account
from vcmi_mapgen.core.reading.effort import EffortMap, effort_map
from vcmi_mapgen.core.reading.effort_test import TOLL, grid_route
from vcmi_mapgen.core.reading.hero import (
    ARTIFACT,
    BOX,
    EVENT,
    HUT,
    PLACE,
    held_incomes,
    hero_incomes,
    major_first,
)
from vcmi_mapgen.core.reading.routes import Spot

LADDER = Ladder(TOLL, ArmyCurve())
FOOT = Footprint.one(Role.VISIT)
TIERS: dict[str, ArtifactTier] = {
    "avmajor": "major",
    "avmajor2": "major",
    "avtre": "treasure",
    "avrelic": "relic",
}
NAMES = {"ringOfMajor": "avmajor", "capeOfMajor": "avmajor2", "capeOfTreasure": "avtre"}


class HeroCatalog:
    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        return TIERS.get(kind)

    def artifact(self, name: str) -> Identity | None:
        return Identity("artifact", name, NAMES[name], FOOT) if name in NAMES else None

    def hero_gain(self, kind: str) -> int:
        return 1200 if kind == "avlearn" else 0

    def spell_level(self, _spell: str) -> int:
        return 0

    def creature_strength(self, _creature: str) -> int:
        return 0

    def upgraders(self) -> list[Identity]:
        return []

    def garrison(self, _kind: str) -> float:
        return 0.0


CATALOG = cast(Catalog, cast(object, HeroCatalog()))


def _object(kind: str, x: int, payload: Payload | None = None) -> PlacedObject:
    return PlacedObject(x, 0, 0, Purpose.REWARD_PICKUP, kind, FOOT, payload)


def _state(*objs: PlacedObject) -> MapState:
    state = MapState(size=80)
    state.objs = list(objs)
    return state


def _maps() -> list[EffortMap]:
    route = grid_route(["." * 80])
    return [effort_map(route, [Spot(0, x, 0)], TOLL) for x in (0, 79)]


def _account(state: MapState, day: int = 40, with_bound: bool = True) -> tuple[int, ...]:
    incomes = hero_incomes(CATALOG, state, _maps(), LADDER, with_bound)
    return town_account(incomes, day, 2)


def test_the_first_seat_to_reach_a_place_takes_its_gain() -> None:
    state = _state(_object("avlearn", 6))
    assert [i.kind for i in hero_incomes(CATALOG, state, _maps(), LADDER)] == [PLACE]
    assert _account(state) == (1200, 0)


def test_an_artifact_a_box_and_a_gold_only_box_are_priced_apart() -> None:
    state = _state(
        _object("avmajor", 4),
        _object("avpandora", 8, Reward(experience=1000, primary=(1, 0, 0, 0))),
        _object("avpandora", 9, Reward(gold=900)),
    )
    incomes = hero_incomes(CATALOG, state, _maps(), LADDER)
    assert [(i.once, i.kind) for i in incomes] == [(10000, ARTIFACT), (2700, BOX)]


def test_an_artifact_a_hut_asks_for_is_not_counted_but_the_hut_is() -> None:
    quest = Quest("ringOfMajor", Reward(experience=5000))
    state = _state(_object("avmajor", 4), _object("avhut", 12, quest))
    incomes = hero_incomes(CATALOG, state, _maps(), LADDER)
    assert [(i.once, i.kind) for i in incomes] == [(6000, HUT)]


def test_a_hut_pays_on_the_later_of_its_day_and_its_artifact_day() -> None:
    quest = Quest("ringOfMajor", Reward(experience=5000))
    near = _state(_object("avmajor", 30), _object("avhut", 2, quest))
    far = _state(_object("avmajor", 2), _object("avhut", 30, quest))
    days_near = hero_incomes(CATALOG, near, _maps(), LADDER)[0].days
    days_far = hero_incomes(CATALOG, far, _maps(), LADDER)[0].days
    assert days_near[0] == days_far[0]
    far_only = hero_incomes(CATALOG, _state(_object("avhut", 30, quest)), _maps(), LADDER)
    assert days_near[0] is not None
    assert far_only[0].days[0] is not None
    assert days_near[0] >= far_only[0].days[0]


def test_a_bound_hut_pays_its_seat_alone_and_can_be_left_out() -> None:
    quest = Quest("ringOfMajor", Reward(experience=5000), 1)
    state = _state(_object("avmajor", 70), _object("avhut", 76, quest))
    assert _account(state) == (0, 6000)
    assert _account(state, with_bound=False) == (0, 0)


def test_a_bound_hut_does_not_pay_a_seat_that_reaches_it_first() -> None:
    quest = Quest("ringOfMajor", Reward(experience=5000), 1)
    state = _state(_object("avmajor", 3), _object("avhut", 5, quest))
    incomes = hero_incomes(CATALOG, state, _maps(), LADDER)
    assert incomes[0].days[0] is None
    assert incomes[0].days[1] is not None
    assert _account(state) == (0, 6000)


def test_the_major_artifacts_counted_first_leave_out_the_ones_a_hut_asks_for() -> None:
    quest = Quest("capeOfMajor", Reward(experience=5000))
    state = _state(
        _object("avmajor", 4),
        _object("avmajor2", 6),
        _object("avtre", 8),
        _object("avmajor", 75),
        _object("avhut", 20, quest),
    )
    assert major_first(CATALOG, state, _maps(), LADDER, 14) == (1, 1)


def _slot(kind: str, x: int, front: float = 0.0) -> HeldPrize:
    return HeldPrize(0, (x, 0), "grass", Identity("artifact", "n", kind, FOOT), front)


def test_a_held_slot_pays_its_fallback_artifact_to_the_seats_that_reach_it() -> None:
    incomes = held_incomes(CATALOG, [_slot("avmajor", 10)], _maps(), LADDER)
    assert [(i.once, i.kind) for i in incomes] == [(ARTIFACT_POWER["major"], ARTIFACT)]
    near, far = incomes[0].days
    assert near is not None and far is not None and near < far


def test_a_held_slot_of_no_worth_or_a_late_prize_is_left_out() -> None:
    slots = [_slot("avnothing", 10), _slot("avrelic", 10)]
    assert held_incomes(CATALOG, slots, _maps(), LADDER) == []


def test_a_slot_no_seat_reaches_is_left_out() -> None:
    off = HeldPrize(0, (10, 5), "grass", Identity("artifact", "n", "avmajor", FOOT))
    assert held_incomes(CATALOG, [off], [], LADDER) == []


def test_a_held_slot_stays_later_when_it_is_guarded_in_front() -> None:
    open_slot = held_incomes(CATALOG, [_slot("avmajor", 10)], _maps(), LADDER)[0].days
    guarded = held_incomes(CATALOG, [_slot("avmajor", 10, 20000.0)], _maps(), LADDER)[0].days
    assert open_slot[0] is not None and guarded[0] is not None
    assert guarded[0] >= open_slot[0]


def test_a_gift_pays_its_seat_alone_on_the_day_it_reaches_the_tile() -> None:
    """Defect caught: a gift pays the seat that stands nearest to it, not the seat it names."""
    gift = Gift(Reward(experience=5000), 1)
    state = _state(_object("avevent", 5, gift))
    incomes = hero_incomes(CATALOG, state, _maps(), LADDER)
    assert [(i.once, i.kind) for i in incomes] == [(6000, EVENT)]
    assert incomes[0].days[0] is None and incomes[0].days[1] is not None
    assert _account(state) == (0, 6000)


def test_a_gift_can_be_left_out_with_the_bound_huts() -> None:
    state = _state(_object("avevent", 70, Gift(Reward(experience=5000), 1)))
    assert _account(state, with_bound=False) == (0, 0)
