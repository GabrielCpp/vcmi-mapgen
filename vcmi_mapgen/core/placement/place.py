"""``place_one``, the shared placement primitive, and the reachability BFS it places against."""

import random
from collections.abc import Collection, Container, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from vcmi_mapgen.core.catalog import Catalog, Trait
from vcmi_mapgen.core.grid.reach import HERO_STEPS, distances
from vcmi_mapgen.core.model import (
    CoverIndex,
    Guard,
    Identity,
    Payload,
    PlacedObject,
    Reward,
    Scroll,
    Tile,
)
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.placement.cells import CellRules, legal_cells
from vcmi_mapgen.core.placement.ground import Ground, stands
from vcmi_mapgen.core.placement.identity import pick_fixed_identity, pick_random_identity
from vcmi_mapgen.core.placement.keeper import Keepers
from vcmi_mapgen.core.placement.late import is_late
from vcmi_mapgen.core.placement.rewards import creatures_of, pandora_reward
from vcmi_mapgen.core.priors.gameplay import TerrainStats


def web_dist(open_set: AbstractSet[Tile], prot: Collection[Tile]) -> dict[Tile, int]:
    """A hero's steps from the protected web through the open field. Tiles absent from the
    result are UNREACHABLE (sealed by vegetation) — nothing may be placed there."""
    return distances(open_set, [t for t in prot if t in open_set], HERO_STEPS)


def scatter_reach(open_set: AbstractSet[Tile], prot: Collection[Tile]) -> set[Tile]:
    return set(web_dist(open_set, prot))


@dataclass(frozen=True, slots=True)
class PlaceTarget:
    catalog: Catalog
    objs: list[PlacedObject]
    cover: CoverIndex
    reach: AbstractSet[Tile]
    rng: random.Random
    st: TerrainStats
    bounds: tuple[int, int] | None = None
    keepers: Keepers | None = None
    ground: Ground = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class PlaceSpec:
    purpose: str
    pool: Sequence[Identity] | None = None
    ident: Identity | None = None
    art_share: float = 0.45
    cache: bool = False
    payload: Payload | None = None
    interactive_only: bool = False
    clear_of: Container[Tile] | None = None


def _guard_cells(
    target: PlaceTarget, spec: PlaceSpec, ident: Identity, x: int, y: int
) -> list[Tile] | None:
    # a guard's mask carries decorative overlay cells (H3's monster sprites always
    # bleed into surrounding scenery) alongside its one interactive cell -- at a
    # genuine chokepoint the surroundings are mostly blocked/unreachable BY
    # DEFINITION, so requiring the whole footprint free (like legal_cells does) means the
    # guard can almost never actually land on the neck. Only the interactive cell has
    # to be free & reachable; the rest may fall outside `reach`, overlap terrain, or
    # overlap another object's cells -- V cells are pure non-blocking sprite extent,
    # and the pocket the guard seals is BY DESIGN packed with caches up/left of the
    # mouth. Rejecting on claimed overlap silently dropped the guard from 31 of 39
    # earned pockets on a real 72x72 build (every nook north/west of its mouth),
    # leaving the treasure free -- the exact opposite of the cache grammar.
    interactive = FP.interactive_cells(ident.footprint, x, y)
    if not interactive or not all(
        c in target.reach and c not in target.cover.claims for c in interactive
    ):
        return None
    if spec.clear_of is not None and not FP.overlay_clear(ident.footprint, x, y, spec.clear_of):
        return None
    if spec.interactive_only:
        return interactive
    cells = [(tx, ty) for tx, ty, _b in FP.anchored_cells(ident.footprint, x, y)]
    if target.bounds is not None:
        bw, bh = target.bounds
        cells = [(tx, ty) for tx, ty in cells if 0 <= tx < bw and 0 <= ty < bh]
    return cells


def _payload(
    catalog: Catalog, ident: Identity, spec: PlaceSpec, rng: random.Random
) -> Payload | None:
    """A guard is a bare stack, a reward box draws its reward, and a spell scroll carries the
    spell its identity names as subtype. A payload on `spec` wins over all three."""
    if spec.payload is not None:
        return spec.payload
    if spec.purpose == Purpose.GUARD:
        return Guard()
    if ident.type in catalog.types_with(Trait.REWARD_BOX):
        return pandora_reward(rng, creatures_of(catalog))
    if ident.type in catalog.types_with(Trait.SCROLL):
        return Scroll(str(ident.subtype))
    return None


def _refused_late(target: PlaceTarget, spec: PlaceSpec, ident: Identity) -> bool:
    """Whether `ident` is a late prize a target with no `keepers` cannot guard."""
    if target.keepers is not None:
        return False
    payload = spec.payload
    if payload is None and ident.type in target.catalog.types_with(Trait.SCROLL):
        payload = Scroll(str(ident.subtype))
    return is_late(target.catalog, ident.kind, payload)


def _keep(keepers: Keepers | None, catalog: Catalog, o: PlacedObject) -> Payload | None:
    """The payload of `o` with its own guard set on, when the site gives prizes one and the
    prize needs it. A box keeps its reward and a scroll its spell, and each takes the guard
    beside it."""
    keeper = keepers.of(catalog, o) if keepers is not None else None
    if keeper is None:
        return o.payload
    if isinstance(o.payload, Reward | Scroll):
        return replace(o.payload, keeper=keeper)
    return keeper if o.payload is None else o.payload


def place_one(target: PlaceTarget, spec: PlaceSpec, x: int, y: int) -> bool:
    """Shared placement primitive for both scatter and pocket caches: resolve an identity,
    check its footprint against `reach`, the cover's claims and the target's ground, and if
    legal append the obj and claim its cells. Returns whether it landed.

    interactive_only: passed to legal_cells — only the A-cell is checked/claimed so adjacent
    pickups' V-cells never block each other (use for dense fill passes)."""
    rng = target.rng
    ident = (
        spec.ident
        or pick_random_identity(target.catalog, spec.purpose, rng, spec.art_share)
        or pick_fixed_identity(spec.pool or (), spec.purpose, target.st, rng)
    )
    if ident is None or _refused_late(target, spec, ident):
        return False
    if not stands(target.catalog, ident, (x, y), target.ground):
        return False
    if spec.purpose == Purpose.GUARD:
        cells = _guard_cells(target, spec, ident, x, y)
    else:
        cells = legal_cells(
            ident,
            (x, y),
            target.reach,
            target.cover.claims,
            CellRules(bounds=target.bounds, interactive_only=spec.interactive_only),
        )
    if cells is None:
        return False
    o = PlacedObject.at(ident, (x, y), purpose=spec.purpose)
    if not target.cover.try_claim(o, cells):
        return False
    o.payload = _payload(target.catalog, ident, spec, rng)
    o.payload = _keep(target.keepers, target.catalog, o)
    if spec.cache:  # a guarded-pocket pickup, not open scatter — informational marker only,
        o.cache = True  # ignored by the vmap exporter, used by tests
    target.objs.append(o)
    return True
