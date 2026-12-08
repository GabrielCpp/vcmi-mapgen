"""Payloads to VCMI object options: the one place that knows the shape VCMI reads.

A pandoraBox and a seer hut pay through VCMI's `rewardable` block, captured verbatim from
real VCMI-RMG .vmap files. A seer hut's artifact check lives only in `quest.limiter`, and
its `rewardable` limiter stays the plain no-op base, as in both reference instances. A
guard without `character` is compliant and every creature joins free. A guard is `savage`,
so it fights every hero, and never flees. It carries its `amount` when the generator fixed
the count. An artifact or a box guarded by a `Keeper` carries `guards`, one stack in the
first slot, and a `guardMessage` that offers the fight. A spellScroll has
the one subtype "object" and carries its spell in `options.spell`.

`CORE_SPELLS` is every base-game learnable spell (config/spells/{adventure,other,
offensive,timed}.json, indices 0-69). A town's mage guild picks from it, and VCMI reads an
absent list as "no spells available". Creature abilities (config/spells/ability.json) are
excluded, matching real VCMI RMG output. Fly and dimension door are in the list, so a guild
rolls them as the game does."""

from __future__ import annotations

from vcmi_mapgen.core.model import (
    Dwelling,
    Garrison,
    Gift,
    Guard,
    Joiner,
    JsonValue,
    Keeper,
    Payload,
    Pile,
    Prison,
    Quest,
    QuestBarrier,
    Reward,
    Scroll,
    Town,
    TownPay,
)
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.vcmi.formats.vmap.document import PLAYER_COLOURS

FOLLOWS = "sameAsTown"
CORE_SPELLS: list[JsonValue] = [
    "core:" + name
    for name in (
        "summonBoat",
        "scuttleBoat",
        "visions",
        "viewEarth",
        "disguise",
        "viewAir",
        "fly",
        "waterWalk",
        "dimensionDoor",
        "townPortal",
        "quicksand",
        "landMine",
        "forceField",
        "fireWall",
        "earthquake",
        "dispel",
        "cure",
        "resurrection",
        "animateDead",
        "sacrifice",
        "teleport",
        "removeObstacle",
        "clone",
        "fireElemental",
        "earthElemental",
        "waterElemental",
        "airElemental",
        "magicArrow",
        "iceBolt",
        "lightningBolt",
        "implosion",
        "chainLightning",
        "frostRing",
        "fireball",
        "inferno",
        "meteorShower",
        "deathRipple",
        "destroyUndead",
        "armageddon",
        "titanBolt",
        "shield",
        "airShield",
        "fireShield",
        "protectAir",
        "protectFire",
        "protectWater",
        "protectEarth",
        "antiMagic",
        "magicMirror",
        "bless",
        "curse",
        "bloodlust",
        "precision",
        "weakness",
        "stoneSkin",
        "disruptingRay",
        "prayer",
        "mirth",
        "sorrow",
        "fortune",
        "misfortune",
        "haste",
        "slow",
        "slayer",
        "frenzy",
        "counterstrike",
        "berserk",
        "hypnotize",
        "forgetfulness",
        "blind",
    )
]


TOWN_OPTIONS: dict[str, JsonValue] = {
    "buildings": {"allOf": ["core:fort", "core:tavern", "core:dwellingLvl1", "core:dwellingLvl2"]},
    "possibleSpells": CORE_SPELLS,
}


RW_TEXT: dict[str, JsonValue] = {
    "exactStrings": None,
    "localStrings": None,
    "message": None,
    "numbers": None,
    "stringsTextID": None,
}


RW_LIMITER: dict[str, JsonValue] = {
    "allOf": [],
    "anyOf": [],
    "artifacts": [],
    "creatures": [],
    "dayOfWeek": 0,
    "daysPassed": 0,
    "heroExperience": 0,
    "heroLevel": -1,
    "manaPercentage": 0,
    "manaPoints": 0,
    "movePercentage": 0,
    "movePoints": 0,
    "noneOf": [],
    "primary": [0, 0, 0, 0],
    "secondary": [],
}


