from typing import cast

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Footprint, Guard, Identity, Pile, PlacedObject, Role
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.placement.pile import NON_GOLD_RICH, deal_pile

FOOT = Footprint.one(Role.VISIT)
FIXED = {
    "avtwood0": Resource.WOOD,
    "avtore0": Resource.ORE,
    "avtmerc0": Resource.MERCURY,
    "avtsulf0": Resource.SULFUR,
    "avtcrys0": Resource.CRYSTAL,
    "avtgems0": Resource.GEMS,
    "avtgold0": Resource.GOLD,
}
AMOUNTS = {
    Resource.WOOD: (6, 7, 8, 9, 10),
    Resource.ORE: (6, 7, 8, 9, 10),
    Resource.MERCURY: (3, 4, 5),
    Resource.SULFUR: (3, 4, 5),
    Resource.CRYSTAL: (3, 4, 5),
    Resource.GEMS: (3, 4, 5),
    Resource.GOLD: (500, 600, 700, 800, 900, 1000),
}
MINES = {"avmgold0": (Resource.GOLD, 1000), "avmwood0": (Resource.WOOD, 2)}
PICKUPS = {"avtchst0": 1500}


class PileCatalog:
    def pile_resource(self, kind: str) -> Resource | None:
        return FIXED.get(kind)

    def pile_amounts(self) -> dict[Resource, tuple[int, ...]]:
        return AMOUNTS

    def mine_yield(self, kind: str) -> tuple[Resource, int] | None:
        return MINES.get(kind)

    def pickup_gold(self, kind: str) -> int:
        return PICKUPS.get(kind, 0)

    def hero_gain(self, kind: str) -> int:
        del kind
        return 0

    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        return "major" if kind == "avmajor" else None

    def upgraders(self) -> list[Identity]:
        return []

    def can_roll_late(self, _kind: str) -> bool:
        return False

    def rolls_prize(self, _kind: str) -> bool:
        return False

    def random_resource(self) -> Identity:
        return Identity("randomResource", None, "avtrndm0", FOOT)

    def identity_of(self, animation: str) -> Identity:
        return Identity(None, None, animation, FOOT)

    def candidates(self, _purpose: str, _terrain: str | int) -> list[Identity]:
        return [Identity("resource", None, k, FOOT) for k in FIXED]

    def creature_strength(self, _creature: str) -> int:
        return 0

    def garrison(self, _kind: str) -> float:
        return 0.0

    def bank_army(self, _kind: str) -> int:
        return 0

    def dwelling_week(self, kind: str) -> int:
        return 700 if kind == "avdwell" else 0

    def dwelling_one(self, kind: str) -> int:
        return 100 if kind == "avdwell" else 0


def pile_catalog() -> Catalog:
    return cast(Catalog, cast(object, PileCatalog()))


CATALOG = pile_catalog()
POOL = CATALOG.candidates(Purpose.RESOURCE_PILE, "grass")
RANDOM = CATALOG.random_resource()


def _pile(x: int = 4, kind: str = RANDOM.kind) -> PlacedObject:
    return PlacedObject(x, 5, 0, Purpose.RESOURCE_PILE, kind, RANDOM.footprint)


def test_a_random_pile_becomes_a_fixed_kind_with_an_amount() -> None:
    o = _pile()
    deal_pile(CATALOG, o, 1.0, POOL, 7)
    resource = CATALOG.pile_resource(o.kind)
    assert resource is not None
    assert isinstance(o.payload, Pile)
    assert o.payload.amount in CATALOG.pile_amounts()[resource]
    assert (o.x, o.y, o.level, o.purpose) == (4, 5, 0, Purpose.RESOURCE_PILE)


def test_a_rich_factor_stays_within_three_times_the_largest_amount() -> None:
    for seed in range(40):
        o = _pile(kind="avtgold0")
        deal_pile(CATALOG, o, 3.0, POOL, seed)
        assert isinstance(o.payload, Pile)
        assert 1500 <= o.payload.amount <= 3000


def test_a_lean_factor_keeps_at_least_three_quarters_of_the_smallest_amount() -> None:
    for seed in range(40):
        o = _pile(kind="avtore0")
        deal_pile(CATALOG, o, 0.75, POOL, seed)
        assert isinstance(o.payload, Pile)
        assert round(0.75 * 6) <= o.payload.amount <= round(0.75 * 10)


def test_a_gold_pile_keeps_its_kind() -> None:
    o = _pile(kind="avtgold0")
    deal_pile(CATALOG, o, 1.0, POOL, 3)
    assert o.kind == "avtgold0"
    assert CATALOG.pile_resource(o.kind) is Resource.GOLD


def test_the_same_seed_and_tile_give_the_same_pile() -> None:
    a, b = _pile(), _pile()
    deal_pile(CATALOG, a, 1.5, POOL, 11)
    deal_pile(CATALOG, b, 1.5, POOL, 11)
    assert (a.kind, a.payload) == (b.kind, b.payload)


def test_the_tile_changes_the_draw() -> None:
    kinds: set[str] = set()
    for x in range(30):
        o = _pile(x)
        deal_pile(CATALOG, o, 1.0, POOL, 11)
        kinds.add(o.kind)
    assert len(kinds) > 3


def test_a_pile_with_a_payload_is_left_alone() -> None:
    o = _pile()
    o.payload = Guard(5)
    deal_pile(CATALOG, o, 3.0, POOL, 1)
    assert o.kind == RANDOM.kind and o.payload == Guard(5)


def test_a_pile_the_pool_cannot_fix_is_left_alone() -> None:
    o = _pile()
    deal_pile(CATALOG, o, 3.0, [], 1)
    assert o.kind == RANDOM.kind and o.payload is None


def test_an_object_that_is_no_pile_is_left_alone() -> None:
    o = PlacedObject(1, 1, 0, Purpose.MINE, "avmgold0", Footprint.one(Role.VISIT))
    deal_pile(CATALOG, o, 3.0, POOL, 1)
    assert o.payload is None


def test_a_rich_factor_caps_non_gold_piles_and_biases_random_piles_toward_gold() -> None:
    for seed in range(40):
        ore = _pile(kind="avtore0")
        deal_pile(CATALOG, ore, 3.0, POOL, seed)
        assert isinstance(ore.payload, Pile)
        assert ore.payload.amount <= round(NON_GOLD_RICH * 10)
    plain_gold_hits = 0
    rich_gold_hits = 0
    for x in range(120):
        plain = _pile(x)
        rich = _pile(x)
        deal_pile(CATALOG, plain, 1.0, POOL, 19)
        deal_pile(CATALOG, rich, 2.5, POOL, 19)
        plain_gold_hits += CATALOG.pile_resource(plain.kind) is Resource.GOLD
        rich_gold_hits += CATALOG.pile_resource(rich.kind) is Resource.GOLD
    assert rich_gold_hits > plain_gold_hits
