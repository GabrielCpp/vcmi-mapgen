"""The animations behind the object roles the core asks the catalog for: the editor's random
classes, the portals, the border gate colours, the subterranean gate and the spell scroll.

`RANDOM_MONSTERS` and `RANDOM_DWELLINGS` are indexed by level 1..7. `DRAGON_GUARDS` holds the
fixed neutral dragon stack that guards at each level above 7, the strongest last, and
`DRAGON_CREATURES` the creature each one is a stack of. `PORTALS` are two-way
monoliths whose one visit tile is their only solid cell, subtypes monolith1..4. Both ends
of a pair share the animation. Heroes III networks every end of one subtype, so a fifth
portal joins an existing network and stays reachable. `SUBTERRANEAN_GATE` has one
un-suffixed sprite.

`CROSSINGS` names the object types a route passes through rather than around. A teleport's
channel also carries its class, so a whirlpool never pairs with a monolith.
`MONSTER_LEVELS` gives the level of each random monster class, and `MONSTER_TYPE` is the
class of a fixed stack.

`VANISH_TYPES` names the object types that leave the map once a hero takes them. VCMI's
object configs flag them `removable` or give them a `removeObject` reward: pickups,
monsters, guards, boats, heroes and the scholar. Every other type lasts, and its visit
tile blocks."""

from vcmi_mapgen.core.catalog import Crossing, PlacementContext, Trait
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.model.purpose import VISIT_PURPOSES, Purpose

RANDOM_MONSTERS = tuple(f"avwmon{i}" for i in range(1, 8))
DRAGON_GUARDS: dict[int, str] = {8: "avwrust", 9: "avwcdrg", 10: "avwazure"}
DRAGON_CREATURES: dict[str, str] = {
    "avwrust": "rustDragon",
    "avwcdrg": "crystalDragon",
    "avwazure": "azureDragon",
}
RANDOM_ARTIFACT_BY_TIER: dict[ArtifactTier, str] = {
    "treasure": "avarnd1",
    "minor": "avarnd2",
    "major": "avarnd3",
    "relic": "avarnd4",
}
RANDOM_RESOURCE = "avtrndm0"
RANDOM_TOWN = "avcranx0"
RANDOM_DWELLING = "avrcgen0"
RANDOM_DWELLINGS = tuple(f"avrcgen{i}" for i in range(1, 8))
REFUGEE_CAMP = "avgrefg0"
PORTALS = ("avxmn2g0", "avxmn2o0", "avxmn2p0", "avxmn4b0")
BORDER_GATES = tuple((f"avxbgt{i}0", f"avxkey{i}0") for i in range(8))
BORDER_GUARDS = tuple((f"avxbor{i}0", f"avxkey{i}0") for i in range(8))
SUBTERRANEAN_GATE = "avtcave"
GRAIL = "avzgrail"
SEAT_GIFT = "avzevnt0"
CROSSINGS: dict[str, Crossing] = {
    "borderGate": Crossing.GATE,
    "borderGuard": Crossing.GATE,
    "questGuard": Crossing.BARRIER,
    "keymasterTent": Crossing.TENT,
    "monolithTwoWay": Crossing.TELEPORT,
    "whirlpool": Crossing.TELEPORT,
    "monolithOneWayEntrance": Crossing.ONE_WAY_IN,
    "monolithOneWayExit": Crossing.ONE_WAY_OUT,
    "subterraneanGate": Crossing.UNDERGROUND,
    "shipyard": Crossing.SHIPYARD,
    "boat": Crossing.BOAT,
    "garrisonHorizontal": Crossing.BARRIER,
    "garrisonVertical": Crossing.BARRIER,
}
MONSTER_TYPE = "monster"
PILE_TYPE = "resource"
MINE_TYPE = "mine"
MONSTER_LEVELS: dict[str, int] = {f"randomMonsterLevel{lv}": lv for lv in range(1, 8)}
SPELL_SCROLL = "ava0001"
QUEST_GIVER_TYPE = "seerHut"
ABANDONED_MINES = frozenset({"abandoned", "mine"})
VANISH_TYPES = frozenset(
    {
        "artifact",
        "randomArtifact",
        "randomArtifactTreasure",
        "randomArtifactMinor",
        "randomArtifactMajor",
        "randomArtifactRelic",
        "spellScroll",
        "resource",
        "randomResource",
        "monster",
        "randomMonster",
        *MONSTER_LEVELS,
        "pandoraBox",
        "questGuard",
        "borderGuard",
        "boat",
        "campfire",
        "flotsam",
        "seaChest",
        "shipwreckSurvivor",
        "treasureChest",
        "scholar",
        "oceanBottle",
        "event",
        "grail",
        "prison",
        "hero",
        "randomHero",
        "heroPlaceholder",
    }
)
TRAIT_TYPES: dict[Trait, tuple[str, ...]] = {
    Trait.REWARD_BOX: ("pandoraBox",),
    Trait.SCROLL: ("spellScroll",),
    Trait.SHIPYARD: ("shipyard",),
    Trait.ARTIFACT: ("artifact",),
    Trait.SPACED: ("magicWell", "warriorTomb"),
    Trait.LUCK: ("fountainOfFortune", "idolOfFortune"),
    Trait.MEAGER: ("leanTo", "wagon", "warriorTomb", "denOfThieves"),
    Trait.HERO_BOOST: ("learningStone", "gardenOfRevelation", "starAxis"),
    Trait.CHEST: ("treasureChest", "campfire", "pandoraBox"),
    Trait.ZONE_CHEST: ("scholar",),
    Trait.RANDOM_DWELLING: ("randomDwelling", "randomDwellingFaction", "randomDwellingLvl"),
}

