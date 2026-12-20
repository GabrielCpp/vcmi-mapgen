# Vegetation and connectivity

This page covers step 2 (`vegetation`), including the protected web, all three vegetation samplers, interior ponds, and border sealing.

## Walkable web and entrance bands

Sources: `vcmi_mapgen/core/planning/web.py`, `vcmi_mapgen/core/planning/entrances.py`, and `vcmi_mapgen/core/grid/paths.py`.

Constants fix spacing and opening widths:

- `SPACING = 6`
- `ENTRANCE_W = 3`
- `LONG_FRONT = 20`
- `MAX_ENTRANCES = 2`
- `MIN_ENTRANCE_SEP = 12`
- `DOOR_W = 1`
- `OPEN_FRAC = 0.5`
- `MIN_W = 3`

In isolated mode, the first entrance representative is the tile nearest the front centroid. A second representative is added when $|T_a| \ge 20$ and the farthest Chebyshev tile satisfies $d_\infty \ge 12$. Each band spans `ENTRANCE_W = 3` tiles, except doors (`DOOR_W = 1`) and `OPEN` borders (full front).

In corpus-open mode, opening count is $k = \min(|F|, \max(3, \text{round}(\text{open\_frac} \cdot |F|)))$. When fewer than 2 neighbor fronts exist, an antipodal fallback opens opposite sides of the zone.

Farthest-point sampling picks interior nodes separated by $d_2^2 \ge 36$. Prim's algorithm joins those nodes, gate representatives, and `extra_nodes` via 8-connected geodesic BFS paths. `ZoneCanvas` applies `corner_sides` twice to widen tight diagonal bends.

## `RoutesSampler` and interior ponds

Sources: `vcmi_mapgen/core/steps/vegetation/routes/net.py`, `vcmi_mapgen/core/steps/vegetation/routes/sampler.py`, and `vcmi_mapgen/core/steps/vegetation/ponds.py`.

`RoutesSampler` is the default sampler. Its constants are:

- `STRETCH = 1.4`
- `SPAN = 0.6`
- `BEND = 3.0`
- `BAND = 0`
- `BLUR = 1`
- `TOP_UP = 3`

Farthest-point sampling spaces waypoints by $0.6 \sqrt{|ts|}$. Iterating pairs in ascending `(d_inf, (i, j))` order, the builder inserts a route whenever graph distance exceeds the stretch cap:

$$
d_G(i, j) > 1.4 \cdot d_\infty(n_i, n_j)
$$

Thick spines fill diagonal steps so routes remain 4-connected. The openness field combines route distance $d(x, y)$ with standardized noise $\tilde{\eta}(x, y)$ produced by box-blurring i.i.d. $U(0, 1)$ twice with a $3 \times 3$ kernel:

$$
\text{field}(x, y) = -\big(d(x, y) + 3.0 \cdot \tilde{\eta}(x, y)\big)
$$

`BAND = 0` keeps tiles with $d \le 0$ open. Planting runs up to `TOP_UP = 3` top-up passes to reach target density.

Interior ponds in `vcmi_mapgen/core/steps/vegetation/ponds.py` use `POND_RATE = 0.0025`, `MAX_PONDS_PER_ZONE = 2`, and `TRIES_PER_POND = 24`. Zones with fewer than 12 interior tiles skip ponds.

## `FieldSampler` and planting

Sources: `vcmi_mapgen/core/steps/vegetation/field/cellular.py`, `vcmi_mapgen/core/steps/vegetation/field/sampler.py`, and `vcmi_mapgen/core/steps/vegetation/planting.py`.

`FieldSampler` generates a Worley cellular field using:

- `SEED_DENSITY = 0.02`
- `SPACING = 0.7`
- `TRIES = 30`
- `PAD = 4`

Blue-noise seed placement enforces minimum gap $0.7 / \sqrt{0.02} \approx 4.9497$ tiles. Each tile evaluates the gap between its second-nearest and nearest seeds without post-hoc smoothing:

$$
\text{field}(x, y) = d_{(2)}(x, y) - d_{(1)}(x, y) + 10^{-3} \cdot U(0, 1)
$$

Planting uses `MAX_COVERAGE = 0.95`, `FILL_TRIES = 12`, and `FILL_CHECKS = 3`. Edge-bin target coverage is $\text{clip}(\text{target} \cdot P_e / \overline{P}, 0, 0.95)$. `np.quantile` thresholds the field into a target mask. `Planter.cover` ranks candidate footprints by $\text{gain} - \text{spill} \ge 0$.

## `GibbsSampler` marked point process

Sources: `vcmi_mapgen/core/steps/vegetation/gibbs/sampler.py`, `vcmi_mapgen/core/steps/vegetation/gibbs/energy.py`, `vcmi_mapgen/core/steps/vegetation/model.py`, `vcmi_mapgen/corpus/mine/vegetation.py`, and `vcmi_mapgen/core/priors/vegetation.py`.

