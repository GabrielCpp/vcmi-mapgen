"""The road layer (map-math 5.4): a greedy forest of legs from each home's town through the
planned passages toward its neighbouring places and their sites, laid on walkable tiles
and on the entrance of each site it reaches, and drawn against the corpus road statistics.
Every leg ends on a town, a site or another road."""

from __future__ import annotations

import collections
import heapq
import itertools
import math
import statistics
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import final

from vcmi_mapgen.core.grid.geometry import NB8
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.priors.places import RoadStats
from vcmi_mapgen.core.reading.borders import AdjacencyKind
from vcmi_mapgen.core.steps.roads.layer import RoadLevel
from vcmi_mapgen.core.steps.roads.route import StepCost, route
from vcmi_mapgen.core.steps.roads.straight import completes_square

TURN = 0.5
PENALTY = 2.0
SHARE = 0.1
RATE = 0.25
MIN_RATE = 0.01
COURTESY = 12.0
LIFT = 4.0
HUG = 16.0
SQUARE = 48.0

RING = ((-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0))

type Pair = tuple[int, int]


@dataclass(frozen=True, slots=True)
class RoadRules:
    """What the layer reads from the corpus. A step onto its place's dominant terrain costs
    1 and any other step ``penalty``, and a turn costs ``turn``. ``share`` is the road tiles
    per walkable tile. ``rates`` holds the chance a road crosses a passable pair by
    ``"roleA|roleB|kind"`` and ``rate`` the chance for a key ``rates`` lacks."""

    penalty: float = PENALTY
    turn: float = TURN
    share: float = SHARE
    rates: Mapping[str, float] = field(default_factory=dict[str, float])
    rate: float = RATE


def _odds(hit_total: tuple[int, int]) -> float | None:
    hit, total = hit_total
    if not 0 < hit < total:
        return None
    return hit / (total - hit)


def rules_of(stats: RoadStats) -> RoadRules:
    """The rules ``stats`` implies: the odds ratio of a road tile on its place's dominant
    against any land tile as the penalty, the median road share of the levels with a home
    and a road and the crossing rate of every passable key."""
    on, land = _odds(stats.on_dominant), _odds(stats.land_dominant)
    penalty = max(1.0, on / land) if on is not None and land is not None else PENALTY
    shares = [c.road / c.walk for c in stats.counts if c.road and c.homes and c.walk]
    passable = {
        k: v for k, v in stats.crossed.items() if not k.endswith(f"|{AdjacencyKind.CLOSED}")
    }
    hit = sum(h for h, _ in passable.values())
    total = sum(t for _, t in passable.values())
    return RoadRules(
        penalty=penalty,
        share=statistics.median(shares) if shares else SHARE,
        rates={k: h / t for k, (h, t) in passable.items() if t},
        rate=hit / total if total else RATE,
    )


def gates(level: RoadLevel) -> dict[Pair, frozenset[Tile]]:
    """The band tiles of every passage, by (the place they lie in, the place across)."""
    out: dict[Pair, set[Tile]] = collections.defaultdict(set)
    for p, entrances in level.passages.entrances.items():
        for e in entrances:
            out[p, e.other] |= e.band
    return {k: frozenset(v) for k, v in out.items()}


def crosses(level: RoadLevel, gate: Mapping[Pair, AbstractSet[Tile]], u: Tile, v: Tile) -> bool:
    """Whether a road may step from ``u`` to ``v`` across the border of their places: the
    pair is realised, not closed, and the step is open or leaves or enters a passage band."""
    a, b = level.label[u[1]][u[0]], level.label[v[1]][v[0]]
    pair = (min(a, b), max(a, b))
    kind = level.kinds.get(pair)
    if kind is None or kind == AdjacencyKind.CLOSED:
        return False
    return (
        pair in level.passages.open_pairs or u in gate.get((a, b), ()) or v in gate.get((b, a), ())
    )


def step_cost(
    level: RoadLevel,
    rules: RoadRules,
    gate: Mapping[Pair, AbstractSet[Tile]],
    allowed: AbstractSet[int],
) -> StepCost:
    """The price of a road step inside the places ``allowed``, None off the walkable tiles,
    on a diagonal, or across a border no passage opens. A step onto the sprite of an object
    the road does not lead to costs COURTESY more. A step onto a tile of ``lift`` costs LIFT
    more, so a road cuts through one tree rather than wrap round it, and never steps from
    one such tile onto another."""

    def cost(u: Tile, v: Tile) -> float | None:
        if u[0] != v[0] and u[1] != v[1]:
            return None
        lift = v in level.lift
        if v not in level.walk and not lift:
            return None
        if lift and u in level.lift:
            return None
        b = level.label[v[1]][v[0]]
        if b not in allowed:
            return None
        if level.label[u[1]][u[0]] != b and not crosses(level, gate, u, v):
            return None
        base = 1.0 if level.terrain[v[1]][v[0]] == level.places[b].dominant else rules.penalty
        return base + COURTESY * (v in level.shy) + LIFT * lift

    return cost


