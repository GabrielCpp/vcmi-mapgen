"""`VcmiCatalog`: the `Catalog` port answered from the VCMI tables."""

import statistics
from collections.abc import Callable, Mapping, Sequence
from typing import final

from vcmi_mapgen.core.catalog import (
    ArmyBank,
    Crossing,
    HeroPace,
    ObjectSpec,
    PlacementContext,
    Trait,
)
from vcmi_mapgen.core.model import Footprint, Identity, Role
from vcmi_mapgen.core.model.artifact import ArtifactSet, ArtifactTier
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.vcmi import terrain as VT
from vcmi_mapgen.vcmi.catalog import decor as DC
from vcmi_mapgen.vcmi.catalog import objects as OB
from vcmi_mapgen.vcmi.catalog import roles as RO
from vcmi_mapgen.vcmi.catalog import tables as TB
from vcmi_mapgen.vcmi.content.enabled import BASE_GAME, EnabledSet
from vcmi_mapgen.vcmi.content.mods import NO_MODS, ModContent
from vcmi_mapgen.vcmi.content.objects import ModObject
from vcmi_mapgen.vcmi.tiles import THIN_DRAWABLE

_LAND_DECOR_CTXS = frozenset(
    {PlacementContext.BLOCKING_OBSTACLE, PlacementContext.NON_BLOCKING_DRESSING}
)
_WATER_DECOR_CTXS = frozenset({PlacementContext.BLOCKING_OBSTACLE, PlacementContext.WATER_OBJECT})


def _name(terrain: str | int) -> str:
    return terrain if isinstance(terrain, str) else VT.name_of(terrain)


def _bank_key(kind: str) -> tuple[str, int]:
    type_name, _cls, sub = OB.static_type(kind)
    return type_name or "", -1 if sub is None else sub


