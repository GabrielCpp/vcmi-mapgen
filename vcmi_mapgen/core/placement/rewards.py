"""The reward payloads: the pandoraBox an unguarded pickup carries and the seer hut's
quest and payout. One builder draws every reward from a tier and the catalog's creatures."""

import math
import random
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, Joiner, Quest, Reward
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
HUT_SCALED_MAX_POINTS = 8
HUT_EXPERIENCE_STEP = 500
HUT_EXPERIENCE_CAP = 5000
HUT_SCALED_EXPERIENCE_CAP = 25000
HUT_SCALE_FLOOR = 16000
ARMY_LEAST = 1000
JOIN_SHARE = 4
JOIN_MOST = 2900
JOIN_LEVELS = (1, 2, 3)
BOX_COUNT = 4
BOX_MOST = 6000
BOX_HEADS = (4, 60)
BOX_SHARE = 0.49
GUARD_GOLD_SHARE = 1.0
PRISON_ARMY_SHARE = 0.5
PRISON_ARMY = (6000, 12000)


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
    names = [
        n
        for n in sorted(catalog.artifacts(tier))
        if n not in used
        and (ident := catalog.artifact(n)) is not None
        and not is_late(catalog, ident.kind, None)
    ]
    return rng.choice(names) if names else None


def hut_pay(catalog: Catalog, rng: random.Random, owed: int, used: set[str]) -> Reward:
    """The reward of a hut bound to a seat that is owed ``owed`` hero power. It is a major
    artifact when ``owed`` is `POINT_POWER` over a major's power, else a minor one when what is
    left is `POINT_POWER` over a minor's, never a late prize or a name in ``used``,
    and the name joins ``used``. Then skill points and experience fill the remainder, scaling
    past `HUT_MAX_POINTS` and `HUT_EXPERIENCE_CAP` only when ``owed`` exceeds `HUT_SCALE_FLOOR`.
    The power of the reward stays within 300 of ``owed``."""
    rest = owed
    artifact = ""
    for tier in HUT_ARTIFACT_TIERS:
        if artifact or rest < ARTIFACT_POWER[tier] + POINT_POWER:
            continue
        artifact = _hut_artifact(catalog, rng, tier, used) or ""
        if artifact:
            used.add(artifact)
            rest -= ARTIFACT_POWER[tier]
    scaled = owed > HUT_SCALE_FLOOR
    return replace(_teach(rng, rest, scaled), artifact=artifact)