def _squares_step(roads: AbstractSet[Tile], u: Tile, v: Tile) -> bool:
    if v in roads:
        return False
    if completes_square(roads, v):
        return True
    if u in roads:
        return False
    dx, dy = v[0] - u[0], v[1] - u[1]
    return any(
        (u[0] + sx, u[1] + sy) in roads and (v[0] + sx, v[1] + sy) in roads
        for sx, sy in ((-dy, dx), (dy, -dx))
    )


def _near_road(roads: AbstractSet[Tile], targets: AbstractSet[Tile], v: Tile) -> bool:
    return any(
        t in roads and t not in targets
        for t in ((v[0] + dx, v[1] + dy) for dx, dy in ((0, 0), *NB8))
    )


def apart(cost: StepCost, roads: AbstractSet[Tile], targets: AbstractSet[Tile]) -> StepCost:
    """``cost`` for a leg that leaves the road once: a step from off the road onto a road
    tile, or onto a tile beside one, is refused unless that road tile is a target, so the leg
    never runs back beside the road it left and closes a ring with it."""

    def bounded(u: Tile, v: Tile) -> float | None:
        if _squares_step(roads, u, v):
            return None
        if u not in roads and v not in targets and _near_road(roads, targets, v):
            return None
        return cost(u, v)

    return bounded


def soft_apart(cost: StepCost, roads: AbstractSet[Tile], targets: AbstractSet[Tile]) -> StepCost:
    """``cost`` for a fallback leg that penalises hugging existing roads or closing 2x2 squares."""

    def penalized(u: Tile, v: Tile) -> float | None:
        c = cost(u, v)
        if c is None:
            return None
        if v not in roads:
            if _squares_step(roads, u, v):
                c += SQUARE
            if u not in roads and v not in targets and _near_road(roads, targets, v):
                c += HUG
        return c

    return penalized


def door_fits(roads: AbstractSet[Tile], t: Tile) -> bool:
    """Whether a road laid on ``t`` adds no ring: the road tiles among the eight around it
    form at most one unbroken run, so it joins no two roads that met nowhere near it, and
    no two road tiles beside it meet at a road corner, so it fills no square of road."""
    ring = [(t[0] + dx, t[1] + dy) in roads for dx, dy in RING]
    if sum(1 for i, on in enumerate(ring) if on and not ring[i - 1]) > 1:
        return False
    return not completes_square(roads, t)


@dataclass
class _Net:
    level: RoadLevel
    rules: RoadRules
    gate: Mapping[Pair, frozenset[Tile]]
    nbrs: Mapping[int, Sequence[int]]
    roads: dict[Tile, Road] = field(default_factory=dict[Tile, Road])
    owner: dict[int, int] = field(default_factory=dict[int, int])

    def place(self, t: Tile) -> int:
        return self.level.label[t[1]][t[0]]

    def in_place(self, p: int) -> list[Tile]:
        return [t for t in self.roads if self.place(t) == p]

    def leg(
        self, sources: Sequence[Tile], targets: AbstractSet[Tile], allowed: AbstractSet[int]
    ) -> list[Tile] | None:
        cost = step_cost(self.level, self.rules, self.gate, allowed)
        path = route(sources, targets, apart(cost, self.roads.keys(), targets), self.rules.turn)
        return (
            path
            if path is not None
            else route(
                sources, targets, soft_apart(cost, self.roads.keys(), targets), self.rules.turn
            )
        )

    def fresh(self, path: Sequence[Tile]) -> int:
        return sum(1 for t in path if t not in self.roads)

    def lay(self, path: Sequence[Tile]) -> int:
        new = self.fresh(path)
        for t in path:
            _ = self.roads.setdefault(t, self.level.surface)
        return new

    def rate(self, p: int, q: int) -> float:
        a, b = sorted((self.level.places[p].role.value, self.level.places[q].role.value))
        kind = self.level.kinds[min(p, q), max(p, q)]
        return self.rules.rates.get(f"{a}|{b}|{kind.value}", self.rules.rate)


def _targets(net: _Net, p: int) -> list[Tile]:
    towns = [t for h, t in net.level.homes if h == p]
    return towns + [s for s in net.level.sites.get(p, ()) if s in net.level.walk]


