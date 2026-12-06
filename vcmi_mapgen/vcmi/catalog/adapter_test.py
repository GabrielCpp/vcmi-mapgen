from vcmi_mapgen.conftest import find_install
from vcmi_mapgen.core.model import Role
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.resource import Resource
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.catalog import roles as RO
from vcmi_mapgen.vcmi.catalog import tables as TB
from vcmi_mapgen.vcmi.catalog.adapter import VcmiCatalog
from vcmi_mapgen.vcmi.config import EMPTY_CONFIG, load_config
from vcmi_mapgen.vcmi.content.enabled import EnabledSet
from vcmi_mapgen.vcmi.content.mods_test import LAIR, TENT, fair_content


def test_the_base_game_bans_nothing() -> None:
    catalog = VcmiCatalog()
    assert "angel" in catalog.monsters(7)
    assert catalog.artifact("speculum") is not None


def test_a_ban_removes_a_name_from_every_list_it_appears_in() -> None:
    sets = VcmiCatalog().artifact_sets()
    part = sets[0].parts[0]
    catalog = VcmiCatalog(EnabledSet(banned=frozenset({"angel", "armageddon", part})))
    assert "angel" not in catalog.monsters(7)
    assert "armageddon" not in catalog.spells(4)
    assert catalog.artifact(part) is None
    assert all(part not in s.parts for s in catalog.artifact_sets())


def test_a_ban_by_object_type_empties_its_pools() -> None:
    boxes = [
        i
        for i in VcmiCatalog().candidates(Purpose.REWARD_PICKUP, "grass")
        if i.type == "pandoraBox"
    ]
    catalog = VcmiCatalog(EnabledSet(banned=frozenset({"pandoraBox"})))
    assert boxes and catalog.spec(boxes[0].kind) is None
    assert all(i.type != "pandoraBox" for i in catalog.candidates(Purpose.REWARD_PICKUP, "grass"))


def test_mod_objects_join_a_pool_after_the_base_games() -> None:
    catalog = VcmiCatalog(mods=fair_content())
    pool = catalog.candidates(Purpose.BANK, "sand")
    base = VcmiCatalog().candidates(Purpose.BANK, "sand")
    assert pool == [*base, fair_content().objects[LAIR].identity]
    assert TENT in [i.kind for i in catalog.candidates(Purpose.BANK, int(Terrain.GRASS))]
    assert catalog.identity_of(LAIR).type == "creatureBank"
    assert catalog.allowed_on(TENT, "grass") and not catalog.allowed_on(TENT, "sand")


def test_a_mod_object_has_a_spec_until_it_is_banned() -> None:
    spec = VcmiCatalog(mods=fair_content()).spec(LAIR)
    assert spec is not None and spec.purpose is Purpose.BANK and spec.blocking
    banned = VcmiCatalog(EnabledSet(banned=frozenset({LAIR})), fair_content())
    assert banned.spec(LAIR) is None
    assert LAIR not in [i.kind for i in banned.candidates(Purpose.BANK, "sand")]


def test_abandoned_mines_stand_on_their_terrain_and_respect_bans() -> None:
    mines = VcmiCatalog().abandoned_mines("lava")
    assert mines
    assert all(i.subtype in ("abandoned", "mine") for i in mines)
    banned = VcmiCatalog(EnabledSet(banned=frozenset({"mine"})))
    assert banned.abandoned_mines("lava") == []


def test_a_dragon_dwelling_reads_its_creature_level_unclamped() -> None:
    catalog = VcmiCatalog()
    assert catalog.dwelling_level("avgazur") == 10
    assert catalog.dwelling_level("avgfdrg") == 8
    assert catalog.dwelling_level("avgtrog0") == 1
    assert catalog.dwelling_level(catalog.random_dwelling(3).kind) is None


def test_a_dwelling_names_its_town_only_when_one_town_recruits_all_its_creatures() -> None:
    catalog = VcmiCatalog()
    assert catalog.dwelling_faction("avgtrog0") == "dungeon"
    assert catalog.dwelling_faction("avgelem0") == "conflux"
    assert catalog.dwelling_faction("avgazur") is None
    assert catalog.dwelling_faction("avgboar") is None
    assert catalog.dwelling_faction("avggolm0") is None
    assert catalog.dwelling_faction(catalog.random_dwelling(3).kind) is None


def test_a_fixed_monster_reads_its_creature_level_without_an_install() -> None:
    install = find_install()
    ON.use_config(EMPTY_CONFIG)
    try:
        catalog = VcmiCatalog()
        assert catalog.creature_level("AVWunic0") == 6
        assert catalog.creature_level("AVWddrx0") == 7
        assert catalog.creature_level("AVWbehl0") == 3
    finally:
        ON.use_config(load_config(install) if install is not None else EMPTY_CONFIG)