RW_REWARD: dict[str, JsonValue] = {
    "creatures": [],
    "creaturesChange": [],
    "heroExperience": 0,
    "heroLevel": 0,
    "manaDiff": 0,
    "manaOverflowFactor": 0,
    "manaPercentage": -1,
    "moveOverflowFactor": 0,
    "movePercentage": -1,
    "movePoints": 0,
    "primary": [0, 0, 0, 0],
    "resources": {},
    "secondary": [],
    "spellCast": {"level": 0},
}


GIFT_TEXT = "A seer of your banner waits by the road and teaches your hero."

SEAT_TEXTS: dict[str, str] = {
    "firstVisitText": (
        "A seer waits for a hero of your banner. Bring the artifact that lies on your own land,"
        + " and you will be taught."
    ),
    "nextVisitText": "The seer still waits for the artifact that lies on your land.",
    "completedText": "The seer takes the artifact and keeps the promise. Do you accept?",
}


EVENT_TEXT = "Supplies from the homeland reach the town."
DWELLING_BUILDING = 29
EVENT_CREATURE_SLOTS = 7


def _event(pay: TownPay) -> dict[str, JsonValue]:
    """One timed event of a town: it fires on `pay.day`, for every player, as VCMI's
    `CCastleEvent` reads it. The dwelling of level L is building 29 + L."""
    event: dict[str, JsonValue] = {
        "name": f"Town pay, day {pay.day}",
        "message": raw_text(EVENT_TEXT),
        "players": list(PLAYER_COLOURS),
        "humanAffected": 1,
        "computerAffected": 1,
        "firstOccurrence": pay.day - 1,
        "nextOccurrence": 0,
    }
    if pay.resources:
        event["resources"] = {kind: n for kind, n in pay.resources}
    padded = [*pay.creatures, *([0] * EVENT_CREATURE_SLOTS)][:EVENT_CREATURE_SLOTS]
    counts: list[JsonValue] = [*padded]
    event["buildings"] = [*(DWELLING_BUILDING + level for level in pay.raises), *pay.buildings]
    event["creatures"] = counts if pay.creatures else []
    event["deletedObjectsInstances"] = []
    return event


def _town(town: Town) -> dict[str, JsonValue]:
    options = dict(TOWN_OPTIONS)
    if town.pay:
        options["events"] = [_event(pay) for pay in town.pay]
    return options


def _reward(reward: Reward) -> dict[str, JsonValue]:
    out = dict(RW_REWARD)
    if any(reward.primary):
        out["primary"] = list(reward.primary)
    if reward.artifact:
        out["artifacts"] = [f"core:{reward.artifact}"]
    if reward.spells:
        out["spells"] = [f"core:{spell}" for spell in reward.spells]
    if reward.gold:
        out["resources"] = {Resource.GOLD: reward.gold}
    if reward.experience:
        out["heroExperience"] = reward.experience
    if reward.creatures:
        out["creatures"] = [
            {"type": f"core:{creature}", "amount": amount} for creature, amount in reward.creatures
        ]
    return out


def _rewardable(
    reward: dict[str, JsonValue], message: dict[str, JsonValue] | None = None
) -> dict[str, JsonValue]:
    return {
        "info": [
            {
                "limiter": dict(RW_LIMITER),
                "message": dict(RW_TEXT) if message is None else message,
                "reward": reward,
                "visitType": 1,
            }
        ],
        "infoWindowType": 0,
        "onSelect": dict(RW_TEXT),
        "resetParameters": {"period": 0},
        "selectMode": "selectFirst",
        "visitMode": "unlimited",
    }


def raw_text(text: str) -> dict[str, JsonValue]:
    """A MetaString that holds one raw string as `message` [0] and its `exactStrings`."""
    return {**RW_TEXT, "message": [0], "exactStrings": [text]}


