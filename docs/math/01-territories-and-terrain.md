# Territories, terrain, water, painting, and border walls

This page covers step 1 (`terrain`) and the border-wall rules shared with step 2 (`vegetation`).

## Place draws

Source: `vcmi_mapgen/core/steps/terrain_gen/place_draws.py`.

Constants fix the area bounds and neighborhood size:

- `MIN_PLACE_AREA = 60`
- `SIZE_FLOOR = 30`
- `HOME_FLOOR = 150`
- `NEAREST_RECORDS = 5`

To pick a place count $n$, the selector filters corpus records minimizing $|c_{\text{players}} - P|$. It sorts matching records by $(|\ln(c_{\text{land}} / L)|, c_{\text{places}}, c_{\text{land}})$ and draws one uniformly from the top 5. It then scales and clamps:

$$
n = \max\!\left(2P + 1, \min\!\left(\text{round}\!\left(r_{\text{places}} \frac{L}{r_{\text{land}}}\right), \left\lfloor \frac{L}{60} \right\rfloor\right)\right)
$$

Role drawing assigns $P$ `HOME` slots and $n - P$ remaining slots weighted by the sample count $|\text{rel\_size}[r]|$ of each non-home role. Size drawing samples $s_i \sim U(\text{rel\_size}[r_i])$ and scales each area:

$$
a_i = \max\!\left(30, \text{round}\!\left(s_i \frac{L}{\sum_j s_j}\right)\right)
$$

Each `HOME` place enforces $a_i \ge 150$. Home-room sizing in `vcmi_mapgen/core/steps/terrain_gen/homes.py` and `vcmi_mapgen/core/steps/terrain_gen/shapes_first.py` sets `HOME_ROOM = 215` and chooses:

$$
a_{\text{home}} = \max\!\left(215, \text{round}\!\left(\min\!\left(\text{cap}, \text{budget}, \frac{\text{tiles}}{2k}\right)\right)\right)
$$

## ShapesFirst and region growth

Sources: `vcmi_mapgen/core/steps/terrain_gen/shapes.py`, `vcmi_mapgen/core/steps/terrain_gen/layout.py`, `vcmi_mapgen/core/steps/terrain_gen/macro.py`, `vcmi_mapgen/core/steps/terrain_gen/outline.py`, and `vcmi_mapgen/core/grid/quota.py`.

`spread_anchors` runs on `main_land(land)`. For each anchor pick it draws `CANDIDATES = 10` free tiles and chooses the tile maximizing:

$$
\left(\min_{a} \left((x_j - x_a)^2 + (y_j - y_a)^2\right),\; -j\right)
$$

`grow_regions` and `claim_regions` run a 4-neighbor Dijkstra flood using `JITTER = 1.4` and `value_noise(W, H, cell=5, rng)`. Each tile entry cost lies in $[1.0, 2.4]$:

$$
c(x, y) = 1.0 + 1.4 \cdot \frac{\text{noise}[y][x] + 1.0}{2.0}
$$

Each region stops when it hits its quota `caps[i]`. Leftover tiles attach via 4-neighbor BFS in `attach_leftovers`. Unreachable components become pocket places.

`grow_around` and `grow_homes` call `quota.flood` with `REACH = 4.0` and noise `outline_sway / 4.0`. With equivalent radius $R = \sqrt{\text{size} / \pi}$ and `SWAY = 0.22`, the sway combines two octaves at cells $\max(2, \text{round}(R))$ (amplitude $1.0$) and $\max(2, \text{round}(R / 2))$ (amplitude $0.5$), scaled by $0.22 R$. Unclaimed fragments smaller than 30 tiles are cleared.

## PlannedFront and quota flood

Sources: `vcmi_mapgen/core/steps/terrain_gen/planned.py` and `vcmi_mapgen/core/grid/quota.py`.

`choose_plan` filters corpus records with exactly $P$ owned sites. It sorts them by $(|\ln(\max(1, r_{\text{land}}) / \max(1, L))|, r_{\text{land}})$ and samples one uniformly from the top 5.

`plan_sites` applies one of 8 dihedral symmetries (`which & 4` swaps $x, y$, `which & 1` flips $x$, `which & 2` flips $y$). It adds uniform jitter in $[-0.03, 0.03]$ (`JITTER = 0.03`) and clamps coordinates to $[0, 1]$. `snap_sites` assigns each normalized site to the nearest free land tile by squared Euclidean distance.

