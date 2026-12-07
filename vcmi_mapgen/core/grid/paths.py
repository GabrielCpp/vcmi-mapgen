"""Geodesic paths and farthest-point sampling inside a zone's tile set."""

from collections.abc import Collection, Container, Iterable
from collections.abc import Set as AbstractSet

from vcmi_mapgen.core.grid.geometry import NB4
from vcmi_mapgen.core.grid.reach import Steps, walk
from vcmi_mapgen.core.model import Tile

SPACING = (
    6  # farthest-point node spacing for the spanning backbone (bigger -> fewer, fatter corridors)
)


def geodesic_path(a: Tile, b: Tile, ts: Container[Tile], steps: Steps = NB4) -> list[Tile]:
    """Shortest path a->b by `steps` staying inside the zone `ts`; [] if unreachable."""
    return walk([a], {b}, ts, steps)


def farthest_points(
    ts: Iterable[Tile], seedt: Tile, spacing: int, cand: Collection[Tile] | None = None
) -> list[Tile]:
    """Farthest-point sampling: node tiles spread across the zone so every tile is within ~`spacing`
    of a node. These are the destinations the spanning backbone must reach -> full-zone coverage.
    `cand` restricts where nodes may sit (e.g. interior-only, to keep the backbone off the rim)."""
    nodes = [seedt]
    if cand is None:
        cand = list(ts)
    s2 = spacing * spacing
    while True:
        best: Tile | None = None
        bd = -1
        for t in cand:
            d = min((t[0] - n[0]) ** 2 + (t[1] - n[1]) ** 2 for n in nodes)
            if d > bd:
                bd, best = d, t
        if best is None or bd < s2:
            break
        nodes.append(best)
    return nodes


def corner_sides(tiles: AbstractSet[Tile], room: AbstractSet[Tile]) -> set[Tile]:
    """For each two tiles of `tiles` that touch by a corner alone, a tile of `room` beside
    both, so the ground they hold joins by a side and a road laid along it stays unbroken."""
    out: set[Tile] = set()
    for x, y in sorted(tiles):
        for dy in (1, -1):
            if (x + 1, y + dy) not in tiles or (x + 1, y) in tiles or (x, y + dy) in tiles:
                continue
            side = next((s for s in ((x + 1, y), (x, y + dy)) if s in room), None)
            if side is not None:
                out.add(side)
    return out