def _quest(quest: Quest) -> dict[str, JsonValue]:
    limiter: dict[str, JsonValue] = {**RW_LIMITER, "artifacts": [f"core:{quest.artifact}"]}
    texts = {key: dict(RW_TEXT) for key in SEAT_TEXTS}
    if quest.seat is not None:
        limiter["colors"] = [PLAYER_COLOURS[quest.seat]]
        texts = {key: raw_text(text) for key, text in SEAT_TEXTS.items()}
    return {
        "quest": {**texts, "limiter": limiter},
        "rewardable": _rewardable(_reward(quest.reward)),
    }


def _gift(gift: Gift) -> dict[str, JsonValue]:
    return {
        "rewardable": _rewardable(_reward(gift.reward), raw_text(GIFT_TEXT)),
        "availableFor": [PLAYER_COLOURS[gift.seat]],
        "humanActivable": True,
        "aIActivable": True,
        "removeAfterVisit": True,
    }


def _quest_barrier(barrier: QuestBarrier) -> dict[str, JsonValue]:
    limiter: dict[str, JsonValue] = {**RW_LIMITER, "heroLevel": barrier.hero_level}
    prompt = f"Only a hero of level {barrier.hero_level} or higher may pass this gate."
    done = "Your experience proves you worthy. The gate opens before you."
    return {
        "quest": {
            "firstVisitText": raw_text(prompt),
            "nextVisitText": raw_text(prompt),
            "completedText": raw_text(done),
            "limiter": limiter,
        }
    }


def _seat_options(payload: Quest | Gift | QuestBarrier) -> dict[str, JsonValue]:
    if isinstance(payload, QuestBarrier):
        return _quest_barrier(payload)
    return _quest(payload) if isinstance(payload, Quest) else _gift(payload)


def _keeper(keeper: Keeper) -> dict[str, JsonValue]:
    """The stack a hero fights to take a pickup and the message that offers the fight. A
    MetaString holds one raw string as `message` [0] and its `exactStrings`."""
    text = raw_text(f"Guarded by {keeper.count} {keeper.name or keeper.creature}. Fight for it?")
    stack: dict[str, JsonValue] = {"type": f"core:{keeper.creature}", "amount": keeper.count}
    return {"guardMessage": text, "guards": [stack]}


def _guard(guard: Guard) -> dict[str, JsonValue]:
    options: dict[str, JsonValue] = {"character": "savage", "neverFlees": True}
    if guard.count > 0:
        options["amount"] = guard.count
    if guard.gold > 0:
        options["rewardResources"] = {Resource.GOLD: guard.gold}
    if guard.artifact:
        options["rewardArtifact"] = f"core:{guard.artifact}"
    return options


def _army(stacks: tuple[tuple[str, int], ...]) -> list[JsonValue]:
    return [{"type": f"core:{creature}", "amount": amount} for creature, amount in stacks]


def _carried(payload: Reward | Scroll) -> dict[str, JsonValue]:
    return _boxed(payload) if isinstance(payload, Reward) else _scrolled(payload)


def _boxed(reward: Reward) -> dict[str, JsonValue]:
    keeper = reward.keeper
    guarded = _keeper(keeper) if keeper is not None else {"guardMessage": dict(RW_TEXT)}
    return {**guarded, "rewardable": _rewardable(_reward(reward))}


def _scrolled(scroll: Scroll) -> dict[str, JsonValue]:
    guarded = _keeper(scroll.keeper) if scroll.keeper is not None else {}
    return {"spell": scroll.spell, **guarded}


def _structure_options(payload: Town | Dwelling | Prison | Garrison) -> dict[str, JsonValue]:
    match payload:
        case Town():
            return _town(payload)
        case Dwelling(town=(x, y, level)):
            return {FOLLOWS: [x, y, level]}
        case Prison(experience=experience, hero=hero, army=army):
            if not hero:
                raise ValueError("Prison payload requires a non-empty hero identifier")
            hero_options: dict[str, JsonValue] = {
                "type": f"core:{hero}",
                "experience": experience,
                "gender": -1,
            }
            if army:
                hero_options["army"] = _army(army)
            return hero_options
        case Garrison(creatures=creatures, removable=removable):
            return {"army": _army(creatures), "removableUnits": removable}


