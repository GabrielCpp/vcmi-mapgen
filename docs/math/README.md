# Generator mathematical reference

These documents record the formulas, thresholds, and sampling rules implemented across the current map generator. Each page cites the Python modules and prior files that execute the math.

For architecture and stage contracts, read [pp-map-generator-solution.md](../specs/pp-map-generator-solution.md). For early conceptual notes on the map model, read [map-math.md](../design/map-math.md).

## Pages

| Document | Covers |
|---|---|
| [01-territories-and-terrain.md](01-territories-and-terrain.md) | Place draws, ShapesFirst, PlannedFront, quota flood, home placement, territories, border kinds, door cuts, role assignment, value noise, water, underground caverns, Markov painting, and wall widths. |
| [02-vegetation-and-connectivity.md](02-vegetation-and-connectivity.md) | Walkable web, entrance bands, `RoutesSampler`, interior ponds, `FieldSampler`, `GibbsSampler` marked point process, connectivity invariants, and border sealing. |
| [03-effort-doors-and-roads.md](03-effort-doors-and-roads.md) | Movement budgets, terrain step costs, effort Dijkstra, door caps, `WayOut`, rival separation, garrisons, quest barriers, road routing, straightening, and bitmask autotiling. |
| [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md) | Army curve, guard ladder, creature stack sizing, prize power, guard pricing, Keeper splits, and `claims_of` effort accounting. |
| [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) | Count curves, variance fits, `Abundance`, Hamilton quota splits, siting bands, `SpotWeight`, hard-radius exclusion, cover, gold, promise rules, scatter intensity, pockets, obelisks, and the grail. |
| [06-accounts-and-fairness.md](06-accounts-and-fairness.md) | Town, gold, hero, and army accounts, market conversion, `SeatPlan`, four compensation levers, and pack judge pass criteria. |

## Pipeline step map

`Pipeline` runs 15 ordered steps defined in `vcmi_mapgen/cli/steps.py`. The table maps each step to the page covering its math.

| # | Step | Module | Math reference |
|---|---|---|---|
| 1 | `terrain` | `vcmi_mapgen/core/steps/terrain_gen/step.py` | [01-territories-and-terrain.md](01-territories-and-terrain.md) |
| 2 | `vegetation` | `vcmi_mapgen/core/steps/vegetation/step.py` | [02-vegetation-and-connectivity.md](02-vegetation-and-connectivity.md) |
| 3 | `doors` | `vcmi_mapgen/core/steps/doors/step.py` | [03-effort-doors-and-roads.md](03-effort-doors-and-roads.md) |
| 4 | `gameplay` | `vcmi_mapgen/core/steps/gameplay/step.py` | [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |
| 5 | `gated` | `vcmi_mapgen/core/steps/gated/step.py` | [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md), [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |
| 6 | `treasure` | `vcmi_mapgen/core/steps/treasure/step.py` | [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md) |
| 7 | `portal` | `vcmi_mapgen/core/steps/portal/step.py` | [03-effort-doors-and-roads.md](03-effort-doors-and-roads.md) (effort and reach queries) |
| 8 | `obelisk` | `vcmi_mapgen/core/steps/obelisk/step.py` | [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |
| 9 | `loot` | `vcmi_mapgen/core/steps/loot/step.py` | [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md), [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md), [06-accounts-and-fairness.md](06-accounts-and-fairness.md) |
| 10 | `sets` | `vcmi_mapgen/core/steps/sets/step.py` | [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md) |
| 11 | `scatter` | `vcmi_mapgen/core/steps/scatter/step.py` | [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |
| 12 | `remote` | `vcmi_mapgen/core/steps/remote/step.py` | [04-army-guards-and-keepers.md](04-army-guards-and-keepers.md), [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |
| 13 | `sea` | `vcmi_mapgen/core/steps/sea/step.py` | Placement over water tiles from [01-territories-and-terrain.md](01-territories-and-terrain.md) |
| 14 | `roads` | `vcmi_mapgen/core/steps/roads/step.py` | [03-effort-doors-and-roads.md](03-effort-doors-and-roads.md), [06-accounts-and-fairness.md](06-accounts-and-fairness.md) |
| 15 | `grail` | `vcmi_mapgen/core/steps/grail/step.py` | [05-quotas-siting-and-pockets.md](05-quotas-siting-and-pockets.md) |

## Notation

| Symbol | Meaning |
|---|---|
| $W, H$ | Map width and height in tiles. |
| $L$ | Playable land tile count, excluding water and rock. |
| $P$ | Number of player seats on the map. |
| $d_2, d_\infty$ | Euclidean distance and Chebyshev distance $\max(|\Delta x|, |\Delta y|)$. |
| $U(a, b)$ | Continuous uniform draw on $[a, b]$ from a seeded `random.Random`. |
| $\text{clip}(x, a, b)$ | Value $\min(b, \max(a, x))$. |
| $\lfloor x \rfloor, \lceil x \rceil$ | Floor and ceiling integer rounding. |