EXCLUSION_REASONS: dict[str, str] = {
    "riverDelta": "requires river terrain which is not modelled",
    "event": "scenario narrative trigger (internal balance gifts placed directly)",
    "hero": "pre-placed scenario hero (skirmish maps spawn heroes at home towns)",
    "randomHero": "pre-placed random scenario hero (skirmish maps spawn heroes at home towns)",
    "heroPlaceholder": "campaign hero placeholder",
    "randomDwellingFaction": (
        "faction-locked random dwelling replaced by town-tied random dwellings"
    ),
    "marketOfTime": "cut vanilla H3 object (unimplemented in base game)",
}

CONTEXT_BY_TYPE: dict[str, PlacementContext] = {
    "sanctuary": PlacementContext.OPEN_VISITABLE,
    "altarOfSacrifice": PlacementContext.OPEN_VISITABLE,
    "tavern": PlacementContext.OPEN_VISITABLE,
    "tradingPost": PlacementContext.OPEN_VISITABLE,
    "tradingPostDUPLICATE": PlacementContext.OPEN_VISITABLE,
    "freelancersGuild": PlacementContext.OPEN_VISITABLE,
    "warMachineFactory": PlacementContext.OPEN_VISITABLE,
    "blackMarket": PlacementContext.CONTESTED_VISITABLE,
    "refugeeCamp": PlacementContext.CONTESTED_VISITABLE,
    "lighthouse": PlacementContext.MARITIME_SUPPORT,
    "garrisonHorizontal": PlacementContext.CHOKEPOINT_HORIZONTAL,
    "garrisonVertical": PlacementContext.CHOKEPOINT_VERTICAL,
    "questGuard": PlacementContext.QUEST_BARRIER,
    "borderGate": PlacementContext.KEY_BARRIER,
    "borderGuard": PlacementContext.KEY_BARRIER,
    "keymasterTent": PlacementContext.KEY_BARRIER,
    "seerHut": PlacementContext.QUEST_GIVER,
    "prison": PlacementContext.GUARDED_RESCUE,
    "monolithOneWayEntrance": PlacementContext.ONE_WAY_PORTAL,
    "monolithOneWayExit": PlacementContext.ONE_WAY_PORTAL,
    "monolithTwoWay": PlacementContext.TWO_WAY_PORTAL,
    "subterraneanGate": PlacementContext.TWO_WAY_PORTAL,
    "whirlpool": PlacementContext.TWO_WAY_PORTAL,
    "grail": PlacementContext.GRAIL,
    "artifact": PlacementContext.GUARDED_PICKUP,
    "randomArtifact": PlacementContext.GUARDED_PICKUP,
    "randomArtifactTreasure": PlacementContext.GUARDED_PICKUP,
    "randomArtifactMinor": PlacementContext.GUARDED_PICKUP,
    "randomArtifactMajor": PlacementContext.GUARDED_PICKUP,
    "randomArtifactRelic": PlacementContext.GUARDED_PICKUP,
    "spellScroll": PlacementContext.GUARDED_PICKUP,
    "pandoraBox": PlacementContext.GUARDED_PICKUP,
    "warriorTomb": PlacementContext.GUARDED_PICKUP,
    "resource": PlacementContext.OPEN_PICKUP,
    "randomResource": PlacementContext.OPEN_PICKUP,
    "treasureChest": PlacementContext.OPEN_PICKUP,
    "campfire": PlacementContext.OPEN_PICKUP,
    "scholar": PlacementContext.OPEN_PICKUP,
    "corpse": PlacementContext.OPEN_PICKUP,
    "wagon": PlacementContext.OPEN_PICKUP,
    "leanTo": PlacementContext.OPEN_PICKUP,
    "monster": PlacementContext.EXACT_FLOOR_GUARD,
    "randomMonster": PlacementContext.WILD_GUARD,
    **{t: PlacementContext.TIER_GUARD for t in MONSTER_LEVELS},
    "favorableWinds": PlacementContext.SEA_OVERLAY,
    "hole": PlacementContext.NON_BLOCKING_DRESSING,
    "lake": PlacementContext.INTERIOR_POND,
    "lakeDUPLICATE": PlacementContext.INTERIOR_POND,
    "frozenLake": PlacementContext.INTERIOR_POND,
    "shipyard": PlacementContext.WATER_OBJECT,
    "boat": PlacementContext.WATER_OBJECT,
    "flotsam": PlacementContext.WATER_OBJECT,
    "seaChest": PlacementContext.WATER_OBJECT,
    "shipwreckSurvivor": PlacementContext.WATER_OBJECT,
    "shipwreck": PlacementContext.WATER_OBJECT,
    "derelictShip": PlacementContext.WATER_OBJECT,
    "buoy": PlacementContext.WATER_OBJECT,
    "mermaids": PlacementContext.WATER_OBJECT,
    "sirens": PlacementContext.WATER_OBJECT,
    "oceanBottle": PlacementContext.WATER_OBJECT,
    "reef": PlacementContext.WATER_OBJECT,
    "kelp": PlacementContext.WATER_OBJECT,
    **{t: PlacementContext.EXCLUDED for t in EXCLUSION_REASONS},
}

