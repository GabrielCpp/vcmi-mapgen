# Effort, doors, and roads

This page covers step 3 (`doors`), step 14 (`roads`), and the effort graph shared across steps 3, 5, 7, 9, 12, and 15.

## Movement and effort graph

Sources: `data/catalog/pace.json`, `vcmi_mapgen/vcmi/catalog/adapter.py`, `vcmi_mapgen/core/reading/routes.py`, `vcmi_mapgen/core/reading/effort.py`, `vcmi_mapgen/core/reading/effort_search.py`, and `vcmi_mapgen/core/priors/effort.py`.

Daily movement budget is `1500` points on both land and sea. Terrain step costs in `data/catalog/pace.json` yield these fractions of a day per orthogonal tile:

| Terrain | Cost | Days per orthogonal step |
|---|---|---|
| Dirt, grass, subterr, lava, water | `100` | $1/15$ |
| Rough | `125` | $1/12$ |
| Sand, snow | `150` | $1/10$ |
| Swamp | `175` | $7/60$ |
| Rock | $\infty$ | Impassable |

Orthogonal moves use scale $1.0$. Diagonal moves use scale $\sqrt{2}$ (`DIAGONAL`). Same-medium steps add $\text{cost}[\text{here}] \cdot \text{scale}$. Boarding or landing snaps time to $\lfloor \text{days} + 10^{-9} \rfloor + 1.0$ (`SLACK = 1e-9`).

Default guard tolls follow:

$$
\text{DEFAULT\_TOLL} = (0, 3, 5, 8, 12, 18, 28, 45, 69, 108, 168)
$$

with `TOP_GUARD = 10`. Toll extrapolation uses `toll_growth = (toll[-1] / first)^(1 / steps)`. Monsters project guards across their $3 \times 3$ ring. `Garrison` and `QuestBarrier` objects cover only their interactive cells. A `QuestBarrier` uses `guard_level` when present or $\text{clip}(\lfloor \text{hero\_level} / 2 \rfloor, 1, 7)$.

Effort search runs Dijkstra on a state graph of size $4 \cdot \text{tiles}$:

$$
\text{state} = 4 \cdot \text{tile} + 2 \cdot \text{key} + \text{water}
$$

It evaluates guard ceilings and gate colours. Total effort minimizes over reachable ceiling and tile states:

$$
E = \min_{\text{ceiling},\, \text{tile}} \Big(\text{toll}[\max(\text{ceiling}, \text{least})] + \lceil \text{days} - 10^{-9} \rceil\Big)
$$

Local re-search `besides` inspects a $7 \times 7$ square (`AROUND = 3`).

## Doors, WayOut, rival cuts, and garrisons

Sources: `vcmi_mapgen/core/planning/door_levels.py`, `vcmi_mapgen/core/steps/doors/guards.py`, `vcmi_mapgen/core/steps/doors/way_out.py`, `vcmi_mapgen/core/steps/doors/rivals.py`, and `vcmi_mapgen/core/steps/doors/garrison.py`.

Constants bound door levels and travel reserves:

- `DEFAULT_DOOR_LEVEL = 3`
- `TOP_LEVEL = 7`
- `PLAYER_DOOR_TRAVEL = 4`
- `PROMISE_DAYS = 14`
- `RIVAL_DAYS = 7`
- `MAX_EASE = 2`

`player_door_cap` picks the highest level within a travel-adjusted budget:

$$
\text{cap}(\text{days}) = \max\big(\{L \in [1, 7] : \text{toll}[L] \le \text{days} - 4\} \cup \{1\}\big)
$$

At `days = 14`, `cap = 3` because `toll[3] = 8 <= 10`. `home_doors` expands BFS layers up to the mean territory area without merging rival seats.

`WayOut` runs when a door borders one seat with `ratio < 1`. It sets $\text{budget} = (14 - 4) \cdot \text{ratio}$ and eases the guard by up to 2 levels while staying at least level 1.

`cut_rivals` enforces at least 7 days between rival seats. While total rival effort stays below 7, it raises the leg door maximizing `(level, level < min(cap, 7), -i)`. When no door can rise, it records a shortfall reason: `SEA`, `PORTAL`, `OPEN`, `CAPPED`, or `TOP`.

`upgrade_to_garrisons` runs on sealed chokepoints verified by `is_sealed_chokepoint` (`CHOKEPOINT_RADIUS = 7`, `MIN_SIDE_TILES = 4`):

- `QuestBarrier` runs first: `QUEST_GUARD_SHARE = 0.40`, max 1 per level, `MIN_QUEST_LEVEL = 3`, `hero_level = clip(2 * guard_level, 4, 14)`.
- `Garrison` runs next: `GARRISON_SHARE = 0.65`, max 3 per level, levels 2 through 7, `allow_random = False`.

## Roads and autotiling

Sources: `vcmi_mapgen/core/steps/roads/network.py`, `vcmi_mapgen/core/steps/roads/route.py`, `vcmi_mapgen/core/steps/roads/straight.py`, `vcmi_mapgen/core/steps/roads/sites.py`, `vcmi_mapgen/core/steps/roads/step.py`, and `vcmi_mapgen/vcmi/tiles.py`.

Constants tune routing cost and geometry:

- `TURN = 0.5`
- `PENALTY = 2.0`
- `SHARE = 0.1`
- `RATE = 0.25`
- `MIN_RATE = 0.01`
- `COURTESY = 12.0`
- `LIFT = 4.0`
- `HUG = 16.0`
- `SQUARE = 48.0`

Corpus `RoadRules` derives `penalty = max(1.0, odds(on_dominant) / odds(land_dominant))` and `share = median(road / walk)`.

Routing searches 4-connected states $(u, k, b)$ that forbid immediate U-turns. Each step pays:

$$
\text{cost} = (1.0 \text{ if dominant else penalty}) + 12.0 \cdot \text{shy} + 4.0 \cdot \text{lift} + (0.5 \text{ if turn else } 0)
$$

Strict `apart` rejects steps triggering `_squares_step` or `_near_road`. Fallback `soft_apart` allows them with penalties $+48.0$ (`SQUARE`) and $+16.0$ (`HUG`).

`straighten` fills valid `corner_joins` that do not trigger `completes_square` and are not already 4-connected. `RoadsStep.run` iterates `lay` and `straighten`, dropping refused lift tiles.

Autotiling in `vcmi_mapgen/vcmi/tiles.py` encodes neighbors in `_N8` order. Orthogonal road bits use `ROAD_FOUR_BITS = 0b01011010` (`N=2`, `W=8`, `E=16`, `S=64`). `road_frame_edges(od, om)` flips `W` and `E` when `om & 1`, and flips `N` and `S` when `om & 2`. Variant choice uses `VARIANT_SHARE = 0.25` with the deterministic index `sorted(opts)[(x * 7 + y * 13) % len(opts)]`.
