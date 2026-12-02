"""The reward payloads: the pandoraBox an unguarded pickup carries and the seer hut's
quest and payout. One builder draws every reward from a tier and the catalog's creatures."""

import random
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import replace

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Quest, Reward
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.placement.late import is_late
from vcmi_mapgen.core.placement.power import (
    ARTIFACT_POWER,
    EXPERIENCE_WEIGHT,
    POINT_POWER,
)
from vcmi_mapgen.core.priors.effort import RewardTier

type Creatures = Mapping[int, Sequence[str]]

PANDORA_TIER = RewardTier(
    (45, 30, 25),
    (500, 1000, 1500, 2000, 3000, 5000),
    (1000, 1500, 2500, 5000, 7500, 10000),
    (3, 10),
    (2, 3),
)
SEERHUT_TIER = RewardTier(
    (35, 40, 25),
    (3000, 5000, 7500, 10000, 15000),
    (2500, 5000, 7500, 10000, 15000),
    (5, 20),
    (4, 5),
)

LEVELS = range(1, 8)
HUT_ARTIFACT_TIERS: tuple[ArtifactTier, ...] = ("major", "minor")
HUT_MAX_POINTS = 4
HUT_EXPERIENCE_STEP = 500
HUT_EXPERIENCE_CAP = 5000


def creatures_of(catalog: Catalog) -> dict[int, list[str]]:
    """The catalog's creatures of each level 1..7."""
    return {lv: catalog.monsters(lv) for lv in LEVELS}


def draw_reward(rng: random.Random, tier: RewardTier, creatures: Creatures) -> Reward:
    """The one reward builder: gold, experience or a creature stack of one of the tier's
    levels, drawn from `creatures` by level. A stack whose level has no creature pays the
    tier's experience instead. The pandoraBox of open ground draws at `PANDORA_TIER`. The seer
    hut draws a tier up at `SEERHUT_TIER` (VCMI's own RMG seer-hut samples pay in the
    5-figure XP / dozens-of-creatures range: a seer hut costs the hero a whole side-quest,
    not a five-second detour)."""
    flavor = rng.choices(("gold", "experience", "stack"), weights=tier.weights, k=1)[0]
    if flavor == "gold":
        return Reward(gold=rng.choice(tier.gold))
    pool = creatures.get(rng.choice(tier.levels), ()) if flavor == "stack" else ()
    if not pool:
        return Reward(experience=rng.choice(tier.experience))
    return Reward(creatures=((rng.choice(pool), rng.randint(*tier.creatures)),))


def pandora_reward(rng: random.Random, creatures: Creatures) -> Reward:
    """The pandoraBox's reward, drawn at `PANDORA_TIER`. A pandoraBox without one is legal
    but permanently empty."""
    return draw_reward(rng, PANDORA_TIER, creatures)


def seerhut_quest(rng: random.Random, artifact: str, creatures: Creatures) -> Quest:
    """A seer hut's quest: the hero must carry `artifact`, and receives a reward drawn at
    `SEERHUT_TIER`."""
    return Quest(artifact, draw_reward(rng, SEERHUT_TIER, creatures))


def _hut_artifact(
    catalog: Catalog, rng: random.Random, tier: ArtifactTier, used: AbstractSet[str]
) -> str | None:
    barred = {i.subtype for i in catalog.deciders()} | set(used)
    names = [
        n
        for n in sorted(catalog.artifacts(tier))
        if n not in barred
        and (ident := catalog.artifact(n)) is not None
        and not is_late(catalog, ident.kind, None)
    ]
    return rng.choice(names) if names else None


def hut_pay(catalog: Catalog, rng: random.Random, owed: int, used: set[str]) -> Reward:
    """The reward of a hut bound to a seat that is owed ``owed`` hero power. It is a major
    artifact when ``owed`` is `POINT_POWER` over a major's power, else a minor one when what is
    left is `POINT_POWER` over a minor's, never a decider, a late prize or a name in ``used``,
    and the name joins ``used``. Then up to `HUT_MAX_POINTS` skill points, each in a skill
    drawn by ``rng``, then the rest as experience in steps of `HUT_EXPERIENCE_STEP`. The
    power of the reward stays within 300 of ``owed``."""
    rest = owed
    artifact = ""
    for tier in HUT_ARTIFACT_TIERS:
        if artifact or rest < ARTIFACT_POWER[tier] + POINT_POWER:
            continue
        artifact = _hut_artifact(catalog, rng, tier, used) or ""
        if artifact:
            used.add(artifact)
            rest -= ARTIFACT_POWER[tier]
    return replace(teach_pay(rng, rest), artifact=artifact)


def teach_pay(rng: random.Random, owed: int) -> Reward:
    """A reward of ``owed`` hero power that hands over no artifact: up to `HUT_MAX_POINTS`
    skill points, each in a skill drawn by ``rng``, then the rest as experience in steps of
    `HUT_EXPERIENCE_STEP`, held to `HUT_EXPERIENCE_CAP`."""
    rest = owed
    points = [0, 0, 0, 0]
    for _ in range(max(0, min(HUT_MAX_POINTS, rest // POINT_POWER))):
        points[rng.randrange(4)] += 1
    rest -= POINT_POWER * sum(points)
    steps = round(max(0, rest) / EXPERIENCE_WEIGHT / HUT_EXPERIENCE_STEP)
    experience = min(HUT_EXPERIENCE_CAP, steps * HUT_EXPERIENCE_STEP)
    a, d, p, k = points
    return Reward(experience=experience, primary=(a, d, p, k))
