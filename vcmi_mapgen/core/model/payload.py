"""What a placed object carries beyond its kind: a guard's temper, a pile's amount, a reward,
a quest, a scroll's spell, a starting town's buildings, or a dwelling's tie to its town. The
export turns each payload into the map format's own options."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Guard:
    """A stack that fights every hero and never joins or flees, with its starting `count`, 0
    when the game rolls it."""

    count: int = 0


@dataclass(frozen=True, slots=True)
class Pile:
    """A resource pile that gives `amount` of its resource."""

    amount: int


@dataclass(frozen=True, slots=True)
class Keeper:
    """A stack set on a pickup itself, which a hero fights to take it."""

    creature: str
    count: int
    name: str = ""


@dataclass(frozen=True, slots=True)
class Reward:
    """A one-off payout: gold, experience, or `creatures` as (creature, count) stacks, with
    the `keeper` that guards the box."""

    gold: int = 0
    experience: int = 0
    creatures: tuple[tuple[str, int], ...] = ()
    keeper: Keeper | None = None


@dataclass(frozen=True, slots=True)
class Quest:
    """Bring `artifact` and receive `reward`."""

    artifact: str
    reward: Reward


@dataclass(frozen=True, slots=True)
class Scroll:
    """A spell scroll that teaches `spell`, with the `keeper` that guards it."""

    spell: str
    keeper: Keeper | None = None


@dataclass(frozen=True, slots=True)
class Town:
    """A starting town: fort, tavern and the first two dwellings built, every core spell
    possible in its mage guild."""


@dataclass(frozen=True, slots=True)
class Dwelling:
    """A random dwelling that takes the faction of the town at `town`, as (x, y, level)."""

    town: tuple[int, int, int]


type Payload = Guard | Pile | Keeper | Reward | Quest | Scroll | Town | Dwelling
