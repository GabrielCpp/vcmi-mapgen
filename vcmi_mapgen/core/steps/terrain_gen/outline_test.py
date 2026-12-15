"""Tests for the ban on box-shaped places."""

import random

import pytest

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.grid.components import components
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.core.priors.bundle import Priors
from vcmi_mapgen.core.reading.places import PlaceRole
from vcmi_mapgen.core.steps.terrain_gen.model import TerrainOptions, TerritoryFront
from vcmi_mapgen.core.steps.terrain_gen.outline import (
    absorb_boxes,
    boxy,
    grow_homes,
    rectangle_share,
    straight_run,
    unbox,
)
from vcmi_mapgen.core.steps.terrain_gen.place_map import place_tiles
from vcmi_mapgen.core.steps.terrain_gen.places import PlacesTerrain
from vcmi_mapgen.core.steps.terrain_gen.planned import PlannedFront
from vcmi_mapgen.core.steps.terrain_gen.result import LevelPlaces, PlannedPlace
from vcmi_mapgen.core.steps.terrain_gen.shapes_first import ShapesFirst
from vcmi_mapgen.core.steps.terrain_gen.water import TopologyForm


def _block(w: int, h: int, off: int = 0) -> list[list[int]]:
    """A ``w`` by ``h`` place 1 in the middle of a 30x30 level of place ``off``."""
    x0, y0 = (30 - w) // 2, (30 - h) // 2
    return [
        [1 if x0 <= x < x0 + w and y0 <= y < y0 + h else off for x in range(30)] for y in range(30)
    ]


def test_a_box_is_a_rectangle_or_a_long_straight_border() -> None:
    label = _block(13, 13)
    tiles = place_tiles(label)[1]
    assert rectangle_share(tiles) == 1.0
    assert straight_run(label, tiles) == 13
    assert boxy(label, tiles)
    disc = {(x, y) for x in range(30) for y in range(30) if (x - 15) ** 2 + (y - 15) ** 2 <= 56}
    assert not boxy([[int((x, y) in disc) for x in range(30)] for y in range(30)], disc)


@pytest.mark.parametrize("off", [0, -1], ids=["among neighbours", "an island"])
@pytest.mark.parametrize(("w", "h"), [(13, 13), (18, 9), (8, 8)])
def test_every_box_is_bent_at_its_size_and_in_one_piece(w: int, h: int, off: int) -> None:
    """Defect caught: home towns come out as squares."""
    label = _block(w, h, off)
    for seed in range(5):
        tiles = place_tiles(unbox(label, random.Random(seed)))[1]
        assert not boxy(unbox(label, random.Random(seed)), tiles)
        assert abs(len(tiles) - w * h) <= 0.1 * w * h
        assert len(set(components(tiles).values())) == 1


def test_a_pinned_tile_never_leaves_its_place() -> None:
    label = _block(13, 13)
    corner: Tile = (8, 8)
    assert label[8][8] == 1
    for seed in range(5):
        assert unbox(label, random.Random(seed), {corner})[8][8] == 1


def test_a_box_left_on_neutral_land_joins_its_neighbour_and_a_home_stays() -> None:
    neutral = PlannedPlace(PlaceRole.MIDDLE, None, Terrain.GRASS)
    home = PlannedPlace(PlaceRole.HOME, 0, Terrain.GRASS)
    label = _block(13, 13)
    for place, kept in ((neutral, {0}), (home, {0, 1})):
        plan = LevelPlaces(label, {0: neutral, 1: place}, frozenset({(0, 1)}))
        assert set(place_tiles(absorb_boxes(plan))) == kept


def test_a_home_grows_around_its_point_to_its_size_and_is_no_stamped_square() -> None:
    land = [[True] * 36 for _ in range(36)]
    for seed in range(8):
        label = grow_homes(land, [((9, 9), 215), ((26, 26), 215)], random.Random(seed))
        for place, (x, y) in enumerate([(9, 9), (26, 26)]):
            tiles = place_tiles(label)[place]
            assert len(tiles) == 215
            assert label[y][x] == place
            assert rectangle_share(tiles) < 0.85


def _boxes(
    catalog: Catalog, priors: Priors, front: TerritoryFront, seed: int, size: int
) -> list[str]:
    options = TerrainOptions(size=size, players=4, subterrain=True)
    draw = PlacesTerrain(TopologyForm(), front).draw(catalog, priors, seed, options)
    return [
        f"seed {seed} size {size} level {level}: place {z}, {len(tiles)} tiles"
        for level, plan in draw.places.levels.items()
        for z, tiles in place_tiles(plan.label).items()
        if boxy(plan.label, tiles)
    ]


@pytest.mark.parametrize("front", [ShapesFirst(), PlannedFront()], ids=["shapes", "planned"])
def test_no_place_of_a_small_map_is_a_box(
    catalog: Catalog, priors: Priors, front: TerritoryFront
) -> None:
    """Defect caught: painting the terrain squares a place off after it was bent."""
    assert [b for seed in (4, 7) for b in _boxes(catalog, priors, front, seed, 36)] == []


@pytest.mark.slow
@pytest.mark.parametrize("front", [ShapesFirst(), PlannedFront()], ids=["shapes", "planned"])
def test_no_place_of_any_swept_map_is_a_box(
    catalog: Catalog, priors: Priors, front: TerritoryFront
) -> None:
    jobs = [(seed, 36) for seed in range(1, 13)] + [(seed, 72) for seed in range(1, 7)]
    assert [b for seed, size in jobs for b in _boxes(catalog, priors, front, seed, size)] == []
