"""`audit`: coverage oracle reporting any corpus object type the generator cannot reproduce,
plus the per-terrain gameplay densities it draws from."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.corpus.gameplay import load_gameplay
from vcmi_mapgen.corpus.inventory import load_inventory
from vcmi_mapgen.corpus.mine.gameplay import land_names


@dataclass(frozen=True, slots=True)
class AuditGap:
    purpose: str
    anim: str
    count: int
    why: str


ALL_PLACED_CONTEXTS: frozenset[PlacementContext] = frozenset(
    c for c in PlacementContext if c is not PlacementContext.EXCLUDED
)

ACTIVE_CONTEXTS: frozenset[PlacementContext] = frozenset(
    {
        PlacementContext.TOWN,
        PlacementContext.MINE,
        PlacementContext.DWELLING,
        PlacementContext.BANK,
        PlacementContext.CORE_VISITABLE,
        PlacementContext.OPEN_VISITABLE,
        PlacementContext.CONTESTED_VISITABLE,
        PlacementContext.MARITIME_SUPPORT,
        PlacementContext.CHOKEPOINT_HORIZONTAL,
        PlacementContext.CHOKEPOINT_VERTICAL,
        PlacementContext.QUEST_BARRIER,
        PlacementContext.KEY_BARRIER,
        PlacementContext.QUEST_GIVER,
        PlacementContext.GUARDED_RESCUE,
        PlacementContext.ONE_WAY_PORTAL,
        PlacementContext.TWO_WAY_PORTAL,
        PlacementContext.GRAIL,
        PlacementContext.GUARDED_PICKUP,
        PlacementContext.OPEN_PICKUP,
        PlacementContext.TIER_GUARD,
        PlacementContext.EXACT_FLOOR_GUARD,
        PlacementContext.WILD_GUARD,
        PlacementContext.LAND_OVERLAY,
        PlacementContext.SEA_OVERLAY,
        PlacementContext.NON_BLOCKING_DRESSING,
        PlacementContext.BLOCKING_OBSTACLE,
        PlacementContext.INTERIOR_POND,
        PlacementContext.WATER_OBJECT,
    }
)

TOWN_SPRITE_VARIANTS = {
    "avcrand0": "avcranx0",
    "avccast0": "avccasx0",
    "avcramp0": "avcramx0",
    "avctowr0": "avctowx0",
    "avcinft0": "avcinfx0",
    "avcnecr0": "avcnecx0",
    "avcdung0": "avcdunx0",
    "avcstro0": "avcstrx0",
    "avcftrt0": "avcftrx0",
    "avchfor0": "avchforx",
    "avgnoll": "avggnll0",
}


def _context_pools(catalog: Catalog, terrains: Sequence[str]) -> dict[PlacementContext, set[str]]:
    pools: dict[PlacementContext, set[str]] = {}
    for ctx in ALL_PLACED_CONTEXTS:
        pools[ctx] = {i.kind.lower() for t in terrains for i in catalog.by_context(ctx, t)}
    return pools


def audit_inventory(
    catalog: Catalog,
    pp_dir: Path,
    active: frozenset[PlacementContext] = ACTIVE_CONTEXTS,
    *,
    include_pending: bool = False,
) -> list[AuditGap]:
    """Check every object type in `corpus_inventory.json` against the catalog and ``active``
    placement contexts. Every type must either carry an explicit exclusion reason or resolve
    to a reachable animation in an active context. Pending contexts are reported only when
    ``include_pending`` is True."""
    inventory = load_inventory(pp_dir)
    terrains = (*land_names(catalog), "water")
    pools = _context_pools(catalog, terrains)
    gaps: list[AuditGap] = []
    for obj_type, entry in sorted(inventory.items(), key=lambda kv: (-kv[1].count, kv[0])):
        if catalog.exclusion_reason(obj_type) is not None:
            continue
        canonical = [TOWN_SPRITE_VARIANTS.get(a.lower(), a.lower()) for a in entry.anims]
        resolved = [a for a in canonical if catalog.spec(a) is not None]
        if not resolved:
            sample = canonical[0] if canonical else obj_type
            gaps.append(AuditGap(obj_type, sample, entry.count, "no animation in catalog"))
            continue
        ctx = catalog.context_of(resolved[0])
        if ctx is PlacementContext.EXCLUDED:
            if catalog.exclusion_reason(resolved[0]) is None:
                gaps.append(AuditGap(obj_type, resolved[0], entry.count, "excluded without reason"))
            continue
        if ctx not in active:
            if include_pending:
                gaps.append(
                    AuditGap(
                        obj_type,
                        resolved[0],
                        entry.count,
                        f"context {ctx} not yet active",
                    )
                )
            continue
        pool = pools[ctx]
        if not any(a in pool for a in resolved):
            gaps.append(
                AuditGap(
                    obj_type,
                    resolved[0],
                    entry.count,
                    f"not reachable in {ctx} pool on any terrain",
                )
            )
    return gaps


def _variety_gap(
    catalog: Catalog,
    purpose: str,
    raw: str,
    cnt: int,
    pools: dict[PlacementContext, set[str]],
) -> AuditGap | None:
    anim = TOWN_SPRITE_VARIANTS.get(raw, raw)
    if catalog.exclusion_reason(anim) is not None:
        return None
    spec = catalog.spec(anim)
    if spec is None:
        return AuditGap(purpose, anim, cnt, "animation missing from the catalog")
    ctx = spec.context
    if ctx is PlacementContext.EXCLUDED:
        if spec.exclusion is not None:
            return None
        return AuditGap(purpose, anim, cnt, "excluded without reason")
    if ctx not in pools:
        return None
    if anim not in pools[ctx]:
        return AuditGap(purpose, anim, cnt, f"not in {ctx} pool for any terrain")
    return None


def audit_variety(
    catalog: Catalog,
    pp_dir: Path,
    level: int = 0,
    active: frozenset[PlacementContext] = ACTIVE_CONTEXTS,
) -> list[AuditGap]:
    """Per-level gameplay variety audit: every corpus (purpose, animation) on land whose
    context is in ``active`` must resolve in the catalog and sit in its context pool on at
    least one terrain."""
    st = load_gameplay(pp_dir, level)
    land = land_names(catalog)
    pools = {c: p for c, p in _context_pools(catalog, (*land, "water")).items() if c in active}
    seen: dict[tuple[str, str], int] = {}
    for terr in land:
        for p, anims in st[terr].anim_w.items():
            for anim, cnt in anims.items():
                seen[(p, anim)] = seen.get((p, anim), 0) + cnt
    ranked = sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))
    found = (_variety_gap(catalog, p, raw, cnt, pools) for (p, raw), cnt in ranked)
    return [g for g in found if g is not None]


def audit(catalog: Catalog, pp_dir: Path, levels: Sequence[int]) -> bool:
    """Print inventory and per-level variety gaps. True when every active check is gap-free."""
    ok = True
    inv_gaps = audit_inventory(catalog, pp_dir, ACTIVE_CONTEXTS)
    pending = [
        g
        for g in audit_inventory(catalog, pp_dir, ACTIVE_CONTEXTS, include_pending=True)
        if g not in inv_gaps
    ]
    print("-- corpus inventory (168 object types) --")
    if not inv_gaps:
        n_act, n_all = len(ACTIVE_CONTEXTS), len(ALL_PLACED_CONTEXTS)
        print(
            f"INVENTORY ACTIVE OK ({n_act}/{n_all} contexts active, "
            + f"{len(pending)} types in pending contexts)"
        )
    else:
        ok = False
        print(f"INVENTORY ACTIVE: {len(inv_gaps)} gaps")
        for g in inv_gaps:
            print(f"  {g.purpose:<24} {g.anim:<10} corpus n={g.count:>5}  {g.why}")
    for lvl in levels:
        gaps = audit_variety(catalog, pp_dir, lvl, ACTIVE_CONTEXTS)
        print(f"-- level {lvl} --")
        if not gaps:
            print("AUDIT OK: every active corpus (purpose, animation) on land is reachable")
            continue
        ok = False
        print(f"AUDIT: {len(gaps)} gaps")
        for g in gaps:
            print(f"  {g.purpose:<15} {g.anim:<10} corpus n={g.count:>5}  {g.why}")
    return ok


def densities(catalog: Catalog, pp_dir: Path, level: int) -> None:
    """Print each land terrain's per-purpose density, border openness and guard fractions."""
    st = load_gameplay(pp_dir, level)
    for t in land_names(catalog):
        d = st[t]
        dens = {p: round(c / max(d.tiles, 1) * 1000, 2) for p, c in d.counts.items()}
        print(
            f"{t:<8} tiles={d.tiles:>7}  per-1000-tiles: {dens}  "
            + f"border_open={d.border_open_frac:.2f}"
        )
        print(f"         guard_frac={d.guard_frac}")
