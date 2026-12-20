# Army curve, guards, and Keepers

This page covers the strength ladder, creature stack sizing, prize pricing, Keeper splits, and `claims_of` used across steps 3, 5, 6, 9, 10, and 12.

## Army curve and guard ladder

Source: `vcmi_mapgen/core/priors/army.py`.

Constants fix the curve shape:

- `RATIO = 2.0`
- `WEEKLY_GROWTH = 1.1`
- `DEFAULT_ARMY = ((0, 2000), (7, 6000), (14, 14000), (28, 45000), (56, 130000), (112, 330000), (168, 550000))`

Between anchor points $(d_0, s_0)$ and $(d_1, s_1)$, the curve interpolates log-linearly:

$$
\text{army}(d) = s_0 \left(\frac{s_1}{s_0}\right)^{(d - d_0) / (d_1 - d_0)}
$$

Its exact inverse is:

$$
\text{day}(S) = d_0 + (d_1 - d_0) \frac{\ln(S / s_0)}{\ln(s_1 / s_0)}
$$

Guard level $L$ converts opening day to guard strength via `RATIO = 2.0`:

$$
\text{strength}(L) = \frac{\text{army}(\text{days}(L))}{2.0}
$$

`level_of(S)` selects $\arg\min_L |\ln(S / \text{strength}(L))|$. `opening_day(S)` returns the matching toll day when exact or $\text{round}(\text{army.day}(2.0 \cdot S))$.

## Creature stacks

Sources: `vcmi_mapgen/core/placement/stack.py` and `vcmi_mapgen/core/model/artifact.py`.

Constants bound stack counts and tier limits:

- `COUNT_MIN = 5`
- `COUNT_MAX = 100`
- `TOWN_LEVELS = 7`
- `RANDOM_MONSTER_SHARE = 0.35`
- `MAX_GUARD_LEVEL = {"treasure": 2, "minor": 3, "major": 5}`

To account for weekly monster growth, starting strength deflates by the opening week:

$$
\text{starting\_strength}(L) = \frac{\text{strength}(L)}{1.1^{\lfloor \text{days}(L) / 7 \rfloor}}
$$

When a requested floor exceeds $\text{strength}(L)$, it deflates by $1.1^{\lfloor \text{opening\_day}(\text{floor}) / 7 \rfloor}$.

`_pick` sets creature count to $\max(1, \text{whole}(\text{strength} / \text{creature\_strength}(c)))$, using `ceil` when `up` is true and `round` otherwise. It filters to $[5, 100]$ for standard tiers and $[1, 100]$ for `level > 7`. If no creature fits, the fallback minimizes distance outside the allowed range.

## Prize power, pricing, Keepers, and `claims_of`

Sources: `vcmi_mapgen/core/placement/power.py`, `vcmi_mapgen/core/placement/late.py`, `vcmi_mapgen/core/placement/keeper.py`, and `vcmi_mapgen/core/reading/claimed.py`.

Prize valuation constants:

- `ARTIFACT_POWER = {"treasure": 2000, "minor": 5000, "major": 10000, "relic": 20000}`
- `SCROLL_POWER = {4: 10000, 5: 20000}`
- `EXPERIENCE_WEIGHT = 1.2`
- `PRISON_BASE = 2500`
- `POINT_POWER = 1500`
- `SPELL_POWER = 500`

Pricing and Keeper constants:

- `FREE_BELOW = 1000`
- `STEEP_FROM = 7500`
- `GUARDED_FROM = 2000`
- `BIG = 10000`
- `SPLIT = 0.71`
- `LATE_DAY = 40`
- `LEAST_SHARE = 0.5`

Prize cost rises with slope 1 above 1000 and slope 2 above 7500:

$$
\text{cost} = \max(0, \text{prize} - 1000) + \max(0, \text{prize} - 7500)
$$

`price(prize)` returns `cost` when `cost >= 2000` and `0` otherwise. `front_floor` equals $0.71 \cdot \text{price}$ when `prize >= 10000`, and `price` otherwise.

When a front guard already sits before a prize, the prize's own guard requirement uses Euclidean residual strength:

$$
\text{own\_need} = \sqrt{\max(0, \text{cost}^2 - \text{front}^2)}
$$

If `big` is true, `own_need` floors at $0.71 \cdot \text{cost}$. If `own_need < 0.5 * cost`, it zeroes out.

In `vcmi_mapgen/core/reading/claimed.py`, `_kept` combines the door guard strength and the prize's own guard in quadrature:

$$
\text{together} = \sqrt{\text{strength}(\text{guard})^2 + \text{own}^2}
$$

Claim effort becomes:

$$
\text{total} = \text{days} + \max\!\Big(\text{toll}\big[\max(\text{guard}, \text{level\_of}(\text{together}))\big],\; \text{total}_{\text{prev}} - \text{days}\Big)
$$
