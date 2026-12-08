"""ScatterStep run on a fake catalog: the step learns about objects only through the
catalog it is handed."""

import contextlib
import io
from typing import final

from vcmi_mapgen.core.catalog import (
    ArmyBank,
    Crossing,
    HeroPace,
    ObjectSpec,
    PlacementContext,
    Trait,
)
from vcmi_mapgen.core.grid.segment import label_zones
from vcmi_mapgen.core.model import Footprint, Identity, MapState, Role, Zone
from vcmi_mapgen.core.model.artifact import ArtifactSet, ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.pipeline import ProviderRegistry
from vcmi_mapgen.core.placement.site import PlacedZone
from vcmi_mapgen.core.planning.zone_index import ZoneIndex, ZoneRecord
from vcmi_mapgen.core.planning.zone_plan import PlanLevel, PlanZone, ZonePlan
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.steps.gameplay.result import GameplayResult
from vcmi_mapgen.core.steps.scatter.step import ScatterStep
from vcmi_mapgen.core.steps.terrain_gen.result import Segmentation

PILE = Identity("fakePile", "gold", "fake_pile", Footprint.one(Role.VISIT))


@final
class FakeCatalog:
    def __init__(self) -> None:
        self.asked: list[tuple[str, ...]] = []

    def terrain_name(self, terrain: int) -> str:
        self.asked.append(("terrain_name", str(terrain)))
        return "grass"

    def identity_of(self, animation: str) -> Identity:
        self.asked.append(("identity_of", animation))
        return Identity("fakeRandom", None, f"fake_{animation}", Footprint.one(Role.VISIT))

    def spec(self, kind: str) -> ObjectSpec | None:
        self.asked.append(("spec", kind))
        return None

    def allowed_on(self, animation: str, terrain: str | int) -> bool:
        self.asked.append(("allowed_on", animation, str(terrain)))
        return True

    def candidates(self, purpose: str, terrain: str | int) -> list[Identity]:
        self.asked.append(("candidates", purpose, str(terrain)))
        return [PILE] if purpose == Purpose.RESOURCE_PILE else []

    def context_of(self, kind: str) -> PlacementContext:
        self.asked.append(("context_of", kind))
        return PlacementContext.OPEN_PICKUP

    def exclusion_reason(self, kind: str) -> str | None:
        self.asked.append(("exclusion_reason", kind))
        return None

    def by_context(self, context: PlacementContext, terrain: str | int) -> list[Identity]:
        self.asked.append(("by_context", str(context), str(terrain)))
        return [PILE] if context is PlacementContext.OPEN_PICKUP else []

    def decor(
        self, terrain: str | int, *, blocking: bool | None = None, max_cells: int | None = None
    ) -> list[Identity]:
        self.asked.append(("decor", str(terrain), str(blocking), str(max_cells)))
        return []

    def water_decor(self) -> list[Identity]:
        self.asked.append(("water_decor",))
        return []

    def decor_categories(self) -> list[str]:
        return []

    def decor_category(self, animation: str) -> str | None:
        self.asked.append(("decor_category", animation))
        return None

    def mines_by_resource(self, terrain: str | int) -> dict[str, list[Identity]]:
        self.asked.append(("mines_by_resource", str(terrain)))
        return {}

    def abandoned_mines(self, terrain: str | int) -> list[Identity]:
        self.asked.append(("abandoned_mines", str(terrain)))
        return []

    def types_with(self, trait: Trait) -> tuple[str, ...]:
        self.asked.append(("types_with", str(trait)))
        return ()

    def spells(self, level: int) -> list[str]:
        self.asked.append(("spells", str(level)))
        return []

    def heroes(self) -> list[str]:
        self.asked.append(("heroes",))
        return []

    def artifacts(self, tier: ArtifactTier) -> list[str]:
        self.asked.append(("artifacts", tier))
        return []

    def spell_level(self, spell: str) -> int:
        self.asked.append(("spell_level", spell))
        return 0

    def upgraders(self) -> list[Identity]:
        self.asked.append(("upgraders",))
        return []

    def can_roll_late(self, kind: str) -> bool:
        self.asked.append(("can_roll_late", kind))
        return False

    def rolls_prize(self, kind: str) -> bool:
        self.asked.append(("rolls_prize", kind))
        return False

    def pile_resource(self, kind: str) -> Resource | None:
        self.asked.append(("pile_resource", kind))
        return None

    def pile_amounts(self) -> dict[Resource, tuple[int, ...]]:
        self.asked.append(("pile_amounts",))
        return {}

    def mine_yield(self, kind: str) -> tuple[Resource, int] | None:
        self.asked.append(("mine_yield", kind))
        return None

    def pickup_gold(self, kind: str) -> int:
        self.asked.append(("pickup_gold", kind))
        return 0

    def hero_gain(self, kind: str) -> int:
        self.asked.append(("hero_gain", kind))
        return 0

    def garrison(self, kind: str) -> float:
        self.asked.append(("garrison", kind))
        return 0.0

    def bank_army(self, kind: str) -> int:
        self.asked.append(("bank_army", kind))
        return 0

    def army_banks(self) -> list[ArmyBank]:
        self.asked.append(("army_banks", ""))
        return []

    def artifact_sets(self) -> list[ArtifactSet]:
        self.asked.append(("artifact_sets",))
        return []

    def artifact(self, name: str) -> Identity | None:
        self.asked.append(("artifact", name))
        return None

    def monsters(self, level: int) -> list[str]:
        self.asked.append(("monsters", str(level)))
        return []

    def _role(self, *asked: str) -> Identity:
        self.asked.append(asked)
        return Identity("fakeRandom", None, "_".join(("fake", *asked)), Footprint.one(Role.VISIT))

    def creature_level(self, kind: str) -> int | None:
        self.asked.append(("creature_level", kind))
        return None

    def dwelling_level(self, kind: str) -> int | None:
        self.asked.append(("dwelling_level", kind))
        return None

    def dwelling_faction(self, kind: str) -> str | None:
        self.asked.append(("dwelling_faction", kind))
        return None

    def dwelling_week(self, kind: str) -> int:
        self.asked.append(("dwelling_week", kind))
        return 0

    def dwelling_one(self, kind: str) -> int:
        self.asked.append(("dwelling_one", kind))
        return 0

    def guard(self, level: int) -> Identity:
        return self._role("guard", str(level))

    def creature_name(self, creature: str) -> str:
        self.asked.append(("creature_name", creature))
        return creature

    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        self.asked.append(("artifact_tier", kind))
        return None

    def creature_strength(self, creature: str) -> int:
        self.asked.append(("creature_strength", creature))
        return 0

    def guard_creatures(self, level: int) -> list[str]:
        self.asked.append(("guard_creatures", str(level)))
        return []

    def monster(self, creature: str) -> Identity:
        return self._role("monster", creature)

    def random_artifact(self, tier: ArtifactTier) -> Identity:
        return self._role("random_artifact", str(tier))

    def random_resource(self) -> Identity:
        return self._role("random_resource")

    def random_town(self) -> Identity:
        return self._role("random_town")

    def random_dwelling(self, level: int | None) -> Identity:
        return self._role("random_dwelling", str(level))

    def portals(self) -> list[Identity]:
        return [self._role("portal")]

    def border_gates(self) -> list[tuple[Identity, Identity]]:
        return [(self._role("border_gate"), self._role("keymaster"))]

    def border_guards(self) -> list[tuple[Identity, Identity]]:
        return [(self._role("border_guard"), self._role("keymaster"))]

    def subterranean_gate(self) -> Identity:
        return self._role("subterranean_gate")

    def grail(self) -> Identity:
        return self._role("grail")

    def seat_gift(self) -> Identity:
        return self._role("seat_gift")

    def quest_givers(self, terrain: str | int) -> list[Identity]:
        self.asked.append(("quest_givers", str(terrain)))
        return []

    def spell_scroll(self, spell: str) -> Identity:
        return self._role("spell_scroll", spell)

    def thin_terrains(self) -> frozenset[Terrain]:
        self.asked.append(("thin_terrains",))
        return frozenset()

    def crossing(self, kind: str) -> tuple[Crossing, int] | None:
        self.asked.append(("crossing", kind))
        return None

    def is_vanish(self, kind: str) -> bool:
        self.asked.append(("is_vanish", kind))
        return kind == PILE.kind

    def pace(self) -> HeroPace:
        self.asked.append(("pace",))
        return HeroPace(land=1500, sea=1500, cost={})


