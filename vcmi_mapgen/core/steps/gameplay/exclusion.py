"""Hard spacing exclusion by construction: an ExclusionRule role with hard-radius and pass-through
variants, plus a level PlacementRule synced with CoverIndex."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol, final

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import Catalog, PlacementContext
from vcmi_mapgen.core.model import CoverIndex, PlacedObject
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.reading.repeats import SPACED, Kind, Spot, kind_key, kind_of
from vcmi_mapgen.core.steps.gameplay.quota import CONTEXT_VISITABLES
from vcmi_mapgen.core.steps.gameplay.spacing import SpotWeight

_CONTEXT_SET = frozenset(CONTEXT_VISITABLES)


def spacing_purpose(purpose: str) -> str:
    """The spacing-prior purpose of a family purpose or placement context."""
    try:
        _ = PlacementContext(purpose)
    except ValueError:
        return purpose
    return Purpose.BONUS_TEMP


def spaced_identity(catalog: Catalog, obj: PlacedObject) -> tuple[Kind, str] | None:
    """The spaced kind and spacing purpose of ``obj``, or None when ``obj`` is not spaced."""
    if not obj.kind or not obj.purpose:
        return None
    if obj.purpose in SPACED:
        return kind_of(catalog.identity_of(obj.kind)), obj.purpose
    spec = catalog.spec(obj.kind)
    if spec is not None and spec.context in _CONTEXT_SET:
        return kind_of(catalog.identity_of(obj.kind)), spacing_purpose(str(spec.context))
    return None


class ExclusionRule(Protocol):
    """Hard admissibility of candidate tiles or a single anchor against standing copies."""

    def admits_cells(
        self,
        kind: Kind,
        purpose: str,
        cells: NDArray[np.int64],
        copies: Sequence[Spot],
    ) -> NDArray[np.bool_]: ...

    def refuses_spot(
        self,
        kind: Kind,
        purpose: str,
        spot: Spot,
        copies: Sequence[Spot],
    ) -> str | None: ...


@final
class NoOpExclusion:
    """Pass-through exclusion rule active outside the spaced pass and for unspaced kinds."""

    def admits_cells(
        self,
        kind: Kind,
        purpose: str,
        cells: NDArray[np.int64],
        copies: Sequence[Spot],
    ) -> NDArray[np.bool_]:
        del kind, purpose, copies
        return np.ones(len(cells), dtype=np.bool_)

    def refuses_spot(
        self,
        kind: Kind,
        purpose: str,
        spot: Spot,
        copies: Sequence[Spot],
    ) -> str | None:
        del kind, purpose, spot, copies
        return None


NO_OP_EXCLUSION = NoOpExclusion()


@final
@dataclass(frozen=True, slots=True)
class HardRadiusExclusion:
    """Forbids any tile or anchor on the same level closer than the kind's hard separation
    radius to any standing copy."""

    spacing: SpotWeight
    count_of: Callable[[Kind, int], float]

    def admits_cells(
        self,
        kind: Kind,
        purpose: str,
        cells: NDArray[np.int64],
        copies: Sequence[Spot],
    ) -> NDArray[np.bool_]:
        ok = np.ones(len(cells), dtype=np.bool_)
        if not copies or len(cells) == 0:
            return ok
        radius = self.spacing.hard_radius(
            kind, spacing_purpose(purpose), self.count_of(kind, len(copies))
        )
        if radius <= 0.0:
            return ok
        r2 = radius * radius
        levels, xs, ys = cells[:, 0], cells[:, 1], cells[:, 2]
        for lv, cx, cy in copies:
            same = np.equal(levels, lv)
            if np.any(same):
                d2 = (xs - cx) ** 2.0 + (ys - cy) ** 2.0
                ok = np.where(same & (d2 < r2), False, ok)
        return ok

    def refuses_spot(
        self,
        kind: Kind,
        purpose: str,
        spot: Spot,
        copies: Sequence[Spot],
    ) -> str | None:
        if not copies:
            return None
        radius = self.spacing.hard_radius(
            kind, spacing_purpose(purpose), self.count_of(kind, len(copies))
        )
        if radius <= 0.0:
            return None
        r2 = radius * radius
        lv, x, y = spot
        for clv, cx, cy in copies:
            if clv == lv and (x - cx) ** 2 + (y - cy) ** 2 < r2:
                return f"{kind_key(kind)} at {(x, y)} within {radius:.1f} of copy at {(cx, cy)}"
        return None


@final
@dataclass(slots=True)
class SpacingRule:
    """A level PlacementRule enforcing an active ExclusionRule against CoverIndex's standing
    objects, rebuilt only when CoverIndex mutates."""

    catalog: Catalog
    level: int
    _rule: ExclusionRule = NO_OP_EXCLUSION
    _version: int = -1
    _copies: dict[Kind, list[Spot]] = field(default_factory=dict[Kind, list[Spot]])

    def arm(self, rule: ExclusionRule) -> None:
        self._rule = rule

    def disarm(self) -> None:
        self._rule = NO_OP_EXCLUSION

    def _sync(self, covers: CoverIndex) -> None:
        if covers.version == self._version:
            return
        copies: dict[Kind, list[Spot]] = {}
        for obj in covers.objs:
            found = spaced_identity(self.catalog, obj)
            if found is not None:
                copies.setdefault(found[0], []).append((self.level, obj.x, obj.y))
        self._copies = copies
        self._version = covers.version

    def refuses(self, covers: CoverIndex, obj: PlacedObject) -> list[str]:
        if self._rule is NO_OP_EXCLUSION:
            return []
        found = spaced_identity(self.catalog, obj)
        if found is None:
            return []
        kind, purpose = found
        self._sync(covers)
        reason = self._rule.refuses_spot(
            kind, purpose, (self.level, obj.x, obj.y), self._copies.get(kind, ())
        )
        return [reason] if reason is not None else []