Per-site noise fields sum two octaves:

$$
N_i = \sum_{(c, a) \in \{(6, 1.0),\, (18, 0.4)\}} a \cdot \text{value\_noise}\!\left(\text{side}, \text{side}, \max\!\left(2, \left\lfloor \frac{\text{side}}{c} \right\rfloor\right), \text{rng}\right)
$$

`quota_flood` pops region $i$ from a min-heap ordered by $(\text{held}_i / T_i, i)$, where $T_i = s_i \cdot \text{total}$. Each region expands its frontier by key (`REACH = 4.0`):

$$
k_i(x, y) = \sqrt{(x - s_{i,x})^2 + (y - s_{i,y})^2} + 4.0 \cdot N_i[y][x]
$$

Up to `BALANCE_ROUNDS = 400` swap rounds move non-site, non-cut-vertex border tiles from region $j$ to 4-neighbor $i$ when $\text{share}_i < 1$, $\text{share}_j > \text{share}_i$, $\text{count}_i < T_i$, and $(\text{count}_j - 1) / T_j \ge (\text{count}_i + 1) / T_i$.

## Homes

Sources: `vcmi_mapgen/core/steps/terrain_gen/homes.py`, `vcmi_mapgen/core/steps/terrain_gen/layout.py`, and `vcmi_mapgen/core/steps/terrain_gen/coastline.py`.

Constants control home selection:

- `HOME_DRAWS = 12`
- `CORE_SIDE = 7`
- `HOME_ROOM = 215`
- `SITE_CANDIDATES = 10`
- `ROOM_FILL = 0.9`

`room_side()` equals $\lceil \sqrt{150} \rceil = 13$. The placer tests odd sides $s \in \{13, 11, \dots, 3\}$ and picks the largest side yielding at least $k$ roomy tiles, where a centered $s \times s$ square holds at least $0.9 s^2$ land tiles.

Across up to 12 trials, each pick samples $\min(10, |\text{free}|)$ candidates enforcing Chebyshev clearance $\ge 13$. It selects the candidate maximizing the minimum 4-neighbor BFS walking distance to existing homes. Trials maximize the pair $(\text{clear}, \text{gap})$ with $\text{gap} = \min_{i < j} d(s_i, s_j) / L$. Search stops early when `clear` is true and `gap >= target_gap` (the first quartile of `stats.home_separation`).

## Territories, borders, and doors

Sources: `vcmi_mapgen/core/steps/terrain_gen/territories.py`, `vcmi_mapgen/core/steps/terrain_gen/border_kinds.py`, and `vcmi_mapgen/core/reading/territories.py`.

Constants bound door density and wall sizing:

- `MAX_DOORS = 2`
- `MAX_HOP = 2`
- `STRETCH = 1.4`
- `LAND_BAND = 2.0`
- `WALL_WIDTHS = (1, 3, 4)`

`draw_territory_record` restricts records to $|\ln(c_{\text{land}} / L)| \le \ln 2.0$. It picks the player count minimizing $(|p - P|, p)$ among groups with at least 5 records. It sorts candidates by $(|\ln(c_{\text{land}} / L)|, c_{\text{territories}}, c_{\text{land}})$ and samples one uniformly from the top 5.

The home budget is $L \cdot r_{\text{home\_share}}$, falling back to $L / \max(1, r_{\text{territories}})$. `draw_partition` grows home territories from the territory minimizing $(\text{area}[t], t)$, claiming an unowned 4-adjacent place with $0 < \text{size}[p] < 2(\text{budget} - \text{area}[t])$. `group_neutral` assigns leftovers. `merge_dull` merges the smallest neutral territory below `record.prize_tiles` into the neighbor sharing the most border tile pairs.

`draw_kinds` builds a weighted Kruskal spanning forest using edge priority $-(U^{1/w})$ where $w = P(\text{OPEN} \cup \text{GATED} \mid r_a, r_b)$. Forest edges draw from $\{\text{GATED}, \text{OPEN}\}$. Remaining edges draw from $\{\text{CLOSED}, \text{GATED}, \text{OPEN}\}$.