def options_of(payload: Payload | None) -> dict[str, JsonValue] | None:
    """The VCMI `options` block for `payload`. A dwelling's `sameAsTown` holds the town's
    [x, y, level] until the export swaps in the town's instance name."""
    match payload:
        case Guard():
            return _guard(payload)
        case Joiner(count=count):
            return {"character": "compliant", "noGrowing": True, "amount": count}
        case Pile(amount=amount):
            return {"amount": amount}
        case Keeper():
            return _keeper(payload)
        case Reward() | Scroll():
            return _carried(payload)
        case Quest() | Gift() | QuestBarrier():
            return _seat_options(payload)
        case Town() | Dwelling() | Prison() | Garrison():
            return _structure_options(payload)
        case None:
            return None


def _stack(raw: JsonValue) -> tuple[str, int] | None:
    if not isinstance(raw, dict):
        return None
    kind, amount = raw.get("type"), raw.get("amount")
    if not isinstance(kind, str) or not isinstance(amount, int):
        return None
    return kind.removeprefix("core:"), amount


def _keeper_of(options: dict[str, JsonValue]) -> Keeper | None:
    guards = options.get("guards")
    stack = _stack(guards[0]) if isinstance(guards, list) and guards else None
    return None if stack is None else Keeper(*stack)


def _reward_of(options: dict[str, JsonValue], keeper: Keeper | None) -> Reward | None:
    block = options.get("rewardable")
    info = block.get("info") if isinstance(block, dict) else None
    entry = info[0] if isinstance(info, list) and info else None
    reward = entry.get("reward") if isinstance(entry, dict) else None
    if not isinstance(reward, dict):
        return None
    resources, experience, creatures = (
        reward.get("resources"),
        reward.get("heroExperience"),
        reward.get("creatures"),
    )
    gold = resources.get(Resource.GOLD) if isinstance(resources, dict) else None
    stacks = (
        [s for c in creatures if (s := _stack(c)) is not None]
        if isinstance(creatures, list)
        else []
    )
    return Reward(
        gold if isinstance(gold, int) else 0,
        experience if isinstance(experience, int) else 0,
        tuple(stacks),
        keeper,
        _primary_of(reward.get("primary")),
        next(iter(_names(reward.get("artifacts"))), ""),
        tuple(_names(reward.get("spells"))),
    )


def _names(raw: JsonValue) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [s.removeprefix("core:") for s in raw if isinstance(s, str)]


def _primary_of(raw: JsonValue) -> tuple[int, int, int, int]:
    if isinstance(raw, list) and len(raw) == 4 and all(isinstance(n, int) for n in raw):
        a, d, p, k = (int(n) for n in raw if isinstance(n, int))
        return a, d, p, k
    return 0, 0, 0, 0


