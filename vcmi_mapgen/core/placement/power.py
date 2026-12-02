"""The power of a prize and the guard strength a hero meets to take it, in army strength."""

from collections.abc import Mapping

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Payload, Reward, Scroll
from vcmi_mapgen.core.model.artifact import ArtifactTier

ARTIFACT_POWER: Mapping[ArtifactTier, int] = {
    "treasure": 2000,
    "minor": 5000,
    "major": 10000,
    "relic": 20000,
}
SCROLL_POWER: Mapping[int, int] = {4: ARTIFACT_POWER["major"], 5: ARTIFACT_POWER["relic"]}
EXPERIENCE_WEIGHT = 1.2
FREE_BELOW = 1000
STEEP_FROM = 7500
GUARDED_FROM = 2000
BIG = 10000
SPLIT = 0.71


def power(catalog: Catalog, kind: str, payload: Payload | None) -> int:
    """The power of a prize, 0 for an object the rule gives none. An artifact, random or
    named, has its class's power. A scroll has the power of its spell's level. A box with a
    reward has its gold, 1.2 times its experience and the strength of its creatures."""
    tier = catalog.artifact_tier(kind)
    if tier is not None:
        return ARTIFACT_POWER[tier]
    if isinstance(payload, Reward):
        stacks = sum(catalog.creature_strength(c) * n for c, n in payload.creatures)
        return round(payload.gold + EXPERIENCE_WEIGHT * payload.experience + stacks)
    if isinstance(payload, Scroll):
        return SCROLL_POWER.get(catalog.spell_level(payload.spell), 0)
    return 0


def price(prize: float) -> float:
    """The guard strength a hero meets on the day they open a prize of this power: 0 for a
    prize that stays free, else the power less its free part plus the steep part again."""
    cost = max(0.0, prize - FREE_BELOW) + max(0.0, prize - STEEP_FROM)
    return cost if cost >= GUARDED_FROM else 0.0


def front_floor(prize: float) -> float:
    """The least strength a front stack has on its opening day to guard a prize of this power:
    the whole price for a small prize and `SPLIT` of it for a big one, so a stack of the
    own guard can make up the rest."""
    cost = price(prize)
    return SPLIT * cost if prize >= BIG else cost
