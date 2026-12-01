"""Tests for the guard stack: the creature and the count a guard level posts."""

from typing import final

import pytest

from vcmi_mapgen.core.model import Footprint, Identity, Keeper, Role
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

    def creature_name(self, creature: str) -> str:
        return creature.title()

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


def test_a_floor_at_or_under_the_level_strength_leaves_the_stack_as_it_was() -> None:
    stacks = Stacks.default(3)
    names = ["pikeman", "griffin"]
    plain = stacks.post(_Creatures(names), 4, (7, 9))  # pyright: ignore[reportArgumentType]
    floored = stacks.post(
        _Creatures(names),  # pyright: ignore[reportArgumentType]
        4,
        (7, 9),
        stacks.strength(4),
    )
    assert plain == floored


def test_a_floor_over_the_level_strength_raises_the_stack_to_the_floor() -> None:
    stacks = Stacks.default(3)
    floor = stacks.strength(8)
    stack = stacks.post(_Creatures(["angel"]), 2, (7, 9), floor)  # pyright: ignore[reportArgumentType]
    weeks = stacks.ladder.opening_day(floor) // 7
    assert stack.ident.subtype == "angel"
    start = floor / 1.1**weeks
    assert start <= stack.guard.count * HEADS["angel"] < start + HEADS["angel"]


def test_a_raised_stack_uses_the_stream_of_its_drawn_level() -> None:
    stacks = Stacks.default(3)
    names = ["pikeman", "griffin"]
    first = stacks.post(_Creatures(names), 2, (7, 9), stacks.strength(5))  # pyright: ignore[reportArgumentType]
    again = stacks.post(_Creatures(names), 2, (7, 9), stacks.strength(5))  # pyright: ignore[reportArgumentType]
    assert first == again


def test_a_keeper_never_stands_under_the_strength_asked() -> None:
    stacks = Stacks.default(3)
    keeper = stacks.keep(_Creatures(["griffin"]), 5000.0, (4, 4))  # pyright: ignore[reportArgumentType]
    assert keeper == Keeper("griffin", 15, "Griffin")
    assert 14 * HEADS["griffin"] < 5000 <= 15 * HEADS["griffin"]


def test_the_strength_ahead_is_the_larger_of_the_level_and_the_floor() -> None:
    stacks = Stacks.default(3)
    assert stacks.ahead(0) == 0
    assert stacks.ahead(3) == stacks.strength(3)
    assert stacks.ahead(3, stacks.strength(3) + 500) == stacks.strength(3) + 500
    assert stacks.ahead(3, 10.0) == stacks.strength(3)


def test_a_keeper_of_no_strength_or_no_creature_is_none() -> None:
    stacks = Stacks.default(3)
    assert stacks.keep(_Creatures(["griffin"]), 0.0, (4, 4)) is None  # pyright: ignore[reportArgumentType]
    assert stacks.keep(_Creatures([]), 5000.0, (4, 4)) is None  # pyright: ignore[reportArgumentType]