Only `gibbs` reads the mined terrain priors in `data/pp/veg_<terrain>.json`.

### Corpus estimators

Edge-bin anchor intensity for category $c$ and edge bin $e$ uses symmetric smoothing:

$$
L[c, e] = \frac{\text{anch}[c][e] + 0.25}{\text{tiles\_per\_ebin}[e] + 0.5}
$$

Ring pair denominators count exact valid offsets at Chebyshev radius $r \in \{0, \dots, 6\}$: $D[0] = |ts|$ and $D[r] = \sum_{d_\infty(\delta)=r} |\{t \in ts : t - \delta \in ts\}|$. Pair correlation is:

$$
g_{ab}(r) = \frac{N_{ab}(r) / D[r]}{\lambda_{\text{tot}}[a] \cdot \lambda_{\text{tot}}[b]}
$$

Geyer interaction potentials for $r \in \{0, 1, 2\}$ clamp log ratios relative to the reference ring $r = 4$:

$$
\theta_{ab}(r) = \text{clip}\!\left(\ln\!\left(\frac{g_{ab}(r)}{g_{ab}(4)}\right), -1.5, 1.5\right)
$$

The potential falls back to $0.0$ when $N_{ab}(4) < 30$ or $N_{ab}(r) < 30$. Spatial clustering uses $6 \times 6$ cells (`CELL = 6`) requiring at least 10 cells. From cell count mean $m$ and Fisher index $F = \text{var} / m$:

$$
\sigma = \sqrt{\max\!\left(0,\; \ln\!\left(1 + \frac{\max(0, F - 1)}{m}\right)\right)}
$$

### Cox field, Geyer energy, and Papangelou intensity

With `COX_CELL = 7`, the Cox latent intensity multiplier uses standardized Gaussian noise $\tilde{G}(u)$:

$$
M(u) = \exp\!\left(\sigma \tilde{G}(u) - \frac{1}{2}\sigma^2\right)
$$

When $\sigma \le 0$, $M(u) = 1$. Geyer energy caps neighbor counts at `SAT = 2` within interaction radius `RINT = 2` (`KW = 5`):

$$
E(u, c) = \sum_{c_o} \sum_{r=0}^{2} \theta[c, c_o, r] \cdot \min\!\big(n_{c_o}(r), 2\big)
$$

The conditional Papangelou intensity at tile $u$ for category $c$ (`BORDER_W = 2.5`) is:

$$
\lambda^*(u, c) = \exp\!\big(\alpha + \alpha_c + \text{att}(u) + E(u, c)\big) \cdot L[c, \text{eb}(u)] \cdot M(u)
$$

### Metropolis-Hastings sampling and steering

The sampler runs `STEPS_PER_TILE = 40` iterations per tile with `STACK_CAP = 2`. Each step proposes a birth or death with equal probability:

$$
A_{\text{birth}} = \min\!\left(1,\; \frac{\lambda^*(u, c) \cdot N_t}{(N_{\text{objs}} + 1) \cdot q_c(c)}\right), \qquad
A_{\text{death}} = \min\!\left(1,\; \frac{N_{\text{objs}} \cdot q_c(c)}{\max(\lambda^*(u, c) \cdot N_t,\; 10^{-300})}\right)
$$

Category offsets $\alpha_c$ update at 20%, 35%, and 50% progress by:

$$
\Delta \alpha_c = \text{clip}\!\left(\ln\!\left(\frac{\max(n_{\text{exp}}, 10^{-3})}{\max(n_{\text{cat}}, 0.5)}\right), -0.9, 0.9\right)
$$

The global offset $\alpha$ updates at 65% and 80% progress using the Boolean coverage exponent $c = -\ln(\max(10^{-6}, 1 - \min(f, 0.999)))$:

$$
\Delta \alpha = \text{clip}\!\left(\ln\!\left(\frac{c_{\text{tgt}}}{\max(c_{\text{cur}}, 10^{-6})}\right), -0.9, 0.9\right)
$$

## Connectivity and border sealing

Sources: `vcmi_mapgen/core/steps/vegetation/connect.py`, `vcmi_mapgen/core/steps/vegetation/canvas.py`, `vcmi_mapgen/core/steps/vegetation/border_plan.py`, and `vcmi_mapgen/core/planning/borders.py`.

`keeps_connected` and `frees_connected` test 8-connected reachability to the protected web across both window and zone-local masks.

Border sealing uses `MAX_CUT = 4` across target pairs from `closing_pairs` plus `deep_pairs`. A greedy loop selects the blocking tile covering the most open pairs. `_Walls` uses 4-connected union-find while open flooding uses 8-connectivity, because heroes slip diagonally between corner-touching walls. Sealing rejects any cut exceeding 4 tiles or touching the protected web, and `bridges` enforces continuity on `plan.web` tiles.
