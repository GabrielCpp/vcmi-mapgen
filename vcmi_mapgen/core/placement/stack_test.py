"""Tests for the guard stack: the creature and the count a guard level posts."""

from typing import final

import pytest

from vcmi_mapgen.core.model import Footprint, Identity, Role
from vcmi_mapgen.core.placement.stack import Stacks

HEADS = {"pikeman": 80, "griffin": 351, "angel": 5000}


@final
class _Creatures:
    """The catalog calls a stack asks: the strength and the monster of a creature."""

    def __init__(self, names: list[str]) -> None:
        self.names = names

    def guard(self, level: int) -> Identity:
        return Identity("randomMonster", None, f"random{level}", Footprint.one(Role.VISIT))

    def guard_creatures(self, _level: int) -> list[str]:
        return self.names

    def creature_strength(self, creature: str) -> int:
        return HEADS.get(creature, 0)

    def monster(self, creature: str) -> Identity:
        return Identity("monster", creature, f"mon_{creature}", Footprint.one(Role.VISIT))


def test_the_count_times_a_head_stays_within_one_head_of_the_starting_strength() -> None:
    stacks = Stacks.default(3)
    for level in range(1, 8):
        stack = stacks.post(_Creatures(["pikeman"]), level, (4, 5))  # pyright: ignore[reportArgumentType]
        head = HEADS["pikeman"]
        assert abs(stack.guard.count * head - stacks.starting_strength(level)) <= head or (
            stack.guard.count == 1
        )


def test_the_same_seed_and_tile_post_the_same_stack() -> None:
    names = ["pikeman", "griffin"]
    a = Stacks.default(3).post(_Creatures(names), 3, (7, 9))  # pyright: ignore[reportArgumentType]
    b = Stacks.default(3).post(_Creatures(names), 3, (7, 9))  # pyright: ignore[reportArgumentType]
    assert a == b


def test_a_level_with_no_creature_in_range_picks_the_nearest() -> None:
    stack = Stacks.default(3).post(_Creatures(["angel"]), 1, (1, 1))  # pyright: ignore[reportArgumentType]
    assert stack.ident.subtype == "angel"
    assert stack.guard.count >= 1


def test_a_level_with_no_creature_keeps_the_random_monster() -> None:
    stack = Stacks.default(3).post(_Creatures([]), 2, (1, 1))  # pyright: ignore[reportArgumentType]
    assert stack.ident.kind == "random2"
    assert stack.guard.count == 0


@pytest.mark.parametrize("level", range(1, 8))
def test_the_starting_strength_grows_with_the_level(level: int) -> None:
    stacks = Stacks.default(3)
    assert stacks.starting_strength(level + 1) >= stacks.starting_strength(level)
