"""Fit the logistic odds of water on each surface tile over every corpus map with water, and
keep each corpus map's water target."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import cast

import numpy as np
from scipy import ndimage

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import MapState
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.placement import footprint as FP
from vcmi_mapgen.core.priors.water import (
    MIN_OPEN_SEA,
    OPEN_SEA_REACH,
    WaterPriors,
    WaterTarget,
)
from vcmi_mapgen.core.reading.ground import read_ground
from vcmi_mapgen.core.reading.places import read_places
from vcmi_mapgen.core.reading.water import (
    STATIC,
    Floats,
    Mask,
    land_labels,
    neighbour_features,
    static_features,
    water_places,
    water_target,
)

MIN_WATER = 0.02
RIDGE = 1e-3
ITERATIONS = 30


def dress_of(kinds: frozenset[str], state: MapState, water: Mask) -> tuple[Mask, Counter[str]]:
    """The surface water tiles that water decoration blocks, and how many water decorations
    of each kind stand on the water."""
    h, w = water.shape
    blocked = np.zeros_like(water)
    found: Counter[str] = Counter()
    for o in state.objs:
        kind = o.kind.lower()
        if o.level or kind not in kinds:
            continue
        cells = [
            (x, y, b)
            for x, y, b in FP.anchored_cells(o.footprint, o.x, o.y)
            if 0 <= x < w and 0 <= y < h and water[y, x]
        ]
        if cells:
            found[kind] += 1
            for x, y, b in cells:
                if b:
                    blocked[y, x] = True
    return blocked, found


def dress_target(target: WaterTarget, blocked: Mask, water: Mask) -> WaterTarget:
    """``target`` with the share of water ``blocked`` takes, the share of water that is open
    sea, and the open seas of at least ``MIN_OPEN_SEA`` tiles per water tile."""
    tiles = max(1, int(np.count_nonzero(water)))
    if not blocked.any():
        return replace(target, dress=0.0, clear=1.0, seas=1 / tiles)
    reach = ndimage.distance_transform_cdt(~blocked, metric="chessboard")
    open_sea = (reach > OPEN_SEA_REACH) & water
    labels, n = ndimage.label(open_sea, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)[1:]
    return replace(
        target,
        dress=int(np.count_nonzero(blocked)) / tiles,
        clear=int(np.count_nonzero(open_sea)) / tiles,
        seas=int(np.count_nonzero(sizes >= MIN_OPEN_SEA)) / tiles,
    )


def map_rows(catalog: Catalog, state: MapState) -> tuple[WaterTarget, tuple[Floats, Floats] | None]:
    """One surface's water target, and its feature rows and water labels over every tile
    off the rock when it holds water."""
    grid = np.array([[t.value for t in row] for row in state.terrain[0]], dtype=np.int64)
    water = cast("Mask", grid == Terrain.WATER.value)
    rock = cast("Mask", grid == Terrain.ROCK.value)
    kinds = frozenset(i.kind.lower() for i in catalog.water_decor())
    blocked, _found = dress_of(kinds, state, water)
    target = dress_target(water_target(water, rock), blocked, water)
    ground = read_ground(catalog, state, 0)
    if target.share < MIN_WATER or ground is None:
        return target, None
    places = water_places(read_places(ground, {}).labels, land_labels(~water & ~rock))
    if not places:
        return target, None
    towns = [t.cells[len(t.cells) // 2] for t in ground.towns]
    shape = (grid.shape[0], grid.shape[1])
    x = np.concatenate(
        [static_features(shape, places, towns, target.edge), neighbour_features(water)], axis=1
    )
    keep = ~rock.ravel()
    return target, (x[keep], water.ravel()[keep].astype(np.float64))


def irls(x: Floats, y: Floats) -> Floats:
    """The ridge-regularised logistic coefficients of ``y`` on ``x`` by Newton steps."""
    beta: Floats = np.zeros(x.shape[1])
    for _ in range(ITERATIONS):
        p: Floats = 1 / (1 + np.exp(-(x @ beta)))
        weight = p * (1 - p) + 1e-9
        grad = cast("Floats", x.T @ (y - p)) - RIDGE * beta
        hess = cast("Floats", (x * weight[:, None]).T @ x) + RIDGE * np.eye(x.shape[1])
        step = np.linalg.solve(hess, grad)
        beta = beta + step
        if np.all(np.abs(step) < 1e-6):
            break
    return beta


def mine_water(catalog: Catalog, maps: Sequence[MapState]) -> WaterPriors:
    targets: list[WaterTarget] = []
    kinds = frozenset(i.kind.lower() for i in catalog.water_decor())
    found: Counter[str] = Counter()
    xs: list[Floats] = []
    ys: list[Floats] = []
    for state in maps:
        target, rows = map_rows(catalog, state)
        targets.append(target)
        if target.share >= MIN_WATER:
            grid = np.array([[t.value for t in row] for row in state.terrain[0]], dtype=np.int64)
            found.update(dress_of(kinds, state, cast("Mask", grid == Terrain.WATER.value))[1])
        if rows is not None:
            xs.append(rows[0])
            ys.append(rows[1])
    x, y = np.concatenate(xs), np.concatenate(ys)
    beta = irls(x, y)
    static_beta = irls(x[:, :STATIC], y)
    return WaterPriors(
        tuple(cast("list[float]", beta.tolist())),
        tuple(cast("list[float]", static_beta.tolist())),
        tuple(targets),
        tuple(sorted(found.items())),
    )
