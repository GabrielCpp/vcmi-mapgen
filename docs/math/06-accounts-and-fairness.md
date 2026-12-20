# Accounts, compensation, and fairness

This page covers the economic, hero, and army accounts, `SeatPlan` compensation across steps 9 (`loot`) and 14 (`roads`), and the pack judge criteria.

## Town and gold account

Sources: `vcmi_mapgen/core/reading/accounts.py` and `vcmi_mapgen/vcmi/catalog/tables.py`.

Accounts evaluate seats at `ACCOUNT_DAYS = (14, 28, 40)` with `HORIZON = 40`, `TOWN_GOLD = 1000`, and `CITY_HALL_DAILY = 1000`.

Resource gold equivalents and daily mine yields are:

| Resource | `GOLD_PER` | Daily mine yield | `BUILD_DEMAND_AT_40` |
|---|---|---|---|
| Wood, ore | `250` | `2` | `90` |
| Mercury, sulfur, crystal, gems | `500` | `1` | `30` |
| Gold | `1` | `1000` | Uncapped |

Non-gold demand cap at day $d$ scales linearly to day 40:

$$
\text{cap}(\text{res}, d) = \text{round}\!\left(\text{BUILD\_DEMAND\_AT\_40}[\text{res}] \cdot \min\!\left(1, \frac{\max(d, 1)}{40}\right)\right) \cdot \text{GOLD\_PER}[\text{res}]
$$

Market sell rate equals $\min((m + 1) / 20.0, 0.5)$ where market count $m$ is $1$ for $d \le 14$, $3$ for $15 \le d \le 28$, and $5$ for $d > 28$. That produces sell rates $0.10$, $0.20$, and $0.30$. Converted gold value is:

$$
\text{value} = \min(\text{amount}, \text{cap}) + \text{round}\!\big(\max(0, \text{amount} - \text{cap}) \cdot \text{rate}\big)
$$

## Hero and army accounts

Sources: `vcmi_mapgen/core/reading/hero.py`, `vcmi_mapgen/core/reading/army.py`, and `vcmi_mapgen/core/reading/development.py`.

The hero account sums `hero_power` across `Quest` (timed at $\max(\text{days\_to\_hut}, \text{days\_to\_artifact})$), `Gift`, `Reward`, `Prison`, `hero_gain`, unclaimed artifacts and scrolls, and held prize slots.

The army account scores creatures by VCMI `ai_value`. It sums one-time `Quest`, `Gift`, `Reward`, `Joiner`, `Prison`, and expected bank payouts. It adds dwelling income `Income(week, week // 7, days)` plus a home-linked `dwelling_one` bonus and home `TownPay` (`PAY_LEVELS = (1, 2, 3)`).

## `SeatPlan` and four compensation levers

Sources: `vcmi_mapgen/core/planning/seat_plan.py`, `vcmi_mapgen/core/placement/pile.py`, `vcmi_mapgen/core/placement/rewards.py`, `vcmi_mapgen/core/steps/loot/home.py`, `vcmi_mapgen/core/planning/town_pay.py`, and `vcmi_mapgen/core/steps/roads/step.py`.

`SeatPlan` credits each unique tile only to the first seat reaching it within `HORIZON = 40`. Four levers equalize trailing seats:

1. **Resource piles** (`vcmi_mapgen/core/placement/pile.py`): `PILE_FILL = 3.6`, `SCATTER_FILL = 1.0`, `LEAN = 0.75`, `RICH = 3.0`, `NON_GOLD_RICH = 1.35`, `GOLD_BIAS_FACTOR = 1.25`, and `GOLD_BIAS_WEIGHT = 3.0`. Seat multiplier is:

$$
f_s = \text{clip}\!\left(1 + \frac{g_s}{p_s},\; 0.75,\; 3.0\right)
$$

2. **Hero Seer Huts** (`vcmi_mapgen/core/steps/loot/home.py`, `vcmi_mapgen/core/steps/roads/step.py`): `HUT_CAP = 16000`, `CAP_SHARE = 0.40`, cap $\max(16000, \text{round}(0.40 \cdot \text{mean\_bar}))$, and minimum gap threshold `1500`. `RoadsStep.gifts` provides a fallback when a home has `no_room`.

3. **Army compensation** (`vcmi_mapgen/core/placement/rewards.py`): `ARMY_CAP = 24000`, `CAP_SHARE = 0.40`, `ARMY_LEAST = 1000`, `JOIN_SHARE = 4`, `JOIN_MOST = 2900`, `BOX_COUNT = 4`, and `BOX_MOST = 6000`.

4. **`TownPay`** (`vcmi_mapgen/core/planning/town_pay.py`): With pillar floor $p = \text{round}(0.75 f, 3)$, gaps are:

$$
\text{gap}_t = \max(0, p \cdot \max t - t), \qquad
\text{gap}_a = \max(0, p \cdot \max a - a)
$$

$$
\text{rest} = \max\!\big(0,\; \max(0, f \cdot \max \text{total} - \text{total}) - \text{gap}_t - \text{gap}_a\big)
$$

`rest` splits 50/50 between town and army. `_rising` enforces monotonic growth across horizons. Five scheduled payouts fall on `PAY_DAYS = (8, 15, 22, 29, 36)`:

$$
\left(c_{14},\; \frac{c_{28} - c_{14}}{2},\; \frac{c_{28} - c_{14}}{2},\; \frac{c_{40} - c_{28}}{2},\; \frac{c_{40} - c_{28}}{2}\right)
$$

Building thresholds grant City Hall at $\ge 32000$ (deducting $1000 \cdot \max(0, \text{day} - 8)$), Market at $\ge 10000$, and Citadel at $\ge 12000$, with `LACKING_CAP = 2500`.

## Pack judge

Sources: `vcmi_mapgen/cli/pack/judge.py`, `vcmi_mapgen/core/reading/development.py`, and `vcmi_mapgen/core/planning/town_pay.py`.

Total seat score is $\text{total} = \text{town} + \text{hero} + \text{army}$. Fairness floors depend on player count:

| Players | Total floor $f$ | Pillar floor $\text{round}(0.75 f, 3)$ |
|---|---|---|
| 2 or 3 | `0.50` | `0.375` |
| 4 | `0.40` | `0.300` |
| 5 or more (`MANY_SEATS_FLOOR`) | `0.33` | `0.248` |

A map passes the pack judge when all four checks hold:

- `seats == recipe.players`
- `fair_share >= floor`
- `worst_mine_days <= 14`
- `pillar_share >= p_floor`
