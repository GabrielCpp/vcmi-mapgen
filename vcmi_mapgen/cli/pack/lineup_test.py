import pytest

from vcmi_mapgen.cli.pack.lineup import MIXES, SIZE_LETTERS, Recipe, Slot, lineup, seed_of

SIZES = sorted(SIZE_LETTERS)


@pytest.mark.parametrize("size", SIZES)
def test_fifty_slots_use_every_player_count_water_mode_and_level_of_the_mix(size: int) -> None:
    recipes = [s.recipe for s in lineup(size, 50)]
    mix = MIXES[size]
    assert {r.players for r in recipes} == set(mix.players)
    assert {r.water_mode for r in recipes} == set(mix.water)
    assert {r.subterrain for r in recipes} == set(mix.underground)


@pytest.mark.parametrize("size", SIZES)
def test_the_first_slots_follow_the_cycles(size: int) -> None:
    mix = MIXES[size]
    recipes = [s.recipe for s in lineup(size, 50)]
    assert [r.players for r in recipes] == [mix.players[i % len(mix.players)] for i in range(50)]
    assert [r.water_mode for r in recipes] == [mix.water[i % len(mix.water)] for i in range(50)]


@pytest.mark.parametrize("size", SIZES)
def test_titles_and_stems_are_unique(size: int) -> None:
    slots = lineup(size, 50)
    assert len({s.title for s in slots}) == 50
    assert len({s.stem for s in slots}) == 50


def test_a_slot_names_itself_from_its_size_letter_and_its_one_based_number() -> None:
    slot = lineup(144, 7)[6]
    assert slot.title == "Mapgen XL 07"
    assert slot.stem == "mapgen_xl_07"


def test_every_size_has_a_mix_and_a_letter() -> None:
    assert set(MIXES) == set(SIZE_LETTERS)


def test_the_same_call_twice_is_equal() -> None:
    assert lineup(72, 50) == lineup(72, 50)


def test_the_attempts_of_one_slot_use_distinct_seeds() -> None:
    slot = Slot(4, Recipe(36, 2, "none", True))
    seeds = [seed_of(slot, a) for a in range(8)]
    assert seeds[0] == 5
    assert seeds[1] == 1005
    assert len(set(seeds)) == 8


def test_the_slots_of_a_size_start_on_distinct_seeds() -> None:
    assert len({seed_of(s, 0) for s in lineup(36, 50)}) == 50


def test_an_unknown_size_raises() -> None:
    with pytest.raises(ValueError, match="no map pack mix"):
        _ = lineup(100, 5)


def test_no_slot_of_any_size_asks_for_islands() -> None:
    assert all(w != "islands" for mix in MIXES.values() for w in mix.water)
