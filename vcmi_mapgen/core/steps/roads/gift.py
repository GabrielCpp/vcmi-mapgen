"""Where a seat's gift stands: the first road tile out of its home that the seat owns and the
cover accepts."""

from __future__ import annotations

import collections
from collections.abc import Callable
from collections.abc import Set as AbstractSet

from vcmi_mapgen.core.grid.geometry import NB8
from vcmi_mapgen.core.model import Tile


def gift_tile(
    road: AbstractSet[Tile],
    start: Tile,
    owns: Callable[[Tile], bool],
    fits: Callable[[Tile], bool],
) -> Tile | None:
    """The first tile of ``road`` that ``fits``, found breadth first over eight-neighbour road
    tiles from ``start``, in neighbour order within a ring. The walk enters no tile ``owns``
    refuses, so it stays on the seat's own land. None when ``start`` is not on the road or no tile
    fits."""
    if start not in road or not owns(start):
        return None
    seen = {start}
    queue = collections.deque([start])
    while queue:
        tile = queue.popleft()
        if fits(tile):
            return tile
        for dx, dy in NB8:
            near = (tile[0] + dx, tile[1] + dy)
            if near in road and near not in seen and owns(near):
                seen.add(near)
                queue.append(near)
    return None