def test_a_guard_above_level_seven_is_a_fixed_dragon_stack() -> None:
    catalog = VcmiCatalog()
    assert catalog.guard(7).kind == "avwmon7"
    assert catalog.guard(8).kind == "avwrust"
    assert catalog.guard(9).kind == "avwcdrg"
    assert catalog.guard(10).kind == "avwazure"
    assert catalog.guard(12).kind == "avwazure"
    assert [catalog.creature_level(catalog.guard(lv).kind) for lv in range(1, 11)] == list(
        range(1, 11)
    )
    assert catalog.creature_level("avwfdrg") == 8


def test_a_banned_dragon_hands_its_guard_level_to_the_next_stack_down() -> None:
    catalog = VcmiCatalog(EnabledSet(banned=frozenset({"azureDragon", "crystalDragon"})))
    assert catalog.guard(10).kind == "avwrust"
    none = VcmiCatalog(EnabledSet(banned=frozenset(RO.DRAGON_CREATURES.values())))
    assert none.guard(10).kind == "avwmon7"


def test_a_pickup_or_a_monster_vanishes_and_a_sign_or_a_school_lasts() -> None:
    catalog = VcmiCatalog()
    assert catalog.is_vanish("avtgold0")
    assert catalog.is_vanish("avwmon3")
    assert catalog.is_vanish(catalog.random_artifact("minor").kind)
    assert not catalog.is_vanish("avxsndg0")
    assert not catalog.is_vanish("avsschm0")


def test_a_lasting_walk_on_object_visits_through_an_entrance() -> None:
    sign = VcmiCatalog().identity_of("avxsndg0")
    assert {role for _dx, _dy, role in sign.footprint.cells} == {Role.ENTRANCE}


def test_every_guard_creature_stands_like_the_guard_of_its_level() -> None:
    catalog = VcmiCatalog()
    for level in range(1, 11):
        for creature in catalog.guard_creatures(level):
            stack = catalog.monster(creature)
            assert stack.footprint == catalog.guard(level).footprint, creature
            assert catalog.creature_level(stack.kind) == level, creature


def test_an_artifact_kind_has_its_class_random_or_named() -> None:
    catalog = VcmiCatalog()
    assert catalog.artifact_tier(catalog.random_artifact("major").kind.upper()) == "major"
    assert catalog.artifact_tier(catalog.random_artifact("relic").kind) == "relic"
    named = catalog.artifact("speculum")
    assert named is not None
    assert catalog.artifact_tier(named.kind) == "treasure"
    assert catalog.artifact_tier(catalog.guard(3).kind) is None


def test_a_creature_has_its_plural_name_or_its_id() -> None:
    catalog = VcmiCatalog()
    assert catalog.creature_name("pikeman") == "Pikemen"
    assert catalog.creature_name("nobody") == "nobody"


FLIGHT_ARTIFACTS = {"angelWings", "armageddonsBlade", "tomeOfAirMagic", "spellbindersHat"}


def test_no_artifact_and_no_spell_is_banned_by_default() -> None:
    """Defect caught: the catalog kept the artifacts and spells of flight off every map."""
    catalog = VcmiCatalog()
    assert set(catalog.artifacts("relic")) >= FLIGHT_ARTIFACTS
    assert {"fly", "dimensionDoor"} <= set(catalog.spells(5))
    pool = catalog.candidates(Purpose.REWARD_PICKUP, "grass")
    assert {i.subtype for i in pool if i.type == "artifact"} >= FLIGHT_ARTIFACTS


def test_a_banned_name_leaves_the_artifacts_and_the_spells() -> None:
    catalog = VcmiCatalog(EnabledSet(banned=frozenset({"angelWings", "fly"})))
    assert "angelWings" not in catalog.artifacts("relic")
    assert "fly" not in catalog.spells(5)
    assert "dimensionDoor" in catalog.spells(5)


def test_a_spell_reads_its_level() -> None:
    catalog = VcmiCatalog()
    assert catalog.spell_level("titanBolt") == 5
    assert catalog.spell_level("armageddon") == 4
    assert catalog.spell_level("fly") == 5
    assert catalog.spell_level("notASpell") == 0


def test_the_upgraders_are_hill_forts() -> None:
    catalog = VcmiCatalog()
    upgraders = catalog.upgraders()
    assert upgraders
    assert {ON.static_type(i.kind)[0] for i in upgraders} == {"hillFort"}
    assert [i.kind for i in upgraders] == sorted({i.kind for i in upgraders})


def test_a_utopia_keeps_a_garrison_and_a_sawmill_none() -> None:
    catalog = VcmiCatalog()
    assert catalog.garrison("avsutop0") > 80000
    assert catalog.garrison("AVSUTOP0") > 80000
    assert catalog.garrison("avmsawg0") == 0.0


