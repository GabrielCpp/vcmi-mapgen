from typing import cast

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import (
    Dwelling,
    Footprint,
    Gift,
    Identity,
    Joiner,
    MapState,
    Payload,
    PlacedObject,
    Prison,
    Quest,
    Reward,
    Role,
    Town,
    TownPay,
)
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.priors.army import ArmyCurve, Ladder
from vcmi_mapgen.core.reading.accounts import PAY, town_account
from vcmi_mapgen.core.reading.army import (
    BANK,
    DWELLING,
    JOIN,
    PRISON,
    army_incomes,
    level_strengths,
)
from vcmi_mapgen.core.reading.effort_test import TOLL, seat_maps
from vcmi_mapgen.core.reading.hero import BOX, EVENT, HUT

LADDER = Ladder(TOLL, ArmyCurve())
FOOT = Footprint.one(Role.VISIT)
HEADS = {"pikeman": 80, "griffin": 350}
BASES = {"rd1": 50, "rd2": 100, "rd3": 200}


class ArmyCatalog:
    def artifact(self, _name: str) -> Identity | None:
        return None

    def creature_strength(self, creature: str) -> int:
        return HEADS.get(creature, 0)

    def dwelling_week(self, kind: str) -> int:
        return 700 if kind == "avdwell" else 0

    def dwelling_one(self, kind: str) -> int:
        return BASES.get(kind, 100 if kind == "avdwell" else 0)

    def random_dwelling(self, level: int) -> Identity:
        return Identity(None, None, f"rd{level}", FOOT)

    def garrison(self, _kind: str) -> float:
        return 0.0

    def bank_army(self, kind: str) -> int:
        return 9000 if kind == "avxbnk70" else 0


CATALOG = cast(Catalog, cast(object, ArmyCatalog()))


def _object(
    kind: str, x: int, payload: Payload | None = None, purpose: str = Purpose.REWARD_PICKUP
) -> PlacedObject:
    return PlacedObject(x, 0, 0, purpose, kind, FOOT, payload)


def _dwelling(x: int, payload: Payload | None = None) -> PlacedObject:
    return _object("avdwell", x, payload, Purpose.DWELLING)


def _state(*objs: PlacedObject) -> MapState:
    state = MapState(size=80)
    state.objs = list(objs)
    state.player_towns = [_object("avtown", 0), _object("avtown", 79)]
    return state


def _account(state: MapState, day: int = 40, with_bound: bool = True) -> tuple[int, ...]:
    return town_account(army_incomes(CATALOG, state, seat_maps(), LADDER, with_bound), day, 2)


def test_a_dwelling_pays_a_week_on_arrival_and_a_seventh_each_day_after() -> None:
    state = _state(_dwelling(6))
    incomes = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert [(i.once, i.daily, i.kind) for i in incomes] == [(700, 100, DWELLING)]
    first = incomes[0].days[0]
    assert first is not None
    assert _account(state, first + 3) == (700 + 300, 0)


def test_a_box_pays_the_strength_of_its_creatures_once() -> None:
    state = _state(_object("avpandora", 6, Reward(gold=900, creatures=(("pikeman", 10),))))
    incomes = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert [(i.once, i.daily, i.kind) for i in incomes] == [(800, 0, BOX)]


def test_a_prison_army_and_a_creature_bank_pay_once() -> None:
    """Defect caught: the account reads no prison army and no bank, so the plan pays a seat
    again in boxes for the army those already give it."""
    prison = _object("avxprsn0", 6, Prison(5000, "orrin", (("griffin", 4),)), Purpose.HERO)
    bank = _object("avxbnk70", 8, None, Purpose.BANK)
    incomes = army_incomes(CATALOG, _state(prison, bank), seat_maps(), LADDER)
    assert [(i.once, i.daily, i.kind) for i in incomes] == [(1400, 0, PRISON), (9000, 0, BANK)]


def test_a_prison_without_an_army_pays_no_army() -> None:
    prison = _object("avxprsn0", 6, Prison(5000, "orrin"), Purpose.HERO)
    assert army_incomes(CATALOG, _state(prison), seat_maps(), LADDER) == []


def test_a_box_of_no_creatures_pays_no_army() -> None:
    state = _state(_object("avpandora", 6, Reward(gold=900)))
    assert army_incomes(CATALOG, state, seat_maps(), LADDER) == []


def test_a_hut_and_a_gift_pay_their_creatures_to_their_seat_alone() -> None:
    reward = Reward(creatures=(("griffin", 2),))
    state = _state(
        _object("avhut", 6, Quest("ring", reward, 1)),
        _object("avevent", 7, Gift(reward, 0)),
    )
    incomes = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert [(i.once, i.kind) for i in incomes] == [(700, HUT), (700, EVENT)]
    assert incomes[0].days[0] is None and incomes[0].days[1] is not None
    assert incomes[1].days[1] is None and incomes[1].days[0] is not None
    assert _account(state) == (700, 700)
    assert _account(state, with_bound=False) == (0, 0)


def test_a_joining_stack_pays_its_strength_once() -> None:
    state = _state(_object("avpike", 6, Joiner("pikeman", 12)))
    incomes = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert [(i.once, i.daily, i.kind) for i in incomes] == [(960, 0, JOIN)]


def test_a_dwelling_tied_to_a_home_town_pays_that_seat_one_more_a_week() -> None:
    state = _state(_dwelling(70, Dwelling((79, 0, 0))))
    plain = army_incomes(CATALOG, _state(_dwelling(70)), seat_maps(), LADDER)
    tied = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert len(plain) == 1 and len(tied) == 2
    assert [(i.once, i.daily) for i in tied] == [(700, 100), (100, 14)]
    assert tied[1].days[0] is None and tied[1].days[1] is not None
    first = tied[0].days[1]
    assert first is not None
    assert _account(state, first + 7) == (0, 1400 + 198)


def test_a_dwelling_tied_to_no_home_town_pays_no_bonus() -> None:
    tied = army_incomes(CATALOG, _state(_dwelling(70, Dwelling((40, 0, 0)))), seat_maps(), LADDER)
    assert len(tied) == 1


def test_a_guarded_dwelling_pays_later_than_a_free_one() -> None:
    state = _state(_dwelling(20))
    free = army_incomes(CATALOG, state, seat_maps(), LADDER)[0].days[0]
    guarded = army_incomes(CATALOG, state, seat_maps({(10, 0): 6}), LADDER)[0].days[0]
    assert free is not None and guarded is not None
    assert guarded > free


def test_an_object_that_is_no_dwelling_and_pays_no_creature_adds_nothing() -> None:
    other = _object("avmine", 6, None, Purpose.MINE)
    assert army_incomes(CATALOG, _state(other), seat_maps(), LADDER) == []


def _home(town: PlacedObject, *pays: TownPay) -> PlacedObject:
    town.payload = Town(pays)
    return town


def test_a_home_pay_counts_its_creatures_for_its_seat_alone_and_leaves_with_the_bound() -> None:
    """Defect caught: the pay counts for both seats or cannot be left out of the army."""
    state = _state()
    _ = _home(state.player_towns[1], TownPay(8, (("gold", 9),), (4, 2, 1), (1, 2, 3)), TownPay(15))
    assert level_strengths(CATALOG) == (50, 100, 200)
    incomes = army_incomes(CATALOG, state, seat_maps(), LADDER)
    assert [(i.once, i.daily, i.kind, i.days) for i in incomes] == [(600, 0, PAY, (None, 8))]
    assert _account(state) == (0, 600)
    assert _account(state, with_bound=False) == (0, 0)