def test_scatter_step_places_only_what_the_fake_catalog_offers(priors: Priors) -> None:
    ts = frozenset((x, y) for x in range(30) for y in range(24))
    zone = Zone(
        terrain_type=Terrain.GRASS,
        area=len(ts),
        centroid=(14.5, 11.5),
        tiles=sorted(ts),
        tiles_set=ts,
    )
    none = frozenset[tuple[int, int]]()
    plan_zone = PlanZone("grass", ts, (), none, none, none)
    ctx = ProviderRegistry()
    ctx.provide(ZonePlan({0: PlanLevel({1: plan_zone}, {})}, ()))
    ctx.provide(GameplayResult({0: {1: PlacedZone((), none, (), ts, ts, none)}}, {}, {}))
    ctx.provide(ZoneIndex(zone_records={0: [ZoneRecord(1, "grass", ts, ts, ts, ts)]}))
    ctx.provide(Segmentation({0: {1: zone}}, {0: label_zones({1: zone})}))
    map_state = MapState(size=30)
    catalog = FakeCatalog()
    step = ScatterStep(priors, 3, 30)
    step.inject(ctx)
    with contextlib.redirect_stdout(io.StringIO()):
        step.run(catalog, map_state)

    assert map_state.objs
    assert {o.kind for o in map_state.objs} <= {PILE.kind, "fake_random_resource"}
    assert ("candidates", Purpose.RESOURCE_PILE, "grass") in catalog.asked
