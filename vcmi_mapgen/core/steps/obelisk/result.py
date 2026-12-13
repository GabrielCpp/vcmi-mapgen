"""ObeliskStep's result."""

from __future__ import annotations

from dataclasses import dataclass

from vcmi_mapgen.core.model import PlacedObject


@dataclass(frozen=True, slots=True)
class ObeliskResult:
    """The obelisks in placement order, the one near each seat's home first, and the days each
    seat's hero spends to visit them all, None for a seat that cannot."""

    objs: tuple[PlacedObject, ...] = ()
    tours: tuple[int | None, ...] = ()
