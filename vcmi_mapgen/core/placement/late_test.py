"""Tests for the late prizes."""

from typing import final

from vcmi_mapgen.core.model import Footprint, Guard, Identity, Role, Scroll
from vcmi_mapgen.core.model.artifact import ArtifactTier
from vcmi_mapgen.core.placement.late import LATE_DAY, is_late, late_guard
from vcmi_mapgen.core.placement.stack import Stacks

FORT = Identity("fort", None, "fortAnim", Footprint.one(Role.VISIT))


@final
class _Catalog:
    def artifact_tier(self, kind: str) -> ArtifactTier | None:
        tiers: dict[str, ArtifactTier] = {"relicKind": "relic", "minorKind": "minor"}
        return tiers.get(kind)

    def spell_level(self, spell: str) -> int:
        return {"titanBolt": 5, "armageddon": 4}.get(spell, 0)

    def upgraders(self) -> list[Identity]:
        return [FORT]

    def can_roll_late(self, kind: str) -> bool:
        return kind in {"relicKind", "fortAnim"}


def _late(kind: str, payload: Scroll | Guard | None = None) -> bool:
    return is_late(_Catalog(), kind, payload)  # pyright: ignore[reportArgumentType]


def test_a_relic_is_late_and_a_minor_artifact_is_not() -> None:
    assert _late("relicKind")
    assert not _late("minorKind")


def test_a_fifth_level_scroll_is_late_and_a_fourth_level_one_is_not() -> None:
    assert _late("scrollKind", Scroll("titanBolt"))
    assert not _late("scrollKind", Scroll("armageddon"))
    assert not _late("scrollKind", Scroll("unknown"))


def test_an_upgrader_is_late_and_another_object_is_not() -> None:
    assert _late("fortAnim")
    assert not _late("sawmill")
    assert not _late("sawmill", Guard(3))


def test_a_late_object_takes_the_holding_level_as_its_guard_and_another_none() -> None:
    stacks = Stacks.default(3)
    catalog = _Catalog()
    holding = stacks.ladder.holding(LATE_DAY)
    assert late_guard(catalog, stacks, FORT) == holding  # pyright: ignore[reportArgumentType]
    other = Identity("saw", None, "sawmill", Footprint.one(Role.VISIT))
    assert late_guard(catalog, stacks, other) is None  # pyright: ignore[reportArgumentType]
