"""How many gameplay objects the whole map holds: one count per group of families, each by
the rule the group rules choose, times a density multiplier, then per family by the corpus
count of each family the map can offer.

The towns follow their corpus curve over the map's land area and player count, the resource
mines theirs over its land area. The weekly producers follow each producer's per-terrain
corpus rate when the catalog and terrains are given, and the mine rate per tile times their
corpus share otherwise. Every other purpose follows the corpus curve of each of its
families when the corpus fitted one for every family it offers, and its own corpus rate per
tile otherwise."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model.purpose import VISIT_PURPOSES, Purpose
from vcmi_mapgen.core.placement.context import context_count
from vcmi_mapgen.core.placement.intensity import density, poisson, spread_factor, stoch_round
from vcmi_mapgen.core.priors.counts import CountCurve, FamilyCurves
from vcmi_mapgen.core.priors.gameplay import TerrainStats
from vcmi_mapgen.core.reading.families import TOP_LEVEL, dwelling_family, mine_family
from vcmi_mapgen.core.reading.mines import RESOURCE_MINES, MapMeasure
from vcmi_mapgen.core.reading.supply import SUPPLY

CONTEXT_VISITABLES: tuple[PlacementContext, ...] = (
    PlacementContext.OPEN_VISITABLE,
    PlacementContext.CONTESTED_VISITABLE,
    PlacementContext.MARITIME_SUPPORT,
    PlacementContext.GUARDED_PICKUP,
    PlacementContext.GUARDED_RESCUE,
)

MARITIME_RATE_BOOST = 4.5
RESCUE_RATE_BOOST = 2.0

RANKS: tuple[str, ...] = (
    Purpose.TOWN,
    Purpose.MINE,
    Purpose.DWELLING,
    Purpose.BANK,
    *VISIT_PURPOSES,
    *CONTEXT_VISITABLES,
)

Grounds = Sequence[tuple[int, TerrainStats]]
NO_FITS = FamilyCurves()
Corpus = Mapping[str, Sequence[int]]


class CountRule(Protocol):
    def expected(self) -> float:
        """The objects a group should hold on the map, before the density multiplier."""
        ...

    def draw(self, rng: random.Random, mean: float, scale: float, /) -> int:
        """One map's count of a group whose mean count is ``mean``, its corpus spread times
        ``scale``."""
        ...


@dataclass(frozen=True, slots=True)
class RateRule:
    """Each terrain's area times its corpus rate per tile of ``purpose``, times ``share``."""

    grounds: Grounds
    purpose: str
    share: float = 1.0

    def expected(self) -> float:
        rate = sum(area * density(st).get(self.purpose, 0.0) for area, st in self.grounds)
        return rate * self.share

    def draw(self, rng: random.Random, mean: float, _scale: float, /) -> int:
        return stoch_round(rng, mean)


@dataclass(frozen=True, slots=True)
class CurveRule:
    """A count curve at the map's measure."""

    curve: CountCurve
    measure: MapMeasure

    def expected(self) -> float:
        return self.curve.expected(self.measure.land, self.measure.players)

    def draw(self, rng: random.Random, mean: float, scale: float, /) -> int:
        factored = mean * spread_factor(rng, self.curve.spread_at(self.measure.land) * scale)
        if self.curve.poisson and scale > 0:
            return poisson(rng, factored)
        return stoch_round(rng, factored)


@dataclass(frozen=True, slots=True)
class ProducerRateRule:
    """Each terrain's area times its corpus rate per tile of one weekly producer."""

    grounds: Grounds
    terrains: Sequence[str]
    catalog: Catalog
    resource: str

    def expected(self) -> float:
        total = 0.0
        for (area, st), terrain in zip(self.grounds, self.terrains, strict=True):
            if st.tiles > 0:
                ids = self.catalog.mines_by_resource(terrain).get(self.resource, ())
                if ids:
                    weights = st.anim_w.get(str(Purpose.MINE), {})
                    count = sum(weights.get(i.kind.lower(), 0) for i in ids)
                    total += area * count / st.tiles
        return total

    def draw(self, rng: random.Random, mean: float, _scale: float, /) -> int:
        return stoch_round(rng, mean)


@dataclass(frozen=True, slots=True)
class ContextRateRule:
    """Each terrain's area times its corpus rate per tile of ``context``."""

    grounds: Grounds
    terrains: Sequence[str]
    catalog: Catalog
    context: PlacementContext

    def expected(self) -> float:
        total = 0.0
        for (area, st), terrain in zip(self.grounds, self.terrains, strict=True):
            if st.tiles > 0:
                if self.context is PlacementContext.GUARDED_PICKUP:
                    count = sum(
                        st.anim_w.get(str(Purpose.REWARD_PICKUP), {}).get(i.kind.lower(), 0)
                        for i in self.catalog.by_context(self.context, terrain)
                        if any(r.blocks for _dx, _dy, r in i.footprint.cells)
                    )
                else:
                    count = context_count(self.catalog, self.context, terrain, st)
                total += area * count / st.tiles
        if self.context is PlacementContext.MARITIME_SUPPORT:
            total *= MARITIME_RATE_BOOST
        elif self.context is PlacementContext.GUARDED_RESCUE:
            total *= RESCUE_RATE_BOOST
        return total

    def draw(self, rng: random.Random, mean: float, _scale: float, /) -> int:
        return stoch_round(rng, mean)