def _teach(rng: random.Random, owed: int, scaled: bool) -> Reward:
    max_points = (
        min(HUT_SCALED_MAX_POINTS, max(HUT_MAX_POINTS, owed // (2 * POINT_POWER)))
        if scaled
        else HUT_MAX_POINTS
    )
    exp_cap = HUT_SCALED_EXPERIENCE_CAP if scaled else HUT_EXPERIENCE_CAP
    rest = owed
    points = [0, 0, 0, 0]
    for _ in range(max(0, min(max_points, rest // POINT_POWER))):
        points[rng.randrange(4)] += 1
    rest -= POINT_POWER * sum(points)
    steps = round(max(0, rest) / EXPERIENCE_WEIGHT / HUT_EXPERIENCE_STEP)
    experience = min(exp_cap, steps * HUT_EXPERIENCE_STEP)
    a, d, p, k = points
    return Reward(experience=experience, primary=(a, d, p, k))


def teach_pay(rng: random.Random, owed: int) -> Reward:
    """A reward of ``owed`` hero power that hands over no artifact: up to `HUT_MAX_POINTS`
    skill points (scaling up to `HUT_SCALED_MAX_POINTS` when ``owed`` exceeds `HUT_SCALE_FLOOR`),
    each in a skill drawn by ``rng``, then the rest as experience in steps of
    `HUT_EXPERIENCE_STEP`."""
    return _teach(rng, owed, owed > HUT_SCALE_FLOOR)


@dataclass(frozen=True, slots=True)
class ArmyPay:
    """What a seat owed army strength is paid: reward boxes of creatures, the one stack that
    joins any hero for free and the banks whose reward is creatures."""

    boxes: tuple[Reward, ...] = ()
    joiner: Joiner | None = None
    banks: tuple[Identity, ...] = ()


def _heads(catalog: Catalog, creature: str, strength: float) -> int:
    return max(1, round(strength / catalog.creature_strength(creature)))


def _box_creature(catalog: Catalog, rng: random.Random, strength: float) -> str | None:
    """A creature of levels 1 to 7 whose count for ``strength`` falls in `BOX_HEADS`, drawn by
    ``rng`` from the sorted names, else the one whose count lies nearest that range."""
    least, most = BOX_HEADS
    names = sorted(
        c for pool in creatures_of(catalog).values() for c in pool if catalog.creature_strength(c)
    )
    if not names:
        return None
    gap = {c: max(least - (n := _heads(catalog, c, strength)), n - most, 0) for c in names}
    fits = [c for c in names if gap[c] == 0]
    return rng.choice(fits) if fits else min(names, key=lambda c: gap[c])


def army_stack(catalog: Catalog, rng: random.Random, strength: float) -> tuple[str, int] | None:
    """One stack of ``strength`` whose count falls in `BOX_HEADS` where a creature allows,
    None when the catalog has no creature with a strength."""
    creature = _box_creature(catalog, rng, strength)
    return None if creature is None else (creature, _heads(catalog, creature, strength))


def prison_army(catalog: Catalog, rng: random.Random) -> tuple[tuple[str, int], ...]:
    """The army a prison's hero brings: one stack drawn in `PRISON_ARMY` at
    `PRISON_ARMY_SHARE`, as in the corpus, where half the prisons hold a hero with an army,
    else none."""
    if rng.random() >= PRISON_ARMY_SHARE:
        return ()
    stack = army_stack(catalog, rng, rng.uniform(*PRISON_ARMY))
    return () if stack is None else (stack,)


def army_pay(catalog: Catalog, rng: random.Random, owed: int) -> ArmyPay:
    """The pay of a seat owed ``owed`` army strength. A stack that joins takes a quarter of it,
    at most `JOIN_MOST`, and none when that is under `ARMY_LEAST`. Its creature is drawn by
    ``rng`` among the creatures of levels `JOIN_LEVELS`. The rest goes into the fewest pieces
    that hold each to `BOX_MOST`, at most `BOX_COUNT`. Each piece but the last draws its
    carrier by its corpus share: a box at `BOX_SHARE` or a bank whose reward is worth no more
    than what is left. A bank pays its worth, and a box of one creature pays an equal part of
    what is left."""
    share = min(owed / JOIN_SHARE, JOIN_MOST)
    joiner = None
    pool = sorted(c for lv in JOIN_LEVELS for c in creatures_of(catalog)[lv])
    if share >= ARMY_LEAST and pool:
        creature = rng.choice(pool)
        joiner = Joiner(creature, _heads(catalog, creature, share))
    rest = owed - (0 if joiner is None else share)
    if rest <= 0:
        return ArmyPay((), joiner)
    banks = catalog.army_banks()
    boxes: list[Reward] = []
    taken: list[Identity] = []
    left = min(BOX_COUNT, math.ceil(rest / BOX_MOST))
    while left > 0 and rest >= ARMY_LEAST:
        fits = [b for b in banks if b.worth <= rest] if left > 1 else []
        bank = rng.choices([None, *fits], weights=[BOX_SHARE, *(b.share for b in fits)])[0]
        if bank is not None:
            taken.append(bank.identity)
            rest -= bank.worth
        else:
            part = rest / left
            stack = army_stack(catalog, rng, part)
            if stack is not None:
                boxes.append(Reward(creatures=(stack,)))
            rest -= part
        left -= 1
    return ArmyPay(tuple(boxes), joiner, tuple(taken))
