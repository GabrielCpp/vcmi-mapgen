"""The set dealer: how many sets a map carries, which complete sets fit the held slots, and
which slot takes which part."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model.artifact import TIERS, ArtifactSet, ArtifactTier
from vcmi_mapgen.core.steps.sets.slots import NO_HOME, Slot

QUOTA_AREA = 72 * 72
TIER_BAND: Mapping[ArtifactTier, int] = {
    "treasure": 1,
    "minor": 2,
    "major": 3,
    "relic": 4,
}


def set_quota(levels: int, size: int) -> int:
    """One set per 72x72 tiles over every level, at least one."""
    return max(1, round(levels * size * size / QUOTA_AREA))


def dealable(catalog: Catalog, water: bool) -> list[ArtifactSet]:
    """The sets whose every part the catalog places, without the water sets on a dry map."""
    return [
        s
        for s in catalog.artifact_sets()
        if (water or not s.water) and all(catalog.artifact(p) is not None for p in s.parts)
    ]


def tiers_of(catalog: Catalog) -> dict[str, ArtifactTier]:
    return {name: tier for tier in TIERS for name in catalog.artifacts(tier)}


def eligible_slots(slots: Sequence[Slot]) -> list[Slot]:
    """The slots a home reaches with a known artifact tier."""
    return [s for s in slots if s.home != NO_HOME and s.tier is not None]


def _fits(picked: ArtifactSet, free: Sequence[Slot], tiers: Mapping[str, ArtifactTier]) -> bool:
    need = Counter(tiers.get(p) for p in picked.parts)
    if None in need:
        return False
    have = Counter(s.tier for s in free)
    return all(have[t] >= n for t, n in need.items())


def _slot_key(
    slot: Slot, tier: ArtifactTier, taken: Mapping[int, int]
) -> tuple[int, int, int, int, int, tuple[int, int]]:
    effort_key = slot.effort if tier in ("treasure", "minor") else -slot.effort
    return (
        taken.get(slot.home, 0),
        abs(slot.band - TIER_BAND[tier]),
        effort_key,
        slot.home,
        slot.held.level,
        slot.held.tile,
    )


@dataclass(frozen=True, slots=True)
class Deal:
    """One set and the slot each of its parts goes to."""

    name: str
    parts: tuple[tuple[Slot, str], ...]


def deal_one(
    picked: ArtifactSet, free: Sequence[Slot], tiers: Mapping[str, ArtifactTier]
) -> Deal | None:
    """Assign each part of ``picked`` to a free slot of the same artifact tier, round-robin
    over the homes and preferring each tier's natural band. None when ``free`` cannot cover
    every part's tier."""
    rank = {t: i for i, t in enumerate(TIERS)}
    if any(p not in tiers for p in picked.parts):
        return None
    parts = sorted(picked.parts, key=lambda p: -rank[tiers[p]])
    remaining = list(free)
    taken: dict[int, int] = {}
    chosen: list[tuple[Slot, str]] = []
    for part in parts:
        tier: ArtifactTier = tiers[part]
        matching = [s for s in remaining if s.tier == tier]
        if not matching:
            return None
        slot = min(matching, key=lambda s, t=tier: _slot_key(s, t, taken))
        remaining.remove(slot)
        taken[slot.home] = taken.get(slot.home, 0) + 1
        chosen.append((slot, part))
    return Deal(picked.name, tuple(chosen))


@dataclass(frozen=True, slots=True)
class Dealer:
    """The sets the catalog places, each part's tier and the map's set quota."""

    sets: Sequence[ArtifactSet]
    tiers: Mapping[str, ArtifactTier]
    quota: int


def deal_sets(dealer: Dealer, slots: Sequence[Slot], rng: random.Random) -> list[Deal]:
    """Up to the quota of distinct sets, each drawn among those whose parts match the tiers
    of the eligible slots still free."""
    free = eligible_slots(slots)
    pool = sorted(dealer.sets, key=lambda s: s.name)
    deals: list[Deal] = []
    while len(deals) < dealer.quota:
        fits = [s for s in pool if _fits(s, free, dealer.tiers)]
        if not fits:
            break
        picked = rng.choice(fits)
        pool.remove(picked)
        deal = deal_one(picked, free, dealer.tiers)
        if deal is None:
            continue
        deals.append(deal)
        used = {slot for slot, _ in deal.parts}
        free = [s for s in free if s not in used]
    return deals
