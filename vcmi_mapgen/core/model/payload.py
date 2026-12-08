"""What a placed object carries beyond its kind: a guard's temper, a joining stack, a pile's
amount, a reward, a quest, a scroll's spell, a starting town's buildings, or a dwelling's tie to
its town. The export turns each payload into the map format's own options."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Guard:
    """A stack that fights every hero and never joins or flees, with its starting `count`, 0
    when the game rolls it. The hero who beats it takes its treasure: `gold` and the
    `artifact` it names."""

    count: int = 0
    gold: int = 0
    artifact: str = ""


@dataclass(frozen=True, slots=True)
class Joiner:
    """A stack that joins any hero for free and does not grow."""

    creature: str
    count: int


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
    the `keeper` that guards the box. `primary` adds attack, defence, spell power and knowledge,
    `artifact` names one artifact it hands over and `spells` the spells it teaches."""

    gold: int = 0
    experience: int = 0
    creatures: tuple[tuple[str, int], ...] = ()
    keeper: Keeper | None = None
    primary: tuple[int, int, int, int] = (0, 0, 0, 0)
    artifact: str = ""
    spells: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Quest:
    """Bring `artifact` and receive `reward`. A quest with a `seat` asks only the hero of that
    seat, counted from 0 in the order of the players' towns."""

    artifact: str
    reward: Reward
    seat: int | None = None


@dataclass(frozen=True, slots=True)
class Gift:
    """A map event that pays ``reward`` once to the hero of ``seat`` alone, counted from 0 in
    the order of the players' towns."""

    reward: Reward
    seat: int


@dataclass(frozen=True, slots=True)
class Scroll:
    """A spell scroll that teaches `spell`, with the `keeper` that guards it."""

    spell: str
    keeper: Keeper | None = None


@dataclass(frozen=True, slots=True)
class TownPay:
    """One pay of a seat's home town on `day`: the resources by name with their amounts, the
    creatures per town level from level 1, the town levels whose dwelling is built first, and
    any non-dwelling VCMI building ids raised on that day."""

    day: int
    resources: tuple[tuple[str, int], ...] = ()
    creatures: tuple[int, ...] = ()
    raises: tuple[int, ...] = ()
    buildings: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Town:
    """A starting town: fort, tavern and the first two dwellings built, every core spell
    possible in its mage guild. Its `pay` lists the dated pays of the town when it is a
    seat's home."""

    pay: tuple[TownPay, ...] = ()


@dataclass(frozen=True, slots=True)
class Dwelling:
    """A random dwelling that takes the faction of the town at `town`, as (x, y, level)."""

    town: tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Prison:
    """A prison holding unowned `hero` starting at `experience`, with `army` as (creature, count)
    stacks in place of the hero's own starting army when it holds any."""

    experience: int = 5000
    hero: str = ""
    army: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Garrison:
    """A directional chokepoint garrison guarding its pass-through entrance tile with
    `creatures` stacks at `guard_level`."""

    creatures: tuple[tuple[str, int], ...]
    guard_level: int = 0
    removable: bool = False


@dataclass(frozen=True, slots=True)
class QuestBarrier:
    """A quest guard passable once a hero reaches `hero_level`, priced at `guard_level`
    on route maps."""

    hero_level: int = 8
    guard_level: int = 4


type Payload = (
    Guard
    | Joiner
    | Pile
    | Keeper
    | Reward
    | Quest
    | Gift
    | Scroll
    | Town
    | Dwelling
    | Prison
    | Garrison
    | QuestBarrier
)
