# Quotas, siting, scatter, and pockets

This page covers step 4 (`gameplay`), step 8 (`obelisk`), step 11 (`scatter`), step 15 (`grail`), and the pocket rules shared with steps 5 (`gated`), 9 (`loot`), and 12 (`remote`).

## Count curves and `Abundance`

Sources: `vcmi_mapgen/core/priors/counts.py`, `vcmi_mapgen/corpus/mine/counts.py`, `vcmi_mapgen/core/steps/gameplay/quota.py`, and `vcmi_mapgen/core/steps/gameplay/placer.py`.

Expected object count and overdispersion scale as power laws of playable land $L$ and player count $P$:

$$
\mu(L, P) = \exp\!\big(b_0 + b_1 \ln L + b_2 \ln \max(P, 1)\big), \qquad
\text{spread\_at}(L) = \text{spread} \cdot L^{\text{spread\_exp}}
$$

Default curve parameters $(b_0, b_1, b_2)$ are:

| Curve | Intercept $b_0$ | Land exponent $b_1$ | Players exponent $b_2$ |
|---|---|---|---|
| `MINE_CURVE` | `-1.69` | `0.61` | `0.0` |
| `TOWN_CURVE` | `-2.43` | `0.41` | `0.68` |
| `KEYMASTER_CURVE` | `-4.18` | `0.54` | `0.0` |
| `PORTAL_CURVE` | `-3.75` | `0.45` | `0.0` |

Mining compares log-linear OLS plus Nelder-Mead heteroskedastic variance fitting against Negative Binomial MLE with `LAND_CAP = 1.0` and `MIN_MAPS = 20`. Effort stretching scales by $(L / \text{land\_ref})^{b_1}$.

`spread_factor(rng, s)` returns `1.0` when $s \le 0$ and draws $\text{Gamma}(1/s, s)$ otherwise. Counts draw from Poisson (Knuth when $\mu \le 30$, normal approximation when $\mu > 30$) or stochastic rounding. Hamilton largest-remainder `split` allocates per-zone caps weighted by $|Z_i| \cdot \text{spread\_factor}(\text{zone\_spread})$.

## Siting, spacing, cover, gold, and promise

Sources: `vcmi_mapgen/core/steps/gameplay/siting.py`, `vcmi_mapgen/core/steps/gameplay/reach.py`, `vcmi_mapgen/core/steps/gameplay/bands.py`, `vcmi_mapgen/core/steps/gameplay/spacing.py`, `vcmi_mapgen/core/steps/gameplay/exclusion.py`, `vcmi_mapgen/core/steps/gameplay/gold.py`, `vcmi_mapgen/core/steps/gameplay/allocate.py`, `vcmi_mapgen/core/placement/site.py`, `vcmi_mapgen/core/reading/contest.py`, and `vcmi_mapgen/core/reading/promise.py`.

Band-balance constants are `BANDS = 8`, `SLACK = 1` (`0` for towns), `ARRIVALS = 3`, `TOWN_ROOM = 238`, and `NEIGHBOURHOOD = 3`. Cumulative spread cost sums excess across bands:

$$
\sum_{b=1}^{8} \max\!\left(0,\; \max_p C'_p(b) - \min_p C'_p(b) - \text{slack}\right)
$$

`SpotWeight` (`FLOOR = 0.05`, `POINTS = 256`) converts nearest-neighbor distance into scaled intensity $u = n \pi d_{\min}^2 / \text{tiles}$ and ratio $r(g) = f_{\text{fit}}(g) / e^{-g}$, normalized and floored at `0.05`. Candidate sampling draws Efraimidis-Spirakis keys:

$$
k = \frac{\ln(\max(r, \text{tiny}))}{w}
$$

`HardRadiusExclusion` enforces:

$$
R = \max\!\left(\sqrt{\frac{p_{10} \cdot L_{\text{total}}}{\text{count} \cdot \pi}},\; R_{\text{floor}}\right)
$$

with $R_{\text{floor}} = 0.0$ for dwellings and $6.0$ otherwise.

Footprint backing scores `cover = back_score + 2 * closed_flanks` (`FLANK_WEIGHT = 2`). Gold mines use `FAR_FLOOR = 8`, `CONTEST = 3`, and `MINE_GUARD_LVL["goldMine"] = 6`.

Promise rules guarantee early resources around every seat:

- `PROMISE_DAYS = 14`
- `PROMISE_GAP = 3`
- `OWN_GUARD = {"sawmill": 1, "orePit": 1}`
- `RARE_GUARD = 3`
- `RARE_TARGET = 11`

## Scatter intensity

Sources: `vcmi_mapgen/core/placement/intensity.py`, `vcmi_mapgen/core/placement/scatter.py`, and `vcmi_mapgen/core/steps/scatter/wild.py`.

Scatter bins tiles by edge distance (`EB = 6`), guard distance (`GB = 4`), and object distance (`OB = 4`). Each axis estimates a clamped log-intensity offset:

$$
\lambda_b = \frac{\text{cnts}_x[b] + 0.5}{\text{tile\_bins}_x[b] + 0.5 / \max(\text{base}, 10^{-9})}, \qquad
\theta_x[b] = \text{clip}\!\left(\ln\!\left(\frac{\lambda_b}{\text{base}}\right), -2.0, 2.0\right)
$$

Tile weight multiplies the three terms: $w(t) = \exp(\theta_e + \theta_g + \theta_o)$.

Category caps scale with expected count $E$ via `scaled_cap(base, E) = max(base, ceil(1.5 * E))`. Constants set:

- `CAPS = {RESOURCE_PILE: 16, REWARD_PICKUP: 8}`
- `SCATTER_ART_SHARE = 0.15`
- `OPEN_PICKUP_RATE = 0.0014`
- `WILD_GUARD_RATE = 0.0005`
- `MAX_WILD_PER_LEVEL = 2`
- `HOME_SAFE_RADIUS = 6`

## Pockets, obelisks, and the grail

Sources: `vcmi_mapgen/core/grid/pockets.py`, `vcmi_mapgen/core/steps/loot/pickups.py`, `vcmi_mapgen/core/planning/guarding.py`, `vcmi_mapgen/core/steps/obelisk/choose.py`, and `vcmi_mapgen/core/steps/grail/site.py`.

Pocket detection uses `POCKET_NOOK_BLOCKED = 4`, `ROOM_CAP = 16`, and `SEAL_CAP = 32`. `mouth_key` prefers mouths with `blocked_8 >= 4`, larger pocket size, orthogonal mouth step, and higher `adj_8`. Normalized pocket depths equal $d / \max(d)$. `sealed_by` (up to `cap = 32`) decides whether a mouth guard shields prizes inside, supplying `front = stacks.ahead(lvl)`.

Obelisk placement uses `PER_SEAT = 2`, `PUZZLE_DAYS = 100`, `APART = 3`, and `EVEN = 1.5`. `even_tiles` require $\max_s d_s \le 1.5 \cdot \min_s d_s$. Remaining travel slack splits evenly as `spare = max(100 - slowest, 0) / (2 * left)`.

Grail placement keeps tiles at least `EDGE = 9` tiles from map borders and selects the minimum under lexicographic order `(last - first, -first, tile_index)`.