@dataclass(frozen=True, slots=True)
class Group:
    """Families counted by one rule, less ``per_town`` objects for each town on the map."""

    families: tuple[str, ...]
    rule: CountRule
    per_town: int = 0


@dataclass(frozen=True, slots=True)
class MapCount:
    """What the group rules read of a map: its terrain areas with their corpus statistics,
    its measure, the mine resources it offers, and the corpus count of each family."""

    grounds: Grounds
    measure: MapMeasure
    resources: Sequence[str]
    corpus: Corpus
    catalog: Catalog | None = None
    terrains: Sequence[str] = ()
    contexts: Sequence[PlacementContext] = ()

    def weight(self, families: Sequence[str]) -> float:
        return float(sum(sum(self.corpus.get(f, ())) for f in families))


def split(n: int, weights: Mapping[str, float]) -> dict[str, int]:
    """``n`` split over the keys of ``weights`` by largest remainder, the earlier key first
    on a tie. Equal weights stand in when every weight is zero."""
    keys = list(weights)
    if not keys:
        return {}
    total = sum(weights.values())
    shares = [weights[k] / total if total > 0 else 1 / len(keys) for k in keys]
    quotas = [n * s for s in shares]
    out = [int(q) for q in quotas]
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - out[i]), i))
    for i in order[: n - sum(out)]:
        out[i] += 1
    return dict(zip(keys, out, strict=True))


def purpose_families(purpose: str) -> tuple[str, ...]:
    """The families of a purpose other than the mines: one per dwelling level 0..7, the
    purpose itself otherwise."""
    if purpose == Purpose.DWELLING:
        return tuple(dwelling_family(n) for n in range(TOP_LEVEL + 1))
    return (purpose,)


def _purpose_groups(purpose: str, count: MapCount, families: FamilyCurves) -> list[Group]:
    offered = purpose_families(purpose)
    curves = {f: families.curve(f) for f in offered if count.weight([f]) > 0}
    if not curves or any(c is None for c in curves.values()):
        return [Group(offered, RateRule(count.grounds, purpose))]
    return [Group((f,), CurveRule(c, count.measure)) for f, c in curves.items() if c is not None]


def group_rules(
    mines: CountCurve,
    towns: CountCurve,
    count: MapCount,
    families: FamilyCurves = NO_FITS,
) -> list[Group]:
    """Every group in drawing order, each with the rule that counts it. A purpose whose
    every corpus family has a curve in ``families`` counts each family by its curve."""
    offered = [mine_family(r) for r in sorted(count.resources)]
    supplied = {mine_family(r) for r in SUPPLY}
    mines_of = {mine_family(r) for r in RESOURCE_MINES}
    resource = tuple(f for f in offered if f in mines_of and f not in supplied)
    producer_res = tuple(r for r in sorted(count.resources) if mine_family(r) not in mines_of)
    producers = tuple(mine_family(r) for r in producer_res)
    weight = count.weight(offered)
    share = count.weight(producers) / weight if weight > 0 else 0.0
    if count.catalog is not None and count.terrains:
        producer_groups = [
            Group(
                (mine_family(r),),
                ProducerRateRule(count.grounds, count.terrains, count.catalog, r),
            )
            for r in producer_res
        ]
    else:
        producer_groups = [Group(producers, RateRule(count.grounds, Purpose.MINE, share))]
    others = [
        p for p in RANKS if p not in (Purpose.TOWN, Purpose.MINE) and p not in CONTEXT_VISITABLES
    ]
    ctx_groups = (
        [
            Group((str(ctx),), ContextRateRule(count.grounds, count.terrains, count.catalog, ctx))
            for ctx in count.contexts
        ]
        if count.catalog is not None
        else []
    )
    return [
        Group((Purpose.TOWN,), CurveRule(towns, count.measure)),
        Group(resource, CurveRule(mines, count.measure), len(SUPPLY)),
        *producer_groups,
        *(g for p in others for g in _purpose_groups(p, count, families)),
        *ctx_groups,
    ]


@dataclass(frozen=True, slots=True)
class Abundance:
    """How rich a map is: ``density`` multiplies every count, ``spread`` multiplies the
    corpus spread of each count between maps, 0 for the mean alone, and ``zone_spread`` is
    the variance of each zone's factor on its area share of the capped objects, 0 for the
    area share alone."""

    density: float = 1.0
    spread: float = 1.0
    zone_spread: float = 0.0


CORPUS_ABUNDANCE = Abundance()


def family_quota(
    groups: Sequence[Group], corpus: Corpus, abundance: Abundance, towns: int, rng: random.Random
) -> dict[str, int]:
    """Per family, its share of its group's count by the corpus count of each family. Each
    group draws its count around its expectation times the density, in order, by its corpus
    spread times the abundance's spread. The ``towns``
    already standing count inside the town quota and take their group's ``per_town`` off
    each later group."""
    out: dict[str, int] = {}
    for group in groups:
        mean = group.rule.expected() * abundance.density
        n = group.rule.draw(rng, mean, abundance.spread)
        if group.families == (Purpose.TOWN,):
            n = max(0, n - towns)
        n = max(0, n - group.per_town * towns)
        out.update(split(n, {f: float(sum(corpus.get(f, ()))) for f in group.families}))
    return out


def paired(groups: Sequence[Group]) -> frozenset[str]:
    """The families each new town's own objects count against."""
    return frozenset(f for g in groups if g.per_town for f in g.families)
