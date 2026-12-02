from vcmi_mapgen.vcmi.catalog.regen import themed_terrains
from vcmi_mapgen.vcmi.catalog.tables import creature_stats

ALL = "111111111"


def test_a_type_with_several_native_masks_puts_each_template_on_its_native_land() -> None:
    records = [
        ("snowy", ALL, "000001000", 84, 0, ("B",)),
        ("sandy", ALL, "000000010", 84, 0, ("B",)),
        ("plain", ALL, "000000010", 63, 0, ("B",)),
    ]
    assert themed_terrains(records) == {"snowy": ["snow"], "sandy": ["sand"]}


def test_the_written_creature_table_holds_the_game_ai_values() -> None:
    stats = creature_stats()
    assert stats["pikeman"]["ai_value"] == 80
    assert stats["archangel"]["ai_value"] == 8776
    assert stats["azureDragon"]["ai_value"] == 78845
    assert stats["pikeman"]["amount"] == [20, 50]


def test_the_written_creature_table_holds_the_weekly_growth() -> None:
    stats = creature_stats()
    growth = {c: stats[c]["growth"] for c in ("pikeman", "archer", "griffin", "swordsman")}
    assert growth == {"pikeman": 14, "archer": 9, "griffin": 7, "swordsman": 4}
    assert [stats[c]["growth"] for c in ("monk", "cavalier", "angel")] == [3, 2, 1]