def _visit(net: _Net, p: int, budget: float, spent: int) -> int:
    for i, site in enumerate(_targets(net, p)):
        if site in net.roads:
            continue
        path = net.leg(net.in_place(p), {site}, {p})
        if path is not None and (i == 0 or spent + net.fresh(path) <= budget):
            spent += net.lay(path)
    return spent


def _ends(net: _Net, q: int) -> set[Tile]:
    """Where a leg into ``q`` may end: the road another home laid there, else its towns and
    sites."""
    return set(net.in_place(q)) if q in net.owner else set(_targets(net, q))


def _ways(net: _Net, p: int, home: int) -> list[tuple[int, ...]]:
    """The places a leg out of ``p`` runs into, the last one where it ends: each neighbour
    with somewhere to end, and each place beyond a neighbour with nowhere."""
    out: list[tuple[int, ...]] = []
    for q in net.nbrs.get(p, ()):
        if net.owner.get(q) == home:
            continue
        if _ends(net, q):
            out.append((q,))
            continue
        out.extend(
            (q, r)
            for r in net.nbrs.get(q, ())
            if r != p and net.owner.get(r) != home and _ends(net, r)
        )
    return out


type Crossing = tuple[float, int, int, list[Tile]]


def _crossings(net: _Net, p: int, home: int) -> list[Crossing]:
    """Each leg from ``p`` across a passable border to a place no road of ``home`` reaches,
    priced at its new tiles over the corpus crossing rate of each border it crosses. It ends
    on a town or a site of that place, or on the road another home laid there."""
    out: list[Crossing] = []
    sources = net.in_place(p)
    for way in _ways(net, p, home):
        path = net.leg(sources, _ends(net, way[-1]), {p, *way})
        if path is not None:
            rate = math.prod(net.rate(a, b) for a, b in itertools.pairwise((p, *way)))
            out.append((net.fresh(path) / max(rate, MIN_RATE), way[-1], p, path))
    return out


def _home(net: _Net, index: int, home: int, approach: Tile, budget: float) -> None:
    _ = net.lay([approach])
    _ = net.owner.setdefault(home, index)
    spent = _visit(net, home, budget, 0)
    heap = _crossings(net, home, index)
    heapq.heapify(heap)
    first = True
    while heap:
        _, q, _, path = heapq.heappop(heap)
        if net.owner.get(q) == index:
            continue
        if not first and spent + net.fresh(path) > budget:
            continue
        first = False
        joined = q in net.owner
        spent += net.lay(path)
        for t in path:
            _ = net.owner.setdefault(net.place(t), index)
        if joined:
            continue
        spent = _visit(net, q, budget, spent)
        for c in _crossings(net, q, index):
            heapq.heappush(heap, c)


def lay_network(level: RoadLevel, rules: RoadRules) -> dict[Tile, Road]:
    """The road surface of every road tile of ``level``. Each home in turn grows from its
    town. Every place it reaches gets a leg to each of its sites, a player town first. The
    home then crosses the passable border whose leg is cheapest for the corpus crossing rate
    of its pair, the first always and the rest while the home has road tiles left of its
    share. A crossing ends on a site of the place it enters, and it passes a place with no
    site only on the way to a place beyond. A leg into a place another home reached joins
    that home's road and goes no further. A leg leaves the road once and does not run back
    beside it, unless no other way reaches its end. A road on the visit tile of a town, mine or
    dwelling runs one tile on, onto its entrance, when the road around that entrance is one
    run that holds no corner of a square, so an entrance never joins two roads into a ring
    and never closes a square of road."""
    passable = [pq for pq, kind in level.kinds.items() if kind != AdjacencyKind.CLOSED]
    nbrs: dict[int, list[int]] = collections.defaultdict(list)
    for p, q in sorted(passable):
        nbrs[p].append(q)
        nbrs[q].append(p)
    net = _Net(
        level,
        rules,
        gates(level),
        {p: sorted(qs) for p, qs in nbrs.items()},
    )
    budget = rules.share * len(level.walk) / max(1, len(level.homes))
    for index, (home, approach) in enumerate(level.homes):
        _home(net, index, home, approach, budget)
    doors = {
        door: level.surface
        for stop, door in level.doors
        if stop in net.roads and door_fits(net.roads.keys(), door)
    }
    return net.roads | doors


@final
class PassageRoads:
    """The road layer: the greedy forest of ``lay_network``."""

    def lay(self, stats: RoadStats, level: RoadLevel) -> Mapping[Tile, Road]:
        return lay_network(level, rules_of(stats))