@final
class VcmiCatalog:
    """Each answer delegates to the table query of `vcmi.catalog.objects` or
    `vcmi.catalog.decor`, or names an animation of `vcmi.catalog.roles`. Decoration answers
    drop `DC.EXCLUDE_DECOR_TYPES`. Every pool and name list drops what the enabled set
    bans, by object type, subtype or animation, or by creature, artifact or spell name.
    Objects the enabled mods declare answer from ``mods`` and join each pool after the base
    game's."""

    def __init__(self, enabled: EnabledSet = BASE_GAME, mods: ModContent = NO_MODS) -> None:
        self.enabled = enabled
        self.mods = mods
        self._specs: dict[str, ObjectSpec | None] = {}
        self._stacks: dict[str, str] | None = None
        self._artifact_kinds: dict[str, ArtifactTier] | None = None
        self._upgraders: list[Identity] | None = None

    def _kept[T: Identity | str](self, items: list[T]) -> list[T]:
        if not self.enabled.banned:
            return items
        return [i for i in items if self._allows(i)]

    def _allows(self, item: Identity | str) -> bool:
        if isinstance(item, str):
            return self.enabled.allows(item)
        return self.enabled.allows(item.type, item.subtype, item.kind)

    def _sets(self, sets: Sequence[ArtifactSet]) -> list[ArtifactSet]:
        return [s for s in sets if self.enabled.allows(s.name, *s.parts)]

    def terrain_name(self, terrain: int) -> str:
        return VT.name_of(terrain)

    def identity_of(self, animation: str) -> Identity:
        entry = self.mods.object(animation)
        return OB.identity_of(animation) if entry is None else entry.identity

    def spec(self, kind: str) -> ObjectSpec | None:
        if kind not in self._specs:
            self._specs[kind] = self._spec(kind)
        return self._specs[kind]

    def _spec(self, kind: str) -> ObjectSpec | None:
        entry = self.mods.object(kind)
        if entry is not None:
            return self._mod_spec(entry) if self._allows(entry.identity) else None
        if not OB.has_animation(kind) or not self._allows(OB.identity_of(kind)):
            return None
        ident = OB.identity_of(kind)
        type_name = OB.static_type(kind)[0] or ident.type
        purpose = OB.purpose_of_type(type_name)
        return ObjectSpec(
            kind,
            purpose,
            ident.footprint,
            OB.is_blocking(kind),
            RO.context_of_type(type_name, purpose),
            RO.exclusion_of_type(type_name),
        )

    def _mod_spec(self, entry: ModObject) -> ObjectSpec:
        fp = entry.identity.footprint
        blocking = any(role.blocks for _, _, role in fp.cells)
        return ObjectSpec(
            entry.identity.kind,
            entry.purpose,
            fp,
            blocking,
            RO.context_of_type(entry.identity.type, entry.purpose),
            RO.exclusion_of_type(entry.identity.type),
        )

    def allowed_on(self, animation: str, terrain: str | int) -> bool:
        entry = self.mods.object(animation)
        if entry is None:
            return OB.allowed_on(animation, terrain)
        return entry.stands_on(_name(terrain))

    def candidates(self, purpose: str, terrain: str | int) -> list[Identity]:
        base = DC.pool(purpose, terrain)
        if self.mods.objects:
            base = [*base, *self.mods.pool(purpose, _name(terrain))]
        return self._kept(base)

    def context_of(self, kind: str) -> PlacementContext:
        spec = self.spec(kind)
        return PlacementContext.EXCLUDED if spec is None else spec.context

    def exclusion_reason(self, kind: str) -> str | None:
        spec = self.spec(kind)
        if spec is not None:
            return spec.exclusion
        return RO.exclusion_of_type(OB.static_type(kind)[0]) or RO.exclusion_of_type(kind)

    def _terrain_anims(self, terrain_name: str) -> set[str]:
        idx = OB.indexes()
        keys = set(OB.terrain_keys(terrain_name))
        anims = {
            a for (t_key, _p), items in idx.gameplay_by_tp.items() if t_key in keys for a in items
        }
        for k in keys:
            anims.update(idx.decor_by_terrain.get(k, ()))
        return anims

    def by_context(self, context: PlacementContext, terrain: str | int) -> list[Identity]:
        name = _name(terrain)
        seen = {a for a in self._terrain_anims(name) if self.context_of(a) is context}
        out = [OB.identity_of(a) for a in seen]
        for entry in self.mods.objects.values():
            anim = entry.identity.kind.lower()
            if anim not in seen and entry.stands_on(name) and self.context_of(anim) is context:
                seen.add(anim)
                out.append(entry.identity)
        out.sort(key=lambda i: i.kind)
        return self._kept(out)

    def decor(
        self, terrain: str | int, *, blocking: bool | None = None, max_cells: int | None = None
    ) -> list[Identity]:
        pool = [
            i
            for i in DC.decor_pool(terrain, blocking=blocking, max_cells=max_cells)
            if self.context_of(i.kind) in _LAND_DECOR_CTXS
        ]
        return self._kept(pool)

    def water_decor(self) -> list[Identity]:
        pool = [i for i in DC.decor_pool("water") if self.context_of(i.kind) in _WATER_DECOR_CTXS]
        return self._kept(pool)

    def decor_categories(self) -> list[str]:
        return DC.veg_categories()

    def decor_category(self, animation: str) -> str | None:
        if self.context_of(animation) not in _LAND_DECOR_CTXS:
            return None
        ci = DC.category_of(animation)
        return None if ci is None else DC.veg_categories()[ci]

    def mines_by_resource(self, terrain: str | int) -> dict[str, list[Identity]]:
        mines = OB.mines_by_resource(terrain)
        return {res: self._kept(ids) for res, ids in mines.items() if res not in RO.ABANDONED_MINES}

    def abandoned_mines(self, terrain: str | int) -> list[Identity]:
        mines = OB.mines_by_resource(terrain)
        ids = [i for res in sorted(RO.ABANDONED_MINES) for i in mines.get(res, [])]
        return sorted(self._kept(ids), key=lambda i: i.kind)

    def types_with(self, trait: Trait) -> tuple[str, ...]:
        return RO.TRAIT_TYPES[trait]

    def spells(self, level: int) -> list[str]:
        return self._kept(OB.spells_by_level(level))

    def heroes(self) -> list[str]:
        return self._kept(OB.heroes())

    def spell_level(self, spell: str) -> int:
        return OB.spell_level(spell) or 0

    def upgraders(self) -> list[Identity]:
        if self._upgraders is None:
            kinds = {anim for *_, anim in OB.iter_leaves() if self._is_upgrader(anim)}
            self._upgraders = self._kept([OB.identity_of(k) for k in sorted(kinds)])
        return self._upgraders

    def _is_upgrader(self, animation: str) -> bool:
        return OB.static_type(animation)[0] in TB.UPGRADER_TYPES

    def can_roll_late(self, kind: str) -> bool:
        if self.artifact_tier(kind) == "relic":
            return True
        type_name = OB.static_type(kind.lower())[0]
        return type_name in TB.LATE_ROLL_TYPES or type_name in TB.UPGRADER_TYPES

    def rolls_prize(self, kind: str) -> bool:
        return OB.static_type(kind.lower())[0] in TB.ROLLED_PRIZE_TYPES

    def pile_resource(self, kind: str) -> Resource | None:
        type_name, _cls, sub = OB.static_type(kind.lower())
        name = TB.RESOURCE.get(sub) if type_name == RO.PILE_TYPE and sub is not None else None
        return None if name is None else Resource(name)

    def pile_amounts(self) -> Mapping[Resource, tuple[int, ...]]:
        return {Resource(name): amounts for name, amounts in sorted(TB.PILE_AMOUNTS.items())}

    def mine_yield(self, kind: str) -> tuple[Resource, int] | None:
        type_name, _cls, sub = OB.static_type(kind.lower())
        name = TB.MINE_RES.get(sub) if type_name == RO.MINE_TYPE and sub is not None else None
        if name not in TB.MINE_YIELDS:
            return None
        return Resource(name), TB.MINE_YIELDS[name]

    def pickup_gold(self, kind: str) -> int:
        return TB.PICKUP_GOLD.get(OB.static_type(kind.lower())[0] or "", 0)

    def hero_gain(self, kind: str) -> int:
        return TB.HERO_GAIN.get(OB.static_type(kind.lower())[0] or "", 0)

    def garrison(self, kind: str) -> float:
        stacks = TB.GARRISON_BY_TYPE.get(OB.static_type(kind)[0] or "", ())
        if stacks:
            return float(self._strength(stacks))
        return self._bank_mean(kind, reward=False)

    def bank_army(self, kind: str) -> int:
        return round(self._bank_mean(kind, reward=True))

    def army_banks(self) -> list[ArmyBank]:
        kinds = sorted({anim for *_, anim in OB.iter_leaves() if self.bank_army(anim) > 0})
        return [
            ArmyBank(OB.identity_of(k), self.bank_army(k), TB.BANK_SHARE.get(_bank_key(k), 0.0))
            for k in kinds
        ]

    def _strength(self, stacks: TB.BankStacks) -> int:
        return sum(self.creature_strength(c) * n for c, n in stacks)

    def _bank_mean(self, kind: str, *, reward: bool) -> float:
        levels = TB.BANK_LEVELS.get(_bank_key(kind), ())
        total = sum(chance for chance, _guard, _reward in levels)
        if total <= 0:
            return 0.0
        worth = sum(
            chance * self._strength(paid if reward else guard) for chance, guard, paid in levels
        )
        return worth / total

    def artifacts(self, tier: ArtifactTier) -> list[str]:
        return self._kept(OB.artifacts_by_tier(tier))

    def artifact_sets(self) -> list[ArtifactSet]:
        sets = OB.artifact_set_table()
        return self._sets(sets) if self.enabled.banned else sets

    def artifact(self, name: str) -> Identity | None:
        return OB.artifact_pickup(name) if self.enabled.allows(name) else None

    def monsters(self, level: int) -> list[str]:
        return self._kept(OB.monsters_by_level(level))

    def creature_level(self, kind: str) -> int | None:
        type_name, _, sub = OB.static_type(kind)
        if type_name in RO.MONSTER_LEVELS:
            return RO.MONSTER_LEVELS[type_name]
        if type_name != RO.MONSTER_TYPE:
            return None
        creature = OB.identity_of(kind).subtype or TB.creature_ids().get(
            sub if sub is not None else -1, ""
        )
        for guard_level, animation in RO.DRAGON_GUARDS.items():
            if RO.DRAGON_CREATURES[animation] == creature:
                return guard_level
        level = TB.monster_levels().get(creature, 0)
        return level if level >= 1 else None

    def dwelling_level(self, kind: str) -> int | None:
        levels = [TB.monster_levels().get(c, 0) for c in OB.dwelling_creatures(kind)]
        top = max(levels, default=0)
        return top if top >= 1 else None

    def dwelling_faction(self, kind: str) -> str | None:
        factions = {TB.monster_factions().get(c) for c in OB.dwelling_creatures(kind)}
        faction = factions.pop() if len(factions) == 1 else None
        return None if faction in (None, "neutral") else faction

    def _bases(self, level: int) -> list[str]:
        factions = TB.monster_factions()
        found: dict[str, str] = {}
        for creature in self._kept(OB.monsters_by_level(level)):
            faction = factions.get(creature, "neutral")
            row = TB.creature_stats().get(creature)
            if faction == "neutral" or row is None:
                continue
            held = found.get(faction)
            if held is None or row["ai_value"] < TB.creature_stats()[held]["ai_value"]:
                found[faction] = creature
        return [found[f] for f in sorted(found)]

    def _level_of(self, kind: str) -> list[int] | None:
        lowered = kind.lower()
        if lowered in RO.RANDOM_DWELLINGS:
            return [RO.RANDOM_DWELLINGS.index(lowered) + 1]
        if lowered in (RO.RANDOM_DWELLING, RO.REFUGEE_CAMP):
            return list(range(1, 8))
        return None

    def _weekly(self, creature: str) -> int:
        row = TB.creature_stats().get(creature)
        return 0 if row is None else row["growth"] * row["ai_value"]

    def _mean_over(self, levels: list[int], per_creature: Callable[[str], int]) -> int:
        means = [
            statistics.fmean(per_creature(c) for c in self._bases(lv) or ["-"]) for lv in levels
        ]
        return round(statistics.fmean(means))

    def dwelling_week(self, kind: str) -> int:
        levels = self._level_of(kind)
        if levels is None:
            return sum(self._weekly(c) for c in OB.dwelling_creatures(kind))
        return self._mean_over(levels, self._weekly)

    def dwelling_one(self, kind: str) -> int:
        levels = self._level_of(kind)
        if levels is not None:
            return self._mean_over(levels, self.creature_strength)
        names = OB.dwelling_creatures(kind)
        top = max(names, key=lambda c: TB.monster_levels().get(c, 0), default=None)
        return 0 if top is None else self.creature_strength(top)

    def guard(self, level: int) -> Identity:
        for guard_level in range(min(int(level), max(RO.DRAGON_GUARDS)), 7, -1):
            animation = RO.DRAGON_GUARDS[guard_level]
            if self.enabled.allows(RO.DRAGON_CREATURES[animation]):
                return OB.identity_of(animation)
        return OB.identity_of(RO.RANDOM_MONSTERS[max(1, min(7, int(level))) - 1])

    def creature_name(self, creature: str) -> str:
        row = TB.creature_stats().get(creature)
        return creature if row is None else row["name"]

    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        if self._artifact_kinds is None:
            self._artifact_kinds = OB.artifact_kinds()
        return self._artifact_kinds.get(kind.lower())

    def creature_strength(self, creature: str) -> int:
        row = TB.creature_stats().get(creature)
        return 0 if row is None else row["ai_value"]

    def _stack_animations(self) -> dict[str, str]:
        if self._stacks is None:
            self._stacks = OB.monster_animations()
        return self._stacks

    def guard_creatures(self, level: int) -> list[str]:
        fixed = self._stack_animations()
        if level > 7:
            for guard_level in range(min(int(level), max(RO.DRAGON_GUARDS)), 7, -1):
                creature = RO.DRAGON_CREATURES[RO.DRAGON_GUARDS[guard_level]]
                if self.enabled.allows(creature):
                    return [creature]
            level = 7
        return [
            c for c in self.monsters(max(1, level)) if c in fixed and self.creature_strength(c) > 0
        ]

    def monster(self, creature: str) -> Identity:
        return OB.identity_of(self._stack_animations()[creature])

    def random_artifact(self, tier: ArtifactTier) -> Identity:
        return OB.identity_of(RO.RANDOM_ARTIFACT_BY_TIER[tier])

    def random_resource(self) -> Identity:
        return OB.identity_of(RO.RANDOM_RESOURCE)

    def random_town(self) -> Identity:
        return OB.identity_of(RO.RANDOM_TOWN)

    def random_dwelling(self, level: int | None) -> Identity:
        anim = RO.RANDOM_DWELLING if level is None else RO.RANDOM_DWELLINGS[level - 1]
        return OB.identity_of(anim)

    def portals(self) -> list[Identity]:
        return self._kept([OB.identity_of(a) for a in RO.PORTALS])

    def border_gates(self) -> list[tuple[Identity, Identity]]:
        return self._keyed(RO.BORDER_GATES)

    def border_guards(self) -> list[tuple[Identity, Identity]]:
        return self._keyed(RO.BORDER_GUARDS)

    def _keyed(self, kinds: tuple[tuple[str, str], ...]) -> list[tuple[Identity, Identity]]:
        pairs = [(OB.identity_of(g), OB.identity_of(k)) for g, k in kinds]
        return [(g, k) for g, k in pairs if self._allows(g) and self._allows(k)]

    def subterranean_gate(self) -> Identity:
        return OB.identity_of(RO.SUBTERRANEAN_GATE)

    def grail(self) -> Identity:
        return OB.identity_of(RO.GRAIL)

    def seat_gift(self) -> Identity:
        return OB.identity_of(RO.SEAT_GIFT)

    def quest_givers(self, terrain: str | int) -> list[Identity]:
        return sorted(
            (
                h
                for h in self.candidates(Purpose.QUEST_GATE, terrain)
                if h.type == RO.QUEST_GIVER_TYPE
            ),
            key=lambda h: h.kind,
        )

    def spell_scroll(self, spell: str) -> Identity:
        return Identity(
            type=RO.TRAIT_TYPES[Trait.SCROLL][0],
            subtype=spell,
            kind=RO.SPELL_SCROLL,
            footprint=Footprint.one(Role.VISIT),
        )

    def is_vanish(self, kind: str) -> bool:
        entry = self.mods.object(kind)
        return OB.is_vanish_type(OB.static_type(kind)[0] if entry is None else entry.identity.type)

    def crossing(self, kind: str) -> tuple[Crossing, int] | None:
        type_name, cls, sub = OB.static_type(kind)
        crossing = RO.CROSSINGS.get(type_name or "")
        if crossing is None or cls is None or sub is None:
            return None
        return crossing, cls * 256 + sub if crossing is Crossing.TELEPORT else sub

    def pace(self) -> HeroPace:
        table = TB.hero_pace()
        cost = {t: table["cost"][VT.name_of(t)] for t in Terrain if VT.name_of(t) in table["cost"]}
        return HeroPace(land=table["land"], sea=table["sea"], cost=cost)

    def thin_terrains(self) -> frozenset[Terrain]:
        return THIN_DRAWABLE
