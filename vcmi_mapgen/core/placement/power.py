"""The power of a prize and the guard strength a hero meets to take it, in army strength."""

from collections.abc import Mapping

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Guard, Joiner, Payload, Prison, Reward, Scroll
from vcmi_mapgen.core.model.artifact import ArtifactTier

ARTIFACT_POWER: Mapping[ArtifactTier, int] = {
    "treasure": 2000,
    "minor": 5000,
    "major": 10000,
    "relic": 20000,
}
SCROLL_POWER: Mapping[int, int] = {4: ARTIFACT_POWER["major"], 5: ARTIFACT_POWER["relic"]}
EXPERIENCE_WEIGHT = 1.2
PRISON_BASE = 2500
POINT_POWER = 1500
SPELL_POWER = 500
FREE_BELOW = 1000
STEEP_FROM = 7500
GUARDED_FROM = 2000
BIG = 10000
SPLIT = 0.71


def hero_power(catalog: Catalog, reward: Reward) -> int:
    """The power of what a reward does for the hero: 1.2 times its experience, `POINT_POWER`
    for each primary skill point, the class power of its artifact and `SPELL_POWER` for each
    level of each spell it teaches."""
    spells = sum(catalog.spell_level(s) for s in reward.spells)
    return round(
        EXPERIENCE_WEIGHT * reward.experience
        + POINT_POWER * sum(reward.primary)
        + artifact_power(catalog, reward.artifact)
        + SPELL_POWER * spells
    )


def artifact_power(catalog: Catalog, name: str) -> int:
    """The class power of the named artifact, 0 for "" and for a name with no class."""
    found = catalog.artifact(name) if name else None
    tier = None if found is None else catalog.artifact_tier(found.kind)
    return 0 if tier is None else ARTIFACT_POWER[tier]


def power(catalog: Catalog, kind: str, payload: Payload | None) -> int:
    """The power of a prize, 0 for an object the rule gives none. An artifact, random or
    named, has its class's power. A scroll has the power of its spell's level. A box with a
    reward has its gold, 1.2 times its experience and the strength of its creatures. A joining stack
    has the strength of its creatures. A guard has the gold and the artifact class power of the
    treasure it carries. A prison has its base, its hero's experience and the strength of its
    army. A prize the game rolls has the worth of its roll."""
    tier = catalog.artifact_tier(kind)
    if tier is not None:
        return ARTIFACT_POWER[tier]
    if isinstance(payload, Joiner):
        return catalog.creature_strength(payload.creature) * payload.count
    if isinstance(payload, Reward):
        stacks = sum(catalog.creature_strength(c) * n for c, n in payload.creatures)
        return round(payload.gold + stacks) + hero_power(catalog, payload)
    if isinstance(payload, Scroll):
        return SCROLL_POWER.get(catalog.spell_level(payload.spell), 0)
    if isinstance(payload, Guard):
        return payload.gold + artifact_power(catalog, payload.artifact)
    if isinstance(payload, Prison):
        army = sum(catalog.creature_strength(c) * n for c, n in payload.army)
        return PRISON_BASE + round(EXPERIENCE_WEIGHT * payload.experience) + army
    if payload is None and catalog.rolls_prize(kind):
        return catalog.hero_gain(kind)
    return 0


def dwelling_power(catalog: Catalog, kind: str) -> int:
    """The army strength a dwelling of `kind` offers each week, 0 for an object that recruits no
    known creature."""
    return catalog.dwelling_week(kind)


def price(prize: float) -> float:
    """The guard strength a hero meets on the day they open a prize of this power: 0 for a
    prize that stays free, else the power less its free part plus the steep part again."""
    cost = max(0.0, prize - FREE_BELOW) + max(0.0, prize - STEEP_FROM)
    return cost if cost >= GUARDED_FROM else 0.0


def guard_floor(catalog: Catalog, kind: str, payload: Payload | None) -> float:
    """The least strength the guard in front of a prize stands at: `front_floor` of its power,
    0 for an artifact, which keeps its guard on itself."""
    if catalog.artifact_tier(kind) is not None:
        return 0.0
    return front_floor(power(catalog, kind, payload))


def front_floor(prize: float) -> float:
    """The least strength a front stack has on its opening day to guard a prize of this power:
    the whole price for a small prize and `SPLIT` of it for a big one, so a stack of the
    own guard can make up the rest."""
    cost = price(prize)
    return SPLIT * cost if prize >= BIG else cost
