"""The line-up: which recipe each numbered slot of a size asks for, and the seed an
attempt on a slot uses. Pure values, no I/O."""

from __future__ import annotations

from dataclasses import dataclass

SIZE_LETTERS = {36: "S", 72: "M", 108: "L", 144: "XL", 180: "H", 216: "XH", 252: "G"}
SEED_STRIDE = 1000


@dataclass(frozen=True, slots=True)
class Recipe:
    """What one map asks for."""

    size: int
    players: int
    water_mode: str
    subterrain: bool


@dataclass(frozen=True, slots=True)
class Mix:
    """Three cycles of coprime length. Slot ``i`` takes the ``i`` modulo length entry of each."""

    players: tuple[int, ...]
    water: tuple[str, ...]
    underground: tuple[bool, ...]

    def recipe(self, size: int, index: int) -> Recipe:
        return Recipe(
            size,
            self.players[index % len(self.players)],
            self.water[index % len(self.water)],
            self.underground[index % len(self.underground)],
        )


_WATER_LARGE = ("topology", "topology", "topology", "topology", "topology", "topology", "topology")
_PLAYERS_HUGE = (6, 8, 5, 7, 4)
_SIDES = (True, False)

MIXES: dict[int, Mix] = {
    36: Mix(
        (2, 3, 2, 4, 3),
        ("none", "none", "topology", "none", "topology", "none", "topology"),
        (True, True, True, False),
    ),
    72: Mix(
        (4, 2, 5, 3, 6),
        ("topology", "none", "topology", "topology", "topology", "topology", "none"),
        (True, True, False),
    ),
    108: Mix(
        (6, 4, 8, 3, 5),
        ("topology", "topology", "topology", "topology", "none", "topology", "topology"),
        _SIDES,
    ),
    144: Mix((5, 7, 4, 6, 8), _WATER_LARGE, _SIDES),
    180: Mix(_PLAYERS_HUGE, _WATER_LARGE, _SIDES),
    216: Mix(_PLAYERS_HUGE, _WATER_LARGE, _SIDES),
    252: Mix(_PLAYERS_HUGE, _WATER_LARGE, _SIDES),
}


@dataclass(frozen=True, slots=True)
class Slot:
    """One numbered place in a size, with its recipe."""

    index: int
    recipe: Recipe

    @property
    def title(self) -> str:
        return f"Mapgen {SIZE_LETTERS[self.recipe.size]} {self.index + 1:02d}"

    @property
    def stem(self) -> str:
        return f"mapgen_{SIZE_LETTERS[self.recipe.size].lower()}_{self.index + 1:02d}"


def lineup(size: int, count: int) -> tuple[Slot, ...]:
    """The first ``count`` slots of ``size``. A size with no mix raises ValueError."""
    mix = MIXES.get(size)
    if mix is None:
        raise ValueError(f"no map pack mix for size {size}, choose from {sorted(MIXES)}")
    return tuple(Slot(i, mix.recipe(size, i)) for i in range(count))


def seed_of(slot: Slot, attempt: int) -> int:
    """The seed of the 0-based ``attempt`` on ``slot``."""
    return slot.index + 1 + attempt * SEED_STRIDE
