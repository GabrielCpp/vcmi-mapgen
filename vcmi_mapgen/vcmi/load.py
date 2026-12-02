"""A `.vmap` file to a `MapState`, the inverse of export."""

from __future__ import annotations

from collections.abc import Mapping

from vcmi_mapgen.core.model import Guard, Joiner, JsonValue, MapState, Payload, Pile, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.reading.ground import TownKey
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.footprint import footprint_of
from vcmi_mapgen.vcmi.formats import vmap as VM
from vcmi_mapgen.vcmi.options import FOLLOWS, payload_of
from vcmi_mapgen.vcmi.tiles import decode_tile_string


def _payload(purpose: str, options: dict[str, JsonValue] | None, creature: str) -> Payload | None:
    payload = payload_of(options, creature)
    if purpose == Purpose.RESOURCE_PILE and isinstance(payload, Guard) and payload.count > 0:
        return Pile(payload.count)
    return payload


def _followed(
    options: dict[str, JsonValue] | None, tiles: Mapping[str, TownKey]
) -> dict[str, JsonValue] | None:
    """``options`` with the town a dwelling follows written as its tile, the form `payload_of`
    reads. Export wrote it as the town's instance name."""
    name = options.get(FOLLOWS) if options else None
    if options is None or not isinstance(name, str) or name not in tiles:
        return options
    return {**options, FOLLOWS: list(tiles[name])}


def _object(o: VM.VmapObject, tiles: Mapping[str, TownKey]) -> PlacedObject:
    purpose = ON.purpose_of_type(o.type) or Purpose.UNKNOWN
    payload = _payload(purpose, _followed(o.options, tiles), o.subtype or "")
    if isinstance(payload, Joiner):
        purpose = Purpose.REWARD_PICKUP
    return PlacedObject(
        x=o.x,
        y=o.y,
        level=o.level,
        purpose=purpose,
        kind=o.animation,
        footprint=footprint_of(
            ON.mask_of(o.animation) if ON.has_animation(o.animation) else o.mask
        ),
        payload=payload,
    )


def load_map(path: str) -> MapState:
    """Load a `.vmap` into a MapState with `terrain`, `roads`, `objs` and `size`. Each tile
    keeps its terrain and its road type and drops its art. Each guard, guarded artifact and
    box keeps its payload: the creature, its count and the keeper on the prize. A random
    dwelling keeps the town it follows. Fields a `.vmap` does not store (zones, gate_blk,
    player_towns) keep their defaults, and `seat_homes` gives the list `player_towns` takes.

    Each object's footprint is re-derived from the ontology by animation
    (`vcmi.catalog.objects.mask_of`), NOT read from the file's `template.mask`, which cannot
    tell a blocked-entrance 'X' cell from a walk-on 'A' one (see
    `vcmi.formats.vmap.terrain.vcmi_mask`). Objects the ontology has no data for (heroes,
    whose per-portrait animations are not in objects.txt) fall back to the file's own mask. A
    hero's 1-tile mask has no 'B' cell, so the file's charset is unambiguous for it.
    """
    doc = VM.read(path)
    state = MapState(size=max(doc.width, doc.height))
    for level, grid in enumerate(doc.terrain):
        cells = [[decode_tile_string(t) for t in row] for row in grid]
        state.terrain[level] = [[Terrain(c.t) for c in row] for row in cells]
        state.roads[level] = {
            (x, y): Road(c.ot) for y, row in enumerate(cells) for x, c in enumerate(row) if c.ot
        }
    tiles = {o.instance_name: (o.x, o.y, o.level) for o in doc.objects}
    state.objs = [_object(o, tiles) for o in doc.objects]
    return state


def map_colours(path: str) -> dict[TownKey, str]:
    """Object position ``(x, y, level)`` -> owner colour for every owned object of a
    `.vmap`."""
    return {
        (o.x, o.y, o.level): owner
        for o in VM.read(path).objects
        if isinstance(owner := (o.options or {}).get("owner"), str)
    }


def map_owners(path: str) -> dict[TownKey, int]:
    """Town position ``(x, y, level)`` -> owner for every owned town of a `.vmap`. A player's
    index is its colour's rank among the header's colours in the game's colour order, the
    order export seats the players in, so a generated map reads back the seats it was built
    with and a hut or a gift bound to a seat names the same player."""
    doc = VM.read(path)
    ids = sorted((p.id for p in doc.players), key=VM.PLAYER_COLOURS.index)
    return {
        (o.x, o.y, o.level): ids.index(owner)
        for o in doc.objects
        if isinstance(owner := (o.options or {}).get("owner"), str) and owner in ids
    }


def seat_homes(state: MapState, owners: Mapping[TownKey, int]) -> list[PlacedObject]:
    """Each player's home town on a loaded map, in player order: the first town ``owners`` gives
    that player. `MapState.player_towns` takes this list, which a `.vmap` does not store."""
    homes: dict[int, PlacedObject] = {}
    for o in state.objs:
        player = owners.get((o.x, o.y, o.level))
        if player is not None and o.purpose == Purpose.TOWN:
            _ = homes.setdefault(player, o)
    return [homes[p] for p in sorted(homes)]