_PURPOSE_CONTEXT: dict[Purpose, PlacementContext] = {
    Purpose.TOWN: PlacementContext.TOWN,
    Purpose.MINE: PlacementContext.MINE,
    Purpose.DWELLING: PlacementContext.DWELLING,
    Purpose.BANK: PlacementContext.BANK,
    Purpose.TERRAIN_MODIFIER: PlacementContext.LAND_OVERLAY,
    Purpose.DECORATION: PlacementContext.BLOCKING_OBSTACLE,
    **{p: PlacementContext.CORE_VISITABLE for p in (*VISIT_PURPOSES, Purpose.OBELISK)},
}


def context_of_type(type_name: str | None, purpose: Purpose | None) -> PlacementContext:
    """The placement context of a VCMI object type, falling back to its purpose."""
    if type_name is not None and type_name in CONTEXT_BY_TYPE:
        return CONTEXT_BY_TYPE[type_name]
    if purpose is not None and purpose in _PURPOSE_CONTEXT:
        return _PURPOSE_CONTEXT[purpose]
    return PlacementContext.EXCLUDED


EXCLUDED_ANIM_TYPES: dict[str, str] = {
    "avxmktt0": "marketOfTime",
    "ahrandom": "randomHero",
    **{f"ah{i:02d}_e": "hero" for i in range(16)},
    **{f"ah{i:02d}_": "hero" for i in range(16)},
}


def exclusion_of_type(type_name: str | None) -> str | None:
    """The explicit exclusion reason for a VCMI object type or excluded animation, or None."""
    if type_name is None:
        return None
    if type_name in EXCLUSION_REASONS:
        return EXCLUSION_REASONS[type_name]
    mapped = EXCLUDED_ANIM_TYPES.get(type_name.lower())
    return None if mapped is None else EXCLUSION_REASONS.get(mapped)