`short_doors` assigns each door candidate to the zone pair minimizing $d(\text{centre}[t_a], \text{mid}) + d(\text{mid}, \text{centre}[t_b])$. Iterating candidates in ascending `(length, tp)` order, it adds a door unless both ends share a union-find component, the hop count is at most 2, and the door-graph Dijkstra walk is at most $1.4 \cdot \text{length}$. `draw_doors` allows up to 2 doors per territory pair.

## Role assignment

Sources: `vcmi_mapgen/core/steps/terrain_gen/roles.py` and `vcmi_mapgen/core/steps/terrain_gen/place_draws.py`.

For each non-`HOME` role $r$ with corpus area shares $\{s_1, \dots, s_m\}$, let $x = \ln(\max(\text{share}, 10^{-9}))$ and $s_i' = \ln(\max(s_i, 10^{-9}))$. Silverman's bandwidth is $h = 1.06 \cdot \sigma \cdot m^{-0.2}$, substituting $\sigma = 1.0$ when $\text{std}(s') = 0$. The log-density score is:

$$
\text{score}_r(\text{share}) = \ln\!\left(\frac{m}{\text{total}}\right) + \ln\!\left(\max\!\left(10^{-12},\; \frac{1}{m h \sqrt{2\pi}} \sum_{i=1}^{m} \exp\!\left(-\frac{(x - s_i')^2}{2h^2}\right)\right)\right)
$$

`POCKET` applies only when $\deg(p) = 1$. `PASS` applies only when a neighbor lies in another territory. When no role matches, the fallback is `[MIDDLE]`.

A Metropolis sampler runs `SWEEPS = 40` sweeps ($40 \cdot |\text{free}|$ proposals). Pair affinity uses Laplace smoothing with marginals $m_a = (\text{ends}[a] + 0.5) / (2 \cdot \text{total})$:

$$
\text{affinity}[a, b] = \ln\!\left(\frac{(\text{pair}[a, b] + 0.5) / \text{total}}{m_a m_b \cdot (1 \text{ if } a = b \text{ else } 2)}\right)
$$

Each proposal computes $\Delta E = (-\text{score}_{\text{new}} + \text{score}_{\text{old}}) - \sum_{q \in \text{nbr}} (\text{affinity}[\text{new}, r_q] - \text{affinity}[\text{old}, r_q])$. The sampler accepts when $\Delta E \le 0$ or $U(0, 1) < e^{-\Delta E}$.

## Value noise, water, and underground

Sources: `vcmi_mapgen/core/grid/noise.py`, `vcmi_mapgen/core/steps/terrain_gen/macro.py`, `vcmi_mapgen/core/steps/terrain_gen/water.py`, `vcmi_mapgen/core/steps/terrain_gen/coastline.py`, `vcmi_mapgen/core/steps/terrain_gen/islands.py`, and `vcmi_mapgen/cli/steps.py`.

Bilinear `value_noise` creates a lattice of size $(\lfloor W / \text{cell} \rfloor + 2) \times (\lfloor H / \text{cell} \rfloor + 2)$ filled with $U(-1, 1)$. For fractional coordinates $(f_x, f_y)$:

$$
v(x, y) = (1 - f_y)\big((1 - f_x)g_{00} + f_x g_{01}\big) + f_y\big((1 - f_x)g_{10} + f_x g_{11}\big)
$$

`NoiseForm` thresholds noise at the sorted quantile index $\lfloor \text{frac} \cdot (WH - 1) \rfloor$. Values at or below that threshold become water. Fractions at or below $0.01$ produce no water. `normal` uses $\text{cell} = \max(6, \min(W, H) // 5)$. `islands` draws water fraction $w_f \sim U(0.45, 0.60)$ with $\text{cell} = \max(4, \min(W, H) // 10)$.

`TopologyForm` configures `COASTS = {"shapes": 2.0, "planned": 4.0}`. Its sway field combines two noise octaves at cells $\max(2, \text{size} // 9)$ and $\max(2, \text{size} // 24)$ as $\text{coast} \cdot (n_0 + 0.5 n_1)$. `front_of` sets `first = ceil(width / 2)` and ranks tiles by 8-connected chamfer distance (weights $1$ and $\sqrt{2}$) plus $\text{coast} - \overline{\text{coast}}$. `edge_front` uses `EDGE_CELLS = 8`, `SMOOTH = 2.5`, and `TAPER = 4.0`, ranking by $\text{depth} + 4.0(1 - \text{height}) + \text{sway} - \min(\text{sway})$. The kept room margin is $\text{reach} + 2.0 + 0.5 \cdot \text{coast}$.

Flooding enforces four invariants with bisection depth `MAX_SPLIT_DEPTH = 4`:

- Each touched place retains at least $\text{area}_p / 2$ tiles.
- The widened land `_wide(land, link_width(side))` with `link_width(side) = min(8, max(3, side // 24))` stays in one component, or at most `masses` components each holding at least `MASS_SHARE * land_tiles`.
- Every 8-connected home path satisfies $d_{ij} \le 1.35 \cdot \max(1, d_\infty(i, j)) + 6.0$ (`MAX_HOME_DETOUR = 1.35`, `DETOUR_SLACK = 6.0`).
- Split mass balance satisfies $\min(\text{home\_comp}) \ge 0.5 \cdot \max(\text{home\_comp})$.

`raise_islands` in `vcmi_mapgen/core/steps/terrain_gen/islands.py` uses `STRAIT = 3`, `MIN_TILES = 4`, and rim growth weight $\deg^3$.

Underground `_tunnel_mask` in `vcmi_mapgen/core/steps/terrain_gen/macro.py` computes `budget = max(1, round(land_frac * W * H))` and `n_caverns = max(3, min(8, budget // 90))`. Cavern radii scale as:

$$
r = \max\!\left(3.0,\; 0.7 \sqrt{\frac{\text{budget}}{n_{\text{caverns}} \pi}}\right) \cdot U(0.7, 1.4)
$$

Tiles within $d \le r(0.75 + 0.35 \cdot \text{noise})$ become land. Prim's MST plus $\lfloor n_{\text{caverns}} / 4 \rfloor$ loop edges link caverns via `carve_corridor`, a drunken walk using a $3 \times 3$ brush (`half_w = 1`), step $0.8 \hat{u} + U(-0.6, 0.6)$, clamped to $[1, W - 2] \times [1, H - 2]$.

## Painting and border walls

Sources: `vcmi_mapgen/core/steps/terrain_gen/paint.py`, `vcmi_mapgen/core/steps/terrain_gen/texture.py`, `vcmi_mapgen/core/planning/borders.py`, and `vcmi_mapgen/core/reading/paint.py`.

Constants govern grading and Gibbs texturing:

- `THETA_QUANTILE = 10` (first-decile dominant floor)
- `MIN_SAMPLES = 30`
- `MAX_HALF_DEPTH = 3`
- `SWEEPS = 3`
- `MIN_CONTEXT = 10`
- `SMOOTH_VOTES = 3`
- `MAX_RESTORE_ROUNDS = 4`

`band_widths` sets $W_{pq} = \min(3, \lfloor (w + 1) / 2 \rfloor)$. Crossing probability across depth $d$ is:

$$
P_{\text{cross}}(d, W_{pq}) = \frac{W_{pq} - d - 0.5}{2 W_{pq}}
$$

Sequential smoothing flips a tile when at least 3 of its 4-neighbors share the target terrain. Accent count draws from $\text{Poisson}(\text{accent\_rate}[d_p] \cdot |\text{inner}_p| / 100)$, weighted by `chain4.horiz` plus `chain4.vert`.

Texture refinement runs 3 randomized Gibbs sweeps. When $\sum \text{chain4.full}[(l, u, r, d)] \ge 10$, it samples from `full`. Otherwise it samples from $\text{horiz}[(l, r)] + \text{vert}[(u, d)]$. Underground `texture_boundaries` restricts edits to Chebyshev `BAND = 2` and falls back to `chain.marg`.

Border wall widths use `WALL_WIDTHS = (1, 3, 4)` for hop counts $1$, $2$, and $\ge 3$ (or `None`). Those widths remain constant across all map sides. `wall_shares` allocates `half = floor((d + 1) / 2)` (giving $2$ for both $d = 3$ and $d = 4$) and reserves full depth $d$ around openings. `deep_pairs` collects tile pairs with $2 \le d_\infty(t, n) \le d$.
