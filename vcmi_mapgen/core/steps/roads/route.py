"""The cheapest path from a set of tiles to another over the eight neighbours of a tile, with
a cost per step and a penalty per turn."""

from __future__ import annotations

import heapq
from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet

from vcmi_mapgen.core.grid.geometry import NB4
from vcmi_mapgen.core.model import Tile

type StepCost = Callable[[Tile, Tile], float | None]

START = -1
STEPS = (*NB4, (1, 1), (1, -1), (-1, 1), (-1, -1))
BACK = tuple(STEPS.index((-dx, -dy)) if i < len(NB4) else START for i, (dx, dy) in enumerate(STEPS))

type State = tuple[Tile, int, int]


def route(
    sources: Iterable[Tile], targets: AbstractSet[Tile], cost: StepCost, turn: float
) -> list[Tile] | None:
    """The cheapest path from any of ``sources`` to any of ``targets``, from its source to
    its target, or None when no target is reachable. ``cost(u, v)`` is the price of stepping
    from ``u`` to its neighbour ``v``, straight or diagonal, None where the step is not
    allowed, and every change of direction adds ``turn``. A path never turns back the way it
    came after one straight step aside, because that step and its return close a square of
    road."""
    best: dict[State, float] = {}
    prev: dict[State, State] = {}
    heap: list[tuple[float, int, Tile, int, int]] = []
    seq = 0
    for s in sorted(set(sources)):
        best[s, START, START] = 0.0
        heap.append((0.0, seq, s, START, START))
        seq += 1
    heapq.heapify(heap)
    while heap:
        d, _, u, k, b = heapq.heappop(heap)
        if d > best.get((u, k, b), float("inf")):
            continue
        if u in targets:
            return _unwind(prev, (u, k, b))
        for j, (dx, dy) in enumerate(STEPS):
            if b != START and BACK[b] == j:
                continue
            v = (u[0] + dx, u[1] + dy)
            c = cost(u, v)
            if c is None:
                continue
            nd = d + c + (turn if k not in (START, j) else 0.0)
            a = k if k not in (START, j) else START
            if nd < best.get((v, j, a), float("inf")):
                best[v, j, a] = nd
                prev[v, j, a] = (u, k, b)
                heapq.heappush(heap, (nd, seq, v, j, a))
                seq += 1
    return None


def _unwind(prev: dict[State, State], state: State) -> list[Tile]:
    path = [state[0]]
    while state in prev:
        state = prev[state]
        path.append(state[0])
    path.reverse()
    return path
