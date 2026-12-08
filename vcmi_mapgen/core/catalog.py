"""The `Catalog` port: every question the core asks about objects.

A step receives one `Catalog` in `run` and hands it to the functions that decide. Every
parameter and return is a core type. Lists come back in a fixed order, because every draw
depends on it. `vcmi.catalog.adapter.VcmiCatalog` is the production implementation.

`terrain_name` is transitional. The corpus priors are keyed by the VCMI terrain name until
`s24b` loads them as values keyed by `Terrain`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from vcmi_mapgen.core.model import Footprint, Identity
from vcmi_mapgen.core.model.artifact import ArtifactSet, ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.model.terrain import Terrain


@dataclass(frozen=True, slots=True)
class ArmyBank:
    """A bank whose reward is creatures: its identity, the army strength its reward is worth on
    average and how many of it a corpus level of 144 by 144 tiles holds."""

    identity: Identity
    worth: int
    share: float


class Trait(StrEnum):
    """A kind of object some decision singles out. The catalog says which object types
    carry each trait, so the core never names a type.

    `REWARD_BOX` draws a reward when placed. `SCROLL` carries the spell its subtype names.
    `SHIPYARD` builds boats. `ARTIFACT` is one artifact pickup. `SPACED` keeps a distance
    from its twins in pockets. `LUCK` stays out of the loot fill. `MEAGER` is a pickup too
    poor for an artifact slot. `HERO_BOOST` strengthens the visiting hero. `CHEST` and
    `ZONE_CHEST` are the chest kinds, the second drawn only in loot zones.
    `RANDOM_DWELLING` resolves to a dwelling of the town it is tied to."""

    REWARD_BOX = "reward_box"
    SCROLL = "scroll"
    SHIPYARD = "boat_builder"
    ARTIFACT = "artifact_pickup"
    SPACED = "spaced"
    LUCK = "luck"
    MEAGER = "meager"
    HERO_BOOST = "hero_boost"
    CHEST = "chest"
    ZONE_CHEST = "zone_chest"
    RANDOM_DWELLING = "random_dwelling"


class Crossing(StrEnum):
    """What an object does to a route that meets it. `GATE` lets through a hero who holds
    the key of its channel, and `TENT` hands that key. `TELEPORT` sends the hero to another
    end of its channel. `ONE_WAY_IN` sends the hero to a `ONE_WAY_OUT` of its channel.
    `UNDERGROUND` joins the nearest gate on the other level. `SHIPYARD` builds a boat on the
    water beside it, and `BOAT` is one already afloat."""

    GATE = "gate"
    TENT = "tent"
    TELEPORT = "teleport"
    ONE_WAY_IN = "one_way_in"
    ONE_WAY_OUT = "one_way_out"
    UNDERGROUND = "underground"
    SHIPYARD = "boat_builder"
    BOAT = "afloat"
    BARRIER = "barrier"


class PlacementContext(StrEnum):
    """The domain placement context an object kind belongs to. Every object kind in the catalog
    maps to exactly one context, or to `EXCLUDED` with an explicit reason."""

    TOWN = "ctx_town"
    MINE = "ctx_mine"
    DWELLING = "ctx_dwelling"
    BANK = "ctx_bank"
    CORE_VISITABLE = "ctx_core_visitable"
    OPEN_VISITABLE = "ctx_open_visitable"
    CONTESTED_VISITABLE = "ctx_contested_visitable"
    MARITIME_SUPPORT = "ctx_maritime_support"
    CHOKEPOINT_HORIZONTAL = "ctx_chokepoint_horizontal"
    CHOKEPOINT_VERTICAL = "ctx_chokepoint_vertical"
    QUEST_BARRIER = "ctx_quest_barrier"
    KEY_BARRIER = "ctx_key_barrier"
    QUEST_GIVER = "ctx_quest_giver"
    GUARDED_RESCUE = "ctx_guarded_rescue"
    ONE_WAY_PORTAL = "ctx_one_way_portal"
    TWO_WAY_PORTAL = "ctx_two_way_portal"
    GUARDED_PICKUP = "ctx_guarded_pickup"
    OPEN_PICKUP = "ctx_open_pickup"
    TIER_GUARD = "ctx_tier_guard"
    EXACT_FLOOR_GUARD = "ctx_exact_floor_guard"
    WILD_GUARD = "ctx_wild_guard"
    LAND_OVERLAY = "ctx_land_overlay"
    SEA_OVERLAY = "ctx_sea_overlay"
    NON_BLOCKING_DRESSING = "ctx_non_blocking_dressing"
    BLOCKING_OBSTACLE = "ctx_blocking_obstacle"
    INTERIOR_POND = "ctx_interior_pond"
    WATER_OBJECT = "ctx_water_object"
    GRAIL = "ctx_grail"
    EXCLUDED = "ctx_excluded"


@dataclass(frozen=True, slots=True)
class HeroPace:
    """How far the slowest starting hero moves: its movement points per day on land and at
    sea, and what one straight step costs on each terrain it can cross."""

    land: int
    sea: int
    cost: Mapping[Terrain, int]


@dataclass(frozen=True, slots=True)
class ObjectSpec:
    """What the catalog knows about one object kind: the purpose it is placed for, its
    footprint, whether it blocks movement, its placement context and any exclusion reason."""

    kind: str
    purpose: Purpose | None
    footprint: Footprint
    blocking: bool
    context: PlacementContext = PlacementContext.EXCLUDED
    exclusion: str | None = None


class Catalog(Protocol):
    def terrain_name(self, terrain: int) -> str:
        """The key the corpus priors use for a terrain, or "" for an unknown code."""
        ...

    def identity_of(self, animation: str) -> Identity:
        """The identity of one animation."""
        ...

    def spec(self, kind: str) -> ObjectSpec | None:
        """The spec of one object kind, or None when the catalog does not know it."""
        ...

    def allowed_on(self, animation: str, terrain: str | int) -> bool:
        """Whether an animation may stand on a terrain."""
        ...

    def candidates(self, purpose: str, terrain: str | int) -> list[Identity]:
        """The objects serving a purpose that may stand on a terrain."""
        ...

    def context_of(self, kind: str) -> PlacementContext:
        """The domain placement context of one object kind."""
        ...

    def exclusion_reason(self, kind: str) -> str | None:
        """Why an excluded object kind is never placed, or None when it is not excluded."""
        ...

    def by_context(self, context: PlacementContext, terrain: str | int) -> list[Identity]:
        """The objects belonging to a placement context that may stand on a terrain."""
        ...

    def decor(
        self, terrain: str | int, *, blocking: bool | None = None, max_cells: int | None = None
    ) -> list[Identity]:
        """The decoration candidates for a terrain, water features left out."""
        ...

    def water_decor(self) -> list[Identity]:
        """The decoration that stands on water: rocks, reefs and kelp."""
        ...

    def decor_categories(self) -> list[str]:
        """Every decoration category, water features included."""
        ...

    def decor_category(self, animation: str) -> str | None:
        """The decoration category of an animation, or None when it is not decoration or is a
        water feature."""
        ...

    def mines_by_resource(self, terrain: str | int) -> dict[str, list[Identity]]:
        """The mine identities on a terrain, grouped by the resource they yield. Abandoned
        mines yield no fixed resource and are left out."""
        ...

    def abandoned_mines(self, terrain: str | int) -> list[Identity]:
        """The abandoned mine identities on a terrain, by kind."""
        ...

    def types_with(self, trait: Trait) -> tuple[str, ...]:
        """The object types that carry a trait, in the catalog's order."""
        ...

    def spells(self, level: int) -> list[str]:
        """The spells of one mage-guild level, sorted."""
        ...

    def heroes(self) -> list[str]:
        """The standard hero identifiers that may occupy a prison, sorted."""
        ...

    def spell_level(self, spell: str) -> int:
        """The mage-guild level of the named spell, 0 when the catalog does not know it."""
        ...

    def upgraders(self) -> Sequence[Identity]:
        """The places that upgrade the army of a visiting hero, sorted by kind."""
        ...

    def can_roll_late(self, kind: str) -> bool:
        """Whether ``kind`` can grant a late-tier reward (relic, upgrader, untiered relic roll)."""
        ...

    def rolls_prize(self, kind: str) -> bool:
        """Whether the game rolls what ``kind`` pays when the match starts, so the map prices
        it by its `hero_gain`, the worth of the roll, and not by its best outcome."""
        ...

    def pile_resource(self, kind: str) -> Resource | None:
        """The resource a fixed resource pile gives. None for the random pile and for any kind
        that is not a pile."""
        ...

    def pile_amounts(self) -> Mapping[Resource, tuple[int, ...]]:
        """The plain amounts the game rolls for a pile of each resource, in the units the map
        file writes for a fixed pile, so gold is 500, 600 up to 1000."""
        ...

    def mine_yield(self, kind: str) -> tuple[Resource, int] | None:
        """The resource a mine yields and the amount it yields each day. None for an
        abandoned mine and for any kind that is not a mine."""
        ...

    def pickup_gold(self, kind: str) -> int:
        """The gold a pickup pays on the mean when the game rolls it, 0 for any other kind."""
        ...

    def hero_gain(self, kind: str) -> int:
        """The hero power one visit of a place gives, in army strength, 0 for any other kind."""
        ...

    def garrison(self, kind: str) -> float:
        """The army strength of the guard a place keeps inside itself, 0.0 when it keeps none.
        A bank keeps the guard of its levels on average. `kind` is the object kind a placed
        object carries."""
        ...

    def bank_army(self, kind: str) -> int:
        """The army strength of the creatures a bank of `kind` rewards on average, 0 for an
        object that rewards none."""
        ...

    def army_banks(self) -> list[ArmyBank]:
        """The banks whose reward is creatures, sorted by kind."""
        ...

    def artifacts(self, tier: ArtifactTier) -> list[str]:
        """The artifacts of one rarity tier, sorted."""
        ...

    def artifact_sets(self) -> list[ArtifactSet]:
        """The combined artifacts whose parts all carry a rarity tier, by name."""
        ...

    def artifact(self, name: str) -> Identity | None:
        """The pickup that places one named artifact, or None when the catalog has none."""
        ...

    def monsters(self, level: int) -> list[str]:
        """The creatures of one town tier, sorted."""
        ...

    def creature_level(self, kind: str) -> int | None:
        """The guard level of a monster stack, 1..7 for a random one and for a fixed stack of a
        town creature, 8..10 for a fixed neutral dragon stack, or None when the kind is no
        monster or a random monster of any level."""
        ...

    def dwelling_level(self, kind: str) -> int | None:
        """The highest creature level a fixed dwelling recruits, unclamped, so a dragon
        dwelling reads above 7. None when the kind recruits no known creature."""
        ...

    def dwelling_faction(self, kind: str) -> str | None:
        """The town faction that recruits every creature a fixed dwelling recruits. None
        when one of them is neutral or unknown, or the dwelling's creatures span towns."""
        ...

    def dwelling_week(self, kind: str) -> int:
        """The army strength a dwelling offers each week: the sum over its creatures of weekly
        growth times `creature_strength`. A random dwelling of one level is the mean over the
        town factions of the base creature of that level, the one of least strength, and the
        random dwelling of any level the mean over levels 1 to 7. 0 for a kind that recruits no
        known creature."""
        ...

    def dwelling_one(self, kind: str) -> int:
        """The strength of one creature of the dwelling's top level, by the same means as
        `dwelling_week`, 0 where unknown."""
        ...

    def guard(self, level: int) -> Identity:
        """The random monster of a strength level 1..7, a fixed neutral dragon stack above,
        clamped to the levels the catalog has. Its footprint is the one every fixed stack of
        the level shares, so placement probes it."""
        ...

    def creature_name(self, creature: str) -> str:
        """The plural name of a creature, or its id when the catalog knows no name."""
        ...

    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        """The rarity class of the artifact whose object kind is `kind`, a random artifact or a
        named one, case-insensitive. None for a kind that is no classed artifact."""
        ...

    def creature_strength(self, creature: str) -> int:
        """The strength of one head of a creature by name, the game's AI value, or 0 when the
        catalog does not know it."""
        ...

    def guard_creatures(self, level: int) -> list[str]:
        """The creatures that may stand guard at a guard level, sorted: the town creatures of
        tier 1..7 that have a fixed stack and a strength, or the one neutral dragon `guard`
        names for a level above 7, clamped to the levels the catalog has."""
        ...

    def monster(self, creature: str) -> Identity:
        """The fixed stack of one creature: object type `monster`, subtype the creature."""
        ...

    def random_artifact(self, tier: ArtifactTier) -> Identity:
        """The random artifact of a rarity tier. `relic` is the one top tier."""
        ...

    def random_resource(self) -> Identity:
        """The random resource pile."""
        ...

    def random_town(self) -> Identity:
        """The random town."""
        ...

    def random_dwelling(self, level: int | None) -> Identity:
        """The random dwelling of a creature level 1..7, or of any level for None."""
        ...

    def portals(self) -> list[Identity]:
        """The two-way portal kinds, in pairing order."""
        ...

    def border_gates(self) -> list[tuple[Identity, Identity]]:
        """The border gate and its keymaster tent, one pair per key colour, in colour order."""
        ...

    def border_guards(self) -> list[tuple[Identity, Identity]]:
        """The one-tile border guard that vanishes once opened and its keymaster tent, one pair
        per key colour, in colour order."""
        ...

    def subterranean_gate(self) -> Identity:
        """The gate that joins the surface to the underground."""
        ...

    def grail(self) -> Identity:
        """The marker that names the tile the grail lies under."""
        ...

    def seat_gift(self) -> Identity:
        """The unseen walk-on marker that pays one seat."""
        ...

    def quest_givers(self, terrain: str | int) -> list[Identity]:
        """The kinds that can hold a quest on a terrain, in animation order."""
        ...

    def spell_scroll(self, spell: str) -> Identity:
        """The spell scroll that carries one spell."""
        ...

    def crossing(self, kind: str) -> tuple[Crossing, int] | None:
        """The crossing an object kind makes and the channel that pairs its ends, or None
        when a route walks around it."""
        ...

    def is_vanish(self, kind: str) -> bool:
        """True when an object kind leaves the map once a hero takes it. A kind that lasts
        blocks its visit tile, and a hero visits it from a neighbouring tile."""
        ...

    def pace(self) -> HeroPace:
        """How far the slowest starting hero moves in a day."""
        ...

    def thin_terrains(self) -> frozenset[Terrain]:
        """The terrains whose tile art can draw a strip one tile wide. Despeckle erodes
        thin strips of every other terrain."""
        ...
