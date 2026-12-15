import re

from vcmi_mapgen.cli.naming import ADJECTIVES, NOUNS, map_title


def test_title_is_two_words_and_the_seed() -> None:
    assert re.fullmatch(r"[A-Z][a-z]+ [A-Z][a-z]+ \(234\)", map_title(234, "--seed 234"))


def test_title_repeats_for_the_same_recipe() -> None:
    assert map_title(7, "--seed 7 --size 72") == map_title(7, "--seed 7 --size 72")


def test_titles_vary_across_seeds() -> None:
    words = {map_title(0, f"--seed {seed}") for seed in range(100)}
    assert len(words) > 90


def test_no_word_is_listed_twice() -> None:
    assert len(set(ADJECTIVES)) == len(ADJECTIVES)
    assert len(set(NOUNS)) == len(NOUNS)
