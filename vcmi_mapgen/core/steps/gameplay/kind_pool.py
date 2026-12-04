"""The live kind pool: draws non-exhausted kinds per family weighted by eligible terrain share,
tracks expected per-kind counts for spacing calibration, and retires kinds whose legal space is
exhausted."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vcmi_mapgen.core.placement.site import ZoneSite
from vcmi_mapgen.core.reading.families import family_purpose
from vcmi_mapgen.core.reading.repeats import SPACED, Kind
from vcmi_mapgen.core.steps.gameplay.bands import Slot
from vcmi_mapgen.core.steps.gameplay.pick import Picker
from vcmi_mapgen.core.steps.gameplay.quota import CONTEXT_VISITABLES

_CONTEXT_SET = frozenset(CONTEXT_VISITABLES)


def is_spaced_family(family: str) -> bool:
    """Whether slots of ``family`` draw a concrete spaced kind from the pool."""
    return family_purpose(family) in SPACED or family in _CONTEXT_SET


@dataclass(slots=True)
class KindPool:
    """Live per-family kind selector with expected copy counts and exhaustion tracking."""

    rng: random.Random
    weights: Mapping[str, tuple[tuple[Kind, float], ...]]
    expected_counts: Mapping[Kind, float]
    _exhausted: defaultdict[str, set[Kind]] = field(
        default_factory=lambda: defaultdict[str, set[Kind]](set)
    )
    _spacing_exhausted: set[str] = field(default_factory=set[str])

    @classmethod
    def build(
        cls,
        picker: Picker,
        sites: Sequence[ZoneSite],
        slots: Sequence[Slot],
        rng: random.Random,
    ) -> KindPool:
        """Build a pool from ``sites`` and planned ``slots``, weighting each kind by the
        eligible tile share across ``sites`` and computing expected counts from standing copies
        plus planned family slot counts."""
        total = max(sum(len(s.ts) for s in sites), 1)
        family_slots = Counter(s.family for s in slots if is_spaced_family(s.family))
        weights: dict[str, tuple[tuple[Kind, float], ...]] = {}
        expected: dict[Kind, float] = {k: float(len(spots)) for k, spots in picker.stood.items()}
        for family, count in sorted(family_slots.items()):
            by_kind: defaultdict[Kind, float] = defaultdict(float)
            for site in sites:
                share = len(site.ts) / total
                for kind, prob in picker.kinds(family, site.zone.terrain, site.st).items():
                    by_kind[kind] += share * prob
            ordered = tuple(
                (k, by_kind[k])
                for k in sorted(by_kind, key=lambda item: (item[0] or "", item[1] or ""))
                if by_kind[k] > 0.0
            )
            weights[family] = ordered
            norm = sum(w for _k, w in ordered)
            if norm > 0.0:
                for kind, w in ordered:
                    expected[kind] = expected.get(kind, 0.0) + count * (w / norm)
        return cls(rng, weights, expected)

    @staticmethod
    def is_spaced(family: str) -> bool:
        return is_spaced_family(family)

    def expected(self, kind: Kind, stood: int) -> float:
        """Effective copy count for spacing calibration: at least ``stood + 1`` once one copy
        stands so spacing engages on copy two and beyond."""
        base = self.expected_counts.get(kind, 0.0)
        return max(base, float(stood + 1)) if stood >= 1 else base

    def draw(self, family: str) -> Kind | None:
        """Draw one non-exhausted kind for ``family``, or None when none remain."""
        dead = self._exhausted[family]
        live = [(k, w) for k, w in self.weights.get(family, ()) if k not in dead]
        if not live:
            return None
        kinds = [k for k, _w in live]
        probs = [w for _k, w in live]
        return self.rng.choices(kinds, weights=probs, k=1)[0]

    def exhaust(self, family: str, kind: Kind, *, by_spacing: bool = False) -> None:
        """Retire ``kind`` from ``family`` after no legal spot remained on the map."""
        self._exhausted[family].add(kind)
        if by_spacing:
            self._spacing_exhausted.add(family)

    def spacing_exhausted(self, family: str) -> bool:
        """Whether ``family`` had at least one kind retired after spacing exclusion."""
        return family in self._spacing_exhausted