def test_a_pyramid_keeps_its_golems() -> None:
    catalog = VcmiCatalog()
    golems = 40 * catalog.creature_strength("goldGolem")
    assert catalog.garrison("avxprmd0") > golems > 0
    assert catalog.garrison("nothing") == 0.0


def test_a_fixed_pile_names_its_resource_and_the_random_pile_none() -> None:
    catalog = VcmiCatalog()
    assert catalog.pile_resource("avtgold0") is Resource.GOLD
    assert catalog.pile_resource("avtore0") is Resource.ORE
    assert catalog.pile_resource("AVTWOOD0") is Resource.WOOD
    assert catalog.pile_resource(catalog.random_resource().kind) is None
    assert catalog.pile_resource("avmgold0") is None


def test_every_fixed_pile_in_a_pool_has_plain_amounts() -> None:
    catalog = VcmiCatalog()
    amounts = catalog.pile_amounts()
    pool = catalog.candidates(Purpose.RESOURCE_PILE, "grass")
    resources = {r for i in pool if (r := catalog.pile_resource(i.kind)) is not None}
    assert len(resources) == 7 and resources <= set(amounts)
    assert amounts[Resource.GOLD] == (500, 600, 700, 800, 900, 1000)
    assert amounts[Resource.WOOD] == (6, 7, 8, 9, 10)
    assert amounts[Resource.GEMS] == (3, 4, 5)
    assert Resource.MITHRIL not in amounts


def test_a_mine_yields_its_resource_each_day_and_an_abandoned_one_nothing() -> None:
    catalog = VcmiCatalog()
    assert catalog.mine_yield("avmsawg0") == (Resource.WOOD, 2)
    assert catalog.mine_yield("avmore0") == (Resource.ORE, 2)
    assert catalog.mine_yield("avmcrys0") == (Resource.CRYSTAL, 1)
    assert catalog.mine_yield("avmgold0") == (Resource.GOLD, 1000)
    assert catalog.mine_yield("avmabmg") is None
    assert catalog.mine_yield("avxamgr") is None
    assert catalog.mine_yield("avtgold0") is None


def test_a_chest_and_a_campfire_pay_gold_on_the_mean() -> None:
    catalog = VcmiCatalog()
    assert catalog.pickup_gold("avtchst0") == 1500
    assert catalog.pickup_gold("adcfra") == 2500
    assert catalog.pickup_gold("avxcfsn0") == 2500
    assert catalog.pickup_gold("avtgold0") == 0
    assert catalog.pickup_gold("avmgold0") == 0


def test_every_land_terrain_offers_the_same_piles() -> None:
    catalog = VcmiCatalog()
    grass = [i.kind for i in catalog.candidates(Purpose.RESOURCE_PILE, "grass")]
    for terrain in Terrain:
        found = [i.kind for i in catalog.candidates(Purpose.RESOURCE_PILE, int(terrain))]
        assert found in ([], grass)


def test_every_fixed_pile_has_the_footprint_of_the_random_one() -> None:
    catalog = VcmiCatalog()
    random = catalog.random_resource()
    pool = catalog.candidates(Purpose.RESOURCE_PILE, "grass")
    assert all(i.footprint == random.footprint for i in pool)


def test_a_fixed_dwelling_offers_its_weekly_growth_times_the_strength() -> None:
    catalog = VcmiCatalog()
    stats = TB.creature_stats()
    assert catalog.dwelling_week("avgcent0") == stats["centaur"]["growth"] * 100
    assert catalog.dwelling_one("avgcent0") == 100
    assert catalog.dwelling_week("avgangl0") == catalog.dwelling_one("avgangl0")


def test_a_random_dwelling_offers_the_mean_of_the_base_creatures() -> None:
    catalog = VcmiCatalog()
    levels = [catalog.dwelling_week(k) for k in RO.RANDOM_DWELLINGS]
    assert levels[0] < levels[-1]
    assert catalog.dwelling_week(RO.RANDOM_DWELLING) == round(sum(levels) / len(levels))
    assert catalog.dwelling_one(RO.RANDOM_DWELLINGS[6]) > catalog.dwelling_one(
        RO.RANDOM_DWELLINGS[0]
    )


def test_a_kind_that_recruits_nothing_offers_nothing() -> None:
    catalog = VcmiCatalog()
    assert catalog.dwelling_week("avwpikes") == 0
    assert catalog.dwelling_one("avwpikes") == 0


def test_a_warrior_tomb_is_priced_by_its_roll_and_is_not_late() -> None:
    catalog = VcmiCatalog()
    assert catalog.rolls_prize("avxtomb0")
    assert not catalog.can_roll_late("avxtomb0")
    assert catalog.rolls_prize("avarand")
    assert catalog.can_roll_late("avarand")
    assert not catalog.rolls_prize("avtwagn0")