def _quest_of(options: dict[str, JsonValue]) -> Quest | QuestBarrier | None:
    block = options.get("quest")
    limiter = block.get("limiter") if isinstance(block, dict) else None
    if not isinstance(limiter, dict):
        return None
    if "rewardable" not in options:
        hero_level = limiter.get("heroLevel")
        if isinstance(hero_level, int) and hero_level > 0:
            return QuestBarrier(hero_level, max(1, min(7, hero_level // 2)))
        return None
    artifacts = _names(limiter.get("artifacts"))
    reward = _reward_of(options, None)
    if not artifacts or reward is None:
        return None
    colours = _names(limiter.get("colors"))
    seat = PLAYER_COLOURS.index(colours[0]) if colours and colours[0] in PLAYER_COLOURS else None
    return Quest(artifacts[0], reward, seat)


def _gift_of(options: dict[str, JsonValue]) -> Gift | None:
    colours = _names(options.get("availableFor"))
    reward = _reward_of(options, None)
    if len(colours) != 1 or colours[0] not in PLAYER_COLOURS or reward is None:
        return None
    return Gift(reward, PLAYER_COLOURS.index(colours[0]))


def _pay_of(raw: JsonValue) -> TownPay | None:
    if not isinstance(raw, dict):
        return None
    first, resources = raw.get("firstOccurrence"), raw.get("resources")
    if not isinstance(first, int):
        return None
    paid = (
        tuple((k, v) for k, v in resources.items() if isinstance(v, int))
        if isinstance(resources, dict)
        else ()
    )
    creatures = raw.get("creatures")
    counts = (
        tuple(n for n in creatures[:3] if isinstance(n, int)) if isinstance(creatures, list) else ()
    )
    raw_buildings = raw.get("buildings")
    ids = (
        [b for b in raw_buildings if isinstance(b, int)] if isinstance(raw_buildings, list) else []
    )
    raises = tuple(b - DWELLING_BUILDING for b in ids if b > DWELLING_BUILDING)
    buildings = tuple(b for b in ids if b <= DWELLING_BUILDING)
    return TownPay(first + 1, paid, counts, raises, buildings)


def _town_of(options: dict[str, JsonValue]) -> Town:
    events = options.get("events")
    pays = [_pay_of(e) for e in events] if isinstance(events, list) else []
    return Town(tuple(p for p in pays if p is not None))


def _dwelling_of(raw: JsonValue) -> Dwelling | None:
    if not isinstance(raw, list) or len(raw) != len(("x", "y", "level")):
        return None
    x, y, level = raw
    if isinstance(x, int) and isinstance(y, int) and isinstance(level, int):
        return Dwelling((x, y, level))
    return None


def _garrison_of(options: dict[str, JsonValue]) -> Garrison | None:
    if "removableUnits" not in options:
        return None
    army = options.get("army")
    if not isinstance(army, list):
        return None
    stacks = tuple(s for c in army if (s := _stack(c)) is not None)
    return Garrison(stacks, removable=bool(options["removableUnits"])) if stacks else None


def _stood_of(options: dict[str, JsonValue]) -> Town | Dwelling | Prison | Garrison | None:
    if "events" in options:
        return _town_of(options)
    if (garrison := _garrison_of(options)) is not None:
        return garrison
    if (
        "experience" in options
        and isinstance(exp := options.get("experience"), int)
        and isinstance(hero := options.get("type"), str)
        and hero
    ):
        army = options.get("army")
        stacks = (
            tuple(s for c in army if (s := _stack(c)) is not None) if isinstance(army, list) else ()
        )
        return Prison(exp, hero.removeprefix("core:"), stacks)
    return _dwelling_of(options.get(FOLLOWS))


def payload_of(options: dict[str, JsonValue] | None, creature: str = "") -> Payload | None:
    """The payload a pickup, a scroll, a box, a seer hut, a seat gift or a monster carries in its
    `options`, the inverse of `options_of` for those six, for a town with a pay and for a random
    dwelling that follows a town. A compliant monster that does not grow reads as a `Joiner` of
    ``creature``. Any other object reads as None."""
    if not options:
        return None
    if (stood := _stood_of(options)) is not None:
        return stood
    amount = options.get("amount")
    if options.get("character") == "compliant" and options.get("noGrowing") is True:
        return Joiner(creature, amount) if isinstance(amount, int) and amount > 0 else None
    if "quest" in options:
        return _quest_of(options)
    if "availableFor" in options and (gift := _gift_of(options)) is not None:
        return gift
    keeper = _keeper_of(options)
    spell = options.get("spell")
    if isinstance(spell, str):
        return Scroll(spell, keeper)
    if "rewardable" in options:
        return _reward_of(options, keeper)
    if keeper is not None:
        return keeper
    if isinstance(amount, int) and amount > 0:
        return _guard_of(options, amount)
    return None


def _guard_of(options: dict[str, JsonValue], amount: int) -> Guard:
    resources = options.get("rewardResources")
    gold = resources.get(Resource.GOLD) if isinstance(resources, dict) else None
    artifact = options.get("rewardArtifact")
    return Guard(
        amount,
        gold if isinstance(gold, int) else 0,
        artifact.removeprefix("core:") if isinstance(artifact, str) else "",
    )
