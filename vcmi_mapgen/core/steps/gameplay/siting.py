"""Where each planned object stands. Each object first draws its own guard from its family's
corpus record, and every tile is ranked once under that guard. An object of no player is drawn
over the whole map, nearest its band first, by the spacing weight of its kind: a tile weighs
the more the closer its distance to the nearest copy of the kind comes to the corpus law, and
a zone with its share of the objects already standing is passed over. A rare mine stands first
on the even tiles its player reaches first, nearest its band and its target, and tries an
uneven tile only after every even one. Every object tries every group in rank order, so it
fills every site of its band before it drops to a worse band. A neutral town stands on the even
tiles furthest from every town already standing. A gold mine stands where the gold rule admits
it, behind a guard raised where the walk from home alone falls short of the far floor, the best
of its rank first, and where the loose gold rule admits it when no such tile takes it. A place
that upgrades an army stands behind the guard that holds it until the late day, whatever guard
its family drew, and where no spot takes it with that guard it does not stand. A prize of
its own power, such as a warrior's tomb, stands behind at least the guard of its price.

A tile's tier code is its spread change times ARRIVALS plus its arrival rank, so codes order
as the pair does and a code below ARRIVALS widens no gap."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import cast

import numpy as np
from numpy.typing import NDArray

from vcmi_mapgen.core.catalog import PlacementContext
from vcmi_mapgen.core.model import PlacedObject, Tile
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.placement.fallback import smaller
from vcmi_mapgen.core.placement.guard_draw import GuardDraw
from vcmi_mapgen.core.placement.late import late_guard
from vcmi_mapgen.core.placement.power import front_floor, guard_floor
from vcmi_mapgen.core.placement.site import (
    NEIGHBOURHOOD,
    Footing,
    OpenFooting,
    SidedFooting,
    SnugFooting,
    ZoneSite,
    footing_for,
    large,
    openness,
)
from vcmi_mapgen.core.placement.stack import DAYS_PER_WEEK
from vcmi_mapgen.core.priors.effort import BANDS
from vcmi_mapgen.core.reading.accounts import TOWN_GOLD
from vcmi_mapgen.core.reading.contest import soonest
from vcmi_mapgen.core.reading.effort import EffortMap
from vcmi_mapgen.core.reading.families import (
    TOP_LEVEL,
    UNGUARDED,
    family_purpose,
    mine_family,
)
from vcmi_mapgen.core.reading.mines import BASIC_MINE_RES, GOLD
from vcmi_mapgen.core.reading.promise import doors
from vcmi_mapgen.core.reading.repeats import Kind
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.core.reading.supply import NEAR
from vcmi_mapgen.core.steps.gameplay.allocate import keeps_even, promised_guard
from vcmi_mapgen.core.steps.gameplay.bands import Slot
from vcmi_mapgen.core.steps.gameplay.exclusion import (
    NO_OP_EXCLUSION,
    ExclusionRule,
    spacing_purpose,
)
from vcmi_mapgen.core.steps.gameplay.gold import GoldSpot
from vcmi_mapgen.core.steps.gameplay.kind_pool import KindPool
from vcmi_mapgen.core.steps.gameplay.pick import Pick, Picker
from vcmi_mapgen.core.steps.gameplay.reach import SLACK, Bands, Reach
from vcmi_mapgen.core.steps.gameplay.result import (
    GROUPS_KEEP,
    RANKED_KEEP,
    GroupStep,
    RankedTile,
    SlotRanking,
    Stood,
)
from vcmi_mapgen.core.steps.gameplay.spacing import SpotWeight

CENTRES = 40
TOWN_ROOM = 238
REPRICE = 12
ARRIVALS = 3
GOLD_FAMILY = mine_family(GOLD)
CONTESTED_FAMILIES: frozenset[str] = frozenset(
    {
        GOLD_FAMILY,
        PlacementContext.CONTESTED_VISITABLE,
        PlacementContext.GUARDED_PICKUP,
        PlacementContext.GUARDED_RESCUE,
    }
)
CONTESTED_MIN_GUARD: dict[str, int] = {
    PlacementContext.CONTESTED_VISITABLE: 2,
    PlacementContext.GUARDED_RESCUE: 4,
}
PROMISED = {mine_family(r): r for r in BASIC_MINE_RES}


type Days = tuple[int | None, ...]
type Codes = NDArray[np.int64]
type Key = tuple[int, int, int]
type Tier = tuple[int, int, int]
type Group = tuple[Tier, ZoneSite, NDArray[np.intp]]
type Shape = Callable[[Footing], Footing]
type View = tuple[list[Group], tuple[str, ...], tuple[Codes, ...]]

PASSES: tuple[tuple[bool, Shape], ...] = (
    (False, SnugFooting),
    (False, SidedFooting),
    (False, OpenFooting),
    (True, SnugFooting),
    (True, SidedFooting),
    (True, OpenFooting),
)
FOOTINGS = ("snug", "sided", "open")


@dataclass(frozen=True, slots=True)
class TileGrid:
    """Where each ranked tile sits on a (levels, rows, columns) grid."""

    shape: tuple[int, int, int]
    cells: tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.intp]]

    def worst_within(self, values: Codes, r: int) -> Codes:
        """Per tile, the largest of ``values`` within ``r`` tiles along its row, then along its
        column."""
        low = np.iinfo(np.int64).min
        present = np.zeros(self.shape, dtype=np.bool_)
        present[self.cells] = True
        grid = np.full(self.shape, low, dtype=np.int64)
        grid[self.cells] = values
        for axis in (2, 1):
            grid = np.where(present, _slide(grid, axis, r, low), low)
        return grid[self.cells]


def _slide(a: Codes, axis: int, r: int, low: int) -> Codes:
    n = a.shape[axis]
    pad = [(0, 0)] * 3
    pad[axis] = (r, r)
    padded = np.pad(a, pad, constant_values=low)
    best = a.copy()
    for d in range(2 * r + 1):
        window = [slice(None)] * 3
        window[axis] = slice(d, d + n)
        _ = np.maximum(best, padded[tuple(window)], out=best)
    return best


def _sooner(a: int | None, b: int | None) -> int | None:
    return b if a is None else a if b is None else min(a, b)


def owner(days: Days) -> int | None:
    """The player who reaches a tile first, the lowest on a tie, None when none does."""
    found = [(d, p) for p, d in enumerate(days) if d is not None]
    return min(found)[1] if found else None


def visit_days(obj: PlacedObject, maps: Sequence[EffortMap], least: int = 0) -> Days:
    """Per player, the fewest days to visit ``obj`` through any of its doors beating a guard
    of at least ``least``, None when the player never does."""
    return tuple(
        min((e.total for d in doors(obj) if (e := em.visit(d, least)) is not None), default=None)
        for em in maps
    )


def standing_visit(obj: PlacedObject, maps: Sequence[EffortMap]) -> tuple[int, int] | None:
    """The player who visits ``obj`` first and the days of that visit, None when no player
    reaches it."""
    days = visit_days(obj, maps)
    p = owner(days)
    if p is None:
        return None
    d = days[p]
    return None if d is None else (p, d)


@dataclass(frozen=True, slots=True)
class Tiles:
    """Every site tile in one table: its key, its site, its place on the level grid and its
    days per guard level and player, UNREACHED where the player never reaches it."""

    keys: Sequence[Key]
    site: NDArray[np.intp]
    days: Codes
    grid: TileGrid
    spots: Sequence[Spot] = ()

    @staticmethod
    def laid(sites: Sequence[ZoneSite]) -> Tiles:
        """The site tiles, not yet priced."""
        keys = [(s.lf.level, x, y) for s in sites for x, y in sorted(s.ts)]
        site = [i for i, s in enumerate(sites) for _t in s.ts]
        levels = sorted({k[0] for k in keys})
        size = max((max(x, y) for _lv, x, y in keys), default=0) + 1
        grid = TileGrid(
            (len(levels), size, size),
            (
                np.array([levels.index(k[0]) for k in keys], dtype=np.intp),
                np.array([k[2] for k in keys], dtype=np.intp),
                np.array([k[1] for k in keys], dtype=np.intp),
            ),
        )
        days = np.zeros((0, len(keys), 0), dtype=np.int64)
        return Tiles(keys, np.array(site, dtype=np.intp), days, grid, [Spot(*k) for k in keys])

    def priced(self, maps: Sequence[EffortMap], top: int) -> Tiles:
        """These tiles, each priced for each player from ``maps``."""
        days = [em.visits(self.spots, top) for em in maps]
        table = (
            np.stack(days, axis=-1)
            if days
            else np.zeros((top + 1, len(self.keys), 0), dtype=np.int64)
        )
        return Tiles(self.keys, self.site, table, self.grid, self.spots)


@dataclass(slots=True)
class Siting:
    """Stands planned objects over the zone sites, each tile priced in days per player, each
    object behind the guard ``draws`` gives it, and keeps what each player reaches of each
    family, each object at its effort past its own guard."""

    sites: Sequence[ZoneSite]
    picker: Picker
    band_of: Callable[[int], int]
    rng: random.Random
    reach: Reach
    toll: Sequence[int] = (0,)
    draws: GuardDraw = field(default_factory=GuardDraw)
    tiles: Tiles | None = None
    held: list[tuple[str, PlacedObject, int]] = field(
        default_factory=list[tuple[str, PlacedObject, int]]
    )
    maps: Sequence[EffortMap] = ()
    gold: GoldSpot | None = None
    homes: Sequence[PlacedObject] = ()
    coastal_zids: frozenset[tuple[int, int]] = frozenset()
    caps: dict[int, int] | None = None
    capped: frozenset[str] = frozenset()
    overflow: int = 0
    _lax: bool = False
    _band: Codes = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    _firsts: dict[int, tuple[NDArray[np.bool_], Codes, Codes]] = field(
        default_factory=dict[int, tuple[NDArray[np.bool_], Codes, Codes]]
    )
    spacing: SpotWeight | None = None
    exclusion: ExclusionRule = NO_OP_EXCLUSION
    pool: KindPool | None = None
    spacing_shortfall: Counter[str] = field(default_factory=Counter[str])
    _excluded_any: bool = False
    _kind: Kind | None = None
    _offers: dict[tuple[str, Kind, int], bool] = field(
        default_factory=dict[tuple[str, Kind, int], bool]
    )
    _cells: NDArray[np.int64] | None = None
    _rows: dict[int, tuple[list[Bands], NDArray[np.intp]]] = field(
        default_factory=dict[int, tuple[list[Bands], NDArray[np.intp]]]
    )
    ranking: list[SlotRanking] = field(default_factory=list[SlotRanking])
    _first_view: View | None = None
    _last_view: View | None = None
    _pool: list[Group] = field(default_factory=list[Group])
    _stood: Stood | None = None
    _smaller: bool = False
    _centre: tuple[int, tuple[int, int]] = (-1, (0, 0))
    _walk: tuple[tuple[GroupStep, ...], int] = ((), 0)
    _ranked: tuple[RankedTile, ...] = ()

    def price(self, maps: Sequence[EffortMap]) -> None:
        """Price every site tile for each player from ``maps``, as the effort to visit an
        entrance there, and count again what each player reaches."""
        laid = Tiles.laid(self.sites) if self.tiles is None else self.tiles
        self.tiles = laid.priced(maps, self._top())
        top = max(cast(list[int], self.tiles.days.ravel().tolist()), default=0) + 1
        self._band = np.array([self.band_of(d) for d in range(top)], dtype=np.int64)
        self._rows = {}
        self._firsts = {}
        self.maps = maps
        self.reach.clear()
        for family, obj, guard in self.held:
            self.reach.add(family, self._bands_at(obj, guard))

    def _top(self) -> int:
        return min(TOP_LEVEL, len(self.toll) - 1)

    def track(self, family: str, obj: PlacedObject, guard: int = 0) -> None:
        """Count ``obj`` of ``family`` in what each player reaches, behind its own guard of
        level ``guard``."""
        self.held.append((family, obj, guard))
        self.reach.add(family, self._bands_at(obj, guard))

    def _bands_at(self, obj: PlacedObject, guard: int) -> Bands:
        days = visit_days(obj, self.maps, guard)
        return tuple(None if d is None else self.band_of(d) for d in days)

    def stand(self, slot: Slot) -> tuple[str, PlacedObject] | None:
        """Stand one object of ``slot`` on the best site that takes it, with its family, behind
        the guard drawn for its family. The drawn object first looks for a spot where it sits
        snug for its size, then for a spot with one closed side, then for any spot in the open.
        It then gives way to a smaller object of the same family, which looks for the same
        spots in the same order. A large object, and any object in the open, tries the most
        open ground of a group first. Every object tries every group in rank order. When a
        live kind pool is attached and the slot has no pre-chosen kind, an exhausted kind is
        retired and another kind from the same family is drawn. None when no site takes any,
        and nothing stands."""
        purpose = family_purpose(slot.family)
        floor = CONTESTED_MIN_GUARD.get(slot.family, 0)
        guard = min(max(self.draws.draw(self.rng, slot.family), floor), self._top())
        if slot.kind is None and self.pool is not None and self.pool.is_spaced(slot.family):
            return self._stand_from_pool(slot, purpose, guard)
        stood = self._attempt(slot, purpose, guard)
        if stood is None and self._excluded_any:
            self.spacing_shortfall[slot.family] += 1
        self.record(slot, guard, self._stood)
        return stood

    def _stand_from_pool(
        self, slot: Slot, purpose: str, guard: int
    ) -> tuple[str, PlacedObject] | None:
        assert self.pool is not None
        self._first_view = self._last_view = self._stood = None
        self._walk, self._ranked = ((), 0), ()
        excluded_any = False
        tried = slot
        while (kind := self.pool.draw(slot.family)) is not None:
            tried = replace(slot, kind=kind)
            stood = self._attempt(tried, purpose, guard)
            if stood is not None:
                self.record(tried, guard, self._stood)
                return stood
            excluded_any = excluded_any or self._excluded_any
            self.pool.exhaust(slot.family, kind, by_spacing=self._excluded_any)
        if excluded_any or self.pool.spacing_exhausted(slot.family):
            self.spacing_shortfall[slot.family] += 1
        self.record(tried, guard, self._stood)
        return None

    def _attempt(self, slot: Slot, purpose: str, guard: int) -> tuple[str, PlacedObject] | None:
        self._first_view = self._last_view = self._stood = None
        self._walk, self._ranked = ((), 0), ()
        self._excluded_any = False
        stood = self._stand_drawn(slot, purpose, guard)
        if stood is None and self._capping(purpose, slot.family):
            self._lax = True
            try:
                stood = self._stand_drawn(slot, purpose, guard)
            finally:
                self._lax = False
            self.overflow += stood is not None
        return stood

    def _count_for(self, kind: Kind, stood: int) -> float | None:
        return None if self.pool is None else self.pool.expected(kind, stood)

    def record(self, slot: Slot, guard: int, stood: Stood | None) -> None:
        """Append the ranking of ``slot``: the tiles of the group it stood in, or of the first
        group it saw when nothing stood, with the groups it walked."""
        view = self._first_view
        keys = () if view is None else view[1]
        ranked = self._ranked
        if stood is None and view is not None and view[0]:
            ranked = self.ranked(view[0][0], view[2])
        walk, seen = self._walk
        self.ranking.append(
            SlotRanking(
                len(self.ranking),
                slot.family,
                slot.player,
                slot.band,
                slot.target,
                guard,
                keys,
                ranked,
                walk,
                seen,
                stood,
            )
        )

    def ranked(self, group: Group, cols: tuple[Codes, ...]) -> tuple[RankedTile, ...]:
        """The first RANKED_KEEP tiles of ``group`` in sort order, with their zone and the
        value of each sort column."""
        tiles = self.tiles
        assert tiles is not None
        _tier, site, rows = group
        out: list[RankedTile] = []
        for k in cast(list[int], rows[:RANKED_KEEP].tolist()):
            level, x, y = tiles.keys[k]
            out.append(RankedTile(level, x, y, site.zid, self._values(cols, k)))
        return tuple(out)

    @staticmethod
    def _values(cols: tuple[Codes, ...], k: int) -> tuple[int, ...]:
        return tuple(int(cast(int, c[k])) for c in cols)

    def _step(self, at: int, group: Group, cols: tuple[Codes, ...], outcome: str) -> GroupStep:
        tiles = self.tiles
        assert tiles is not None
        _tier, site, rows = group
        k = cast(list[int], rows[:1].tolist())[0]
        level, x, y = tiles.keys[k]
        return GroupStep(at, level, x, y, site.zid, len(rows), self._values(cols, k), outcome)

    def note(
        self, groups: list[Group], names: tuple[str, ...], cols: tuple[Codes, ...]
    ) -> list[Group]:
        view = (groups, names, cols)
        if self._first_view is None:
            self._first_view = view
        self._last_view = view
        return groups

    def _capping(self, purpose: str, family: str) -> bool:
        return (
            self.caps is not None
            and not self._lax
            and purpose in self.capped
            and family not in CONTESTED_FAMILIES
        )

    def _full(self, site: ZoneSite) -> bool:
        caps = self.caps
        assert caps is not None
        return caps.get(self.sites.index(site), 0) <= 0

    def _stand_drawn(self, slot: Slot, purpose: str, guard: int) -> tuple[str, PlacedObject] | None:
        self._kind = None
        if slot.player is None and purpose == Purpose.TOWN:
            guard = max(guard, self._town_guard())
        if self.gold is not None and slot.family in CONTESTED_FAMILIES:
            return self._stand_gold(slot, purpose, guard)
        if self.gold is not None and slot.family == PlacementContext.MARITIME_SUPPORT:
            stood = self._stand_gold(slot, purpose, guard)
            if stood is not None:
                return stood
        if self._weighted(slot, purpose):
            return self._stand_spread(slot, purpose, guard)
        groups = self._pool = self._groups(slot, purpose, guard)
        return self._stand(slot.family, groups, {})

    def _town_guard(self) -> int:
        """The guard level a neutral town stands behind, the price of its week of pay. The
        corpus records none."""
        if not self.sites:
            return 0
        return self.sites[0].stacks.ladder.level_of(front_floor(DAYS_PER_WEEK * TOWN_GOLD))

    def _weighted(self, slot: Slot, purpose: str) -> bool:
        """Whether ``slot`` is drawn over the whole map by the spacing weight of its kind: it
        serves no player and is no town."""
        return slot.player is None and purpose != Purpose.TOWN

    def _stand_spread(
        self, slot: Slot, purpose: str, guard: int
    ) -> tuple[str, PlacedObject] | None:
        self._kind = slot.kind
        groups = self._pool = self._groups(slot, purpose, guard)
        uncrowded = [g for g in groups if g[0][0] <= BANDS]
        crowded = [g for g in groups if g[0][0] > BANDS]
        if uncrowded and (stood := self._stand(slot.family, uncrowded, {})) is not None:
            return stood
        return self._stand(slot.family, crowded, {}) if crowded else None

    def _stand_gold(self, slot: Slot, purpose: str, guard: int) -> tuple[str, PlacedObject] | None:
        self._kind = slot.kind
        picks: dict[tuple[ZoneSite, str, int], Pick | None] = {}
        for loose in (False, True):
            groups = self._pool = self._groups(slot, purpose, guard, loose, contested=True)
            stood = self._stand(slot.family, groups, picks)
            if stood is not None:
                return stood
        return None

    def _stand(
        self,
        dealt: str,
        groups: Sequence[Group],
        picks: dict[tuple[ZoneSite, str, int], Pick | None],
    ) -> tuple[str, PlacedObject] | None:
        purpose = family_purpose(dealt)
        capping = self._capping(purpose, dealt)
        cols = () if self._last_view is None else self._last_view[2]
        index = {id(g[2]): i for i, g in enumerate(self._pool)}
        for footing, (fallback, shape) in enumerate(PASSES):
            walk: list[GroupStep] = []
            count = 0
            for group in groups:
                tier, site, rows = group
                count += 1
                parts: list[tuple[str, Pick, NDArray[np.intp]]] = []
                if capping and self._full(site):
                    outcome = "zone_full"
                else:
                    parts = self._parts(dealt, site, rows, picks)
                    outcome = "no_room" if parts else "no_object"
                for family, pick, part in parts:
                    centres = self._centres(part)
                    guard = self._even_guard(family, cast(list[int], part[:1].tolist())[0], tier[1])
                    obj = self._try(family, site, centres, pick, (fallback, shape, guard))
                    if obj is not None:
                        self._took(family, site)
                        at = index[id(rows)]
                        kept = walk[: GROUPS_KEEP - 1] if len(walk) >= GROUPS_KEEP else walk
                        here = self._step(at, group, cols, "stood")
                        self._walk = (tuple([*kept, here]), count)
                        self._ranked = self.ranked(group, cols)
                        tried_at, centre = self._centre
                        heads = self._centres(rows)
                        self._stood = Stood(
                            site.lf.level,
                            obj.x,
                            obj.y,
                            family,
                            guard,
                            FOOTINGS[footing % len(FOOTINGS)],
                            self._smaller,
                            at,
                            False,
                            self._lax,
                            centre,
                            heads.index(centre) if centre in heads else -1,
                            tried_at,
                        )
                        return family, obj
                if len(walk) < GROUPS_KEEP:
                    walk.append(self._step(index[id(rows)], group, cols, outcome))
            self._walk = (tuple(walk), count)
        return None

    def _even_guard(self, family: str, k: int, guard: int) -> int:
        """The guard a mine of a promised resource stands behind at tile ``k``: the lowest
        level from ``guard`` up to its promised level that keeps the players even on its
        resource, the promised level when none does. Any other object keeps ``guard``."""
        res = PROMISED.get(family)
        tiles = self.tiles
        if res is None or tiles is None:
            return guard
        top = promised_guard(res)
        best = self._nearest(family)
        for level in range(guard, top):
            row = cast(list[int], cast(Codes, tiles.days[level, k]).tolist())
            if keeps_even(best, tuple(None if d < 0 else d for d in row)):
                return level
        return max(guard, top)

    def _nearest(self, family: str) -> Days:
        """Per player, the fewest days to a standing object of ``family`` past its own guard."""
        best: list[int | None] = [None] * len(self.maps)
        for f, obj, guard in self.held:
            if f == family:
                for p, d in enumerate(visit_days(obj, self.maps, guard)):
                    best[p] = _sooner(best[p], d)
        return tuple(best)

    def _took(self, family: str, site: ZoneSite) -> None:
        if self.caps is not None and family_purpose(family) in self.capped:
            i = self.sites.index(site)
            self.caps[i] = max(0, self.caps.get(i, 0) - 1)

    def _parts(
        self,
        dealt: str,
        site: ZoneSite,
        rows: NDArray[np.intp],
        picks: dict[tuple[ZoneSite, str, int], Pick | None],
    ) -> list[tuple[str, Pick, NDArray[np.intp]]]:
        drawn = self._first(picks, site, [dealt], cast(list[int], rows[:1].tolist())[0])
        return [] if drawn is None else [(*drawn, rows)]

    def _first(
        self,
        picks: dict[tuple[ZoneSite, str, int], Pick | None],
        site: ZoneSite,
        families: list[str],
        k: int,
    ) -> tuple[str, Pick] | None:
        for family in families:
            if (site, family, k) not in picks:
                picks[site, family, k] = self.picker.pick(
                    family, site.zone.terrain, site.st, self._kind
                )
            pick = picks[site, family, k]
            if pick is not None:
                return family, pick
        return None

    def _try(
        self,
        family: str,
        site: ZoneSite,
        centres: list[Tile],
        pick: Pick,
        how: tuple[bool, Shape, int],
    ) -> PlacedObject | None:
        fallback, shape, guard = how
        purpose = family_purpose(family)
        idents = smaller(site, pick.pool, pick.ident) if fallback else [pick.ident]
        for ident in idents:
            spec = site.catalog.spec(ident.kind)
            obj_purpose = spec.purpose if spec is not None and spec.purpose else purpose
            priced = site.stacks.ladder.level_of(guard_floor(site.catalog, ident.kind, None))
            held = max(guard, priced, late_guard(site.catalog, site.stacks, ident) or 0)
            opens = large(ident) or shape is OpenFooting
            at = self._open_first(site, centres) if opens else centres
            obj = site.place(obj_purpose, ident, at, shape(footing_for(obj_purpose, held)), held)
            if obj is not None:
                self._smaller = fallback and ident != pick.ident
                self._centre = next(
                    (
                        (i, c)
                        for i, c in enumerate(at)
                        if max(abs(c[0] - obj.x), abs(c[1] - obj.y)) <= NEIGHBOURHOOD
                    ),
                    (-1, (obj.x, obj.y)),
                )
                self.picker.use(ident, obj)
                self.track(family, obj, 0 if purpose in UNGUARDED else held)
                return obj
        return None

    @staticmethod
    def _open_first(site: ZoneSite, centres: list[Tile]) -> list[Tile]:
        room = {c: openness(site, c, NEIGHBOURHOOD) for c in centres}
        return sorted(centres, key=lambda c: -room[c])

    def _groups(
        self,
        slot: Slot,
        purpose: str,
        guard: int,
        loose: bool = False,
        *,
        contested: bool = False,
    ) -> list[Group]:
        """The tiles under a guard of level ``guard``, those that widen the gap least first,
        grouped by tier and site, at most CENTRES per group. A tier is the spread change, or the
        bands off for an object of no player, then the guard level and the arrival rank. A gold
        mine stands behind the guard each tile needs to pass the far floor, at least ``guard``,
        and keeps only the tiles the gold rule admits with every tile within NEIGHBOURHOOD of them
        admitted too, or the tiles the ``loose`` gold rule admits. The gold mine is drawn over the
        admitted tiles by the spacing weight of its kind, an uncrowded tile first. A neutral
        town keeps only the tiles with TOWN_ROOM tiles of land around them, ranks those that
        widen the gap least first, then furthest from every town. Any other object of no player
        is drawn over the tiles by the spacing weight of its kind, band by band, as `_drawn`
        says."""
        tiles = self.tiles
        if tiles is None:
            return []
        n = len(tiles.keys)
        r = np.random.default_rng(self.rng.getrandbits(64)).random(n)
        zero = np.zeros(n, dtype=np.int64)
        level = 0 if purpose in UNGUARDED else guard
        held = np.full(n, guard, dtype=np.int64)
        code, band, target = zero, zero, zero
        names = ("spread", "arrival")
        crowded, shown = zero, zero
        key: NDArray[np.float64] = np.zeros(n, dtype=np.float64)
        spaced = False
        ok = np.ones(n, dtype=np.bool_)
        days = cast(Codes, tiles.days[0])
        if self.gold is not None and (contested or slot.family in CONTESTED_FAMILIES):
            held = self.gold.guards(tiles.days, guard, self._top())
            priced = tiles.days[np.maximum(held, 0), np.arange(n)]
            ok, target = replace(self.gold, guard=0).rank(priced, loose)
            ok = ok & (held >= 0) & self._open(slot, purpose, tiles)
            if not loose:
                out = tiles.grid.worst_within(np.logical_not(ok).astype(np.int64), NEIGHBOURHOOD)
                ok = cast(NDArray[np.bool_], out == 0)
            code = zero
            for lv in cast(list[int], np.unique(held[held >= 0]).tolist()):
                at = cast(NDArray[np.bool_], held == lv)
                code = np.where(at, self._code(slot.family, lv, zero), code)
            names = ("spread", "arrival", "target")
            if slot.kind is not None and self.spacing is not None:
                spaced = True
                copies = self.picker.stood.get(slot.kind, ())
                weight, tight = self.spacing.spots(
                    slot.kind,
                    spacing_purpose(purpose),
                    self._cells_of(tiles),
                    copies,
                    count=self._count_for(slot.kind, len(copies)),
                )
                key = np.log(np.maximum(r, np.finfo(np.float64).tiny)) / weight
                crowded, shown = tight.astype(np.int64), (weight * 1000).astype(np.int64)
                names = ("spread", "arrival", "target", "weight")
        elif purpose == Purpose.TOWN and slot.player is None:
            code = self._code(slot.family, level, zero)
            spread = code // ARRIVALS
            gap = town_gap(tiles, self._towns())
            ok = town_room(tiles, self.sites) >= TOWN_ROOM
            order = cast(NDArray[np.intp], np.lexsort((r, -gap, spread)))
            kept = order[ok[order]]
            grouped = self._grouped(tiles, kept, np.stack((spread, held, zero))[:, kept])
            return self.note(grouped, ("spread", "gap"), (spread, gap))
        elif self._weighted(slot, purpose):
            return self._drawn(slot, purpose, (level, guard), r)
        elif slot.player is not None and slot.band is not None and slot.target is not None:
            mine = days[:, slot.player]
            own = np.where(mine < 0, 2, (mine > soonest(days)).astype(np.int64))
            at = np.maximum(mine, 0)
            band = np.where(mine < 0, 0, np.abs(self._band[at] - slot.band))
            target = np.where(mine < 0, 0, np.abs(at - slot.target))
            code = self._code(slot.family, level, own)
            names = ("spread", "arrival", "band_off", "target")
        spread, own = np.divmod(code, ARRIVALS)
        if spaced:
            order = cast(NDArray[np.intp], np.lexsort((-key, crowded, own, spread)))
        else:
            order = cast(NDArray[np.intp], np.lexsort((r, target, band, own, spread)))
        kept = order[ok[order]]
        grouped = self._grouped(tiles, kept, np.stack((spread, held, own))[:, kept])
        columns = {
            "spread": spread,
            "arrival": own,
            "band_off": band,
            "target": target,
            "weight": shown,
        }
        return self.note(grouped, names, tuple(columns[n] for n in names))

    def _code(self, family: str, level: int, own: Codes) -> Codes:
        """Per tile, the worst tier code within NEIGHBOURHOOD of it, the object behind a guard
        of ``level`` and ``own`` its arrival rank."""
        tiles = self.tiles
        assert tiles is not None
        return tiles.grid.worst_within(self._spreads(family, level) * ARRIVALS + own, NEIGHBOURHOOD)

    def _arrival(self, level: int) -> tuple[NDArray[np.bool_], Codes, Codes]:
        """Per tile under a guard of ``level``, whether a player visits it, the first visit
        in days and its band."""
        if level not in self._firsts:
            tiles = self.tiles
            assert tiles is not None
            first = soonest(cast(Codes, tiles.days[level]))
            at = np.minimum(first, len(self._band) - 1)
            self._firsts[level] = (first < len(self._band), at, self._band[at])
        return self._firsts[level]

    def _drawn(
        self, slot: Slot, purpose: str, how: tuple[int, int], r: NDArray[np.float64]
    ) -> list[Group]:
        """The tiles of an object of no player, uncrowded tiles ahead of crowded ones and band by
        band inside each. Inside a tier the open tiles come in a weighted random order without
        replacement, a tile weighing the spacing weight of the slot's kind there, from the draw
        ``r`` of each tile. A tier's walk takes at most CENTRES tiles for each site it holds,
        cut into blocks of CENTRES tiles, each block split by site, so a block is a group and a
        failed spot leaves the pool. ``how`` is the level the tiles are priced at and the
        guard."""
        tiles = self.tiles
        assert tiles is not None
        level, guard = how
        n = len(tiles.keys)
        if slot.band is None:
            off = np.zeros(n, dtype=np.int64)
        else:
            reached, _at, arrival = self._arrival(level)
            off = np.where(reached, np.abs(arrival - slot.band), BANDS)
        cells = self._cells_of(tiles)
        weight = np.ones(n, dtype=np.float64)
        crowded = np.zeros(n, dtype=np.bool_)
        if slot.kind is not None and self.spacing is not None:
            copies = self.picker.stood.get(slot.kind, ())
            weight, crowded = self.spacing.spots(
                slot.kind,
                spacing_purpose(purpose),
                cells,
                copies,
                count=self._count_for(slot.kind, len(copies)),
            )
        tier = crowded.astype(np.int64) * (BANDS + 1) + off
        key = np.log(np.maximum(r, np.finfo(np.float64).tiny)) / weight
        order = cast(NDArray[np.intp], np.lexsort((-key, tier)))
        kept = order[self._open(slot, purpose, tiles)[order]]
        groups: list[Group] = []
        if len(kept) == 0:
            return groups
        for band in np.split(kept, np.flatnonzero(np.diff(tier[kept])) + 1):
            walk = band[: CENTRES * len(np.unique(tiles.site[band]))]
            for start in range(0, len(walk), CENTRES):
                block = walk[start : start + CENTRES]
                sites = tiles.site[block]
                ids, first = np.unique(sites, return_index=True)
                at: Tier = (int(tier[block[0]]), guard, 0)
                for site in cast(list[int], ids[np.argsort(first)].tolist()):
                    groups.append((at, self.sites[site], block[sites == site]))
        shown = (weight * 1000).astype(np.int64)
        return self.note(
            groups, ("band_off", "crowded", "weight"), (off, crowded.astype(np.int64), shown)
        )

    def _cells_of(self, tiles: Tiles) -> NDArray[np.int64]:
        if self._cells is None or len(self._cells) != len(tiles.keys):
            self._cells = np.array(tiles.keys, dtype=np.int64).reshape(-1, 3)
        return self._cells

    def _open(self, slot: Slot, purpose: str, tiles: Tiles) -> NDArray[np.bool_]:
        """Per tile, whether its site offers the slot's kind, is not full while capping, and is
        admitted by the spacing exclusion rule."""
        capping = self._capping(purpose, slot.family)
        coastal_only = slot.family == PlacementContext.MARITIME_SUPPORT
        site_ok = np.ones(len(self.sites), dtype=np.bool_)
        for i, site in enumerate(self.sites):
            if (coastal_only and (site.lf.level, site.zid) not in self.coastal_zids) or (
                capping and self._full(site)
            ):
                site_ok[i] = False
            elif slot.kind is not None:
                site_ok[i] = self._offers_kind(slot, i, site)
        ok = site_ok[tiles.site]
        if slot.kind is not None:
            copies = self.picker.stood.get(slot.kind, ())
            admitted = self.exclusion.admits_cells(
                slot.kind, purpose, self._cells_of(tiles), copies
            )
            if np.any(ok & ~admitted):
                self._excluded_any = True
            ok = ok & admitted
        return ok

    def _offers_kind(self, slot: Slot, i: int, site: ZoneSite) -> bool:
        assert slot.kind is not None
        key = (slot.family, slot.kind, i)
        if key not in self._offers:
            self._offers[key] = self.picker.offers(
                slot.family, site.zone.terrain, site.st, slot.kind
            )
        return self._offers[key]

    def _grouped(self, tiles: Tiles, kept: NDArray[np.intp], tier: Codes) -> list[Group]:
        if len(kept) == 0:
            return []
        step = np.concatenate(([0], np.any(np.not_equal(tier[:, 1:], tier[:, :-1]), axis=0)))
        key = np.cumsum(step) * len(self.sites) + tiles.site[kept]
        _keys, first, member = np.unique(key, return_index=True, return_inverse=True)
        by = kept[np.argsort(member, kind="stable")]
        counts = np.bincount(member)
        starts = cast(list[int], (np.cumsum(counts) - counts).tolist())
        sizes = cast(list[int], np.minimum(counts, CENTRES).tolist())
        heads = cast(list[int], tiles.site[kept[first]].tolist())
        tiers = cast(list[list[int]], tier[:, first].T.tolist())
        groups: list[Group] = []
        for g in cast(list[int], np.argsort(first).tolist()):
            s, gd, o = tiers[g]
            groups.append(((s, gd, o), self.sites[heads[g]], by[starts[g] : starts[g] + sizes[g]]))
        return groups

    def _towns(self) -> list[PlacedObject]:
        homes = {id(o) for o in self.homes}
        stood = [o for s in self.sites for o in s.objs if o.purpose == Purpose.TOWN]
        return [*self.homes, *(o for o in stood if id(o) not in homes)]

    def _centres(self, rows: NDArray[np.intp]) -> list[Tile]:
        tiles = self.tiles
        assert tiles is not None
        return [(tiles.keys[k][1], tiles.keys[k][2]) for k in cast(list[int], rows.tolist())]

    def _spreads(self, family: str, level: int) -> Codes:
        rows, back = self._patterns(level)
        slack = 0 if family_purpose(family) == Purpose.TOWN else SLACK
        cost = [self.reach.cost(family, row, slack) for row in rows]
        return np.array(cost, dtype=np.int64)[back]

    def _patterns(self, level: int) -> tuple[list[Bands], NDArray[np.intp]]:
        if level not in self._rows:
            tiles = self.tiles
            assert tiles is not None
            days = cast(Codes, tiles.days[level])
            bands = np.where(days >= 0, self._band[np.maximum(days, 0)], 0)
            rows, back = _unique_rows(bands)
            self._rows[level] = (
                [
                    tuple(None if b == 0 else b for b in row)
                    for row in cast(list[list[int]], rows.tolist())
                ],
                back.reshape(-1),
            )
        return self._rows[level]


def town_gap(tiles: Tiles, towns: Sequence[PlacedObject]) -> Codes:
    """Per tile, the tiles to the centre of the nearest of ``towns`` on its level, or to its
    mirror image across the nearest map edge when that is nearer, rounded down."""
    _lv, rows, cols = tiles.grid.shape
    keys: NDArray[np.float64] = np.array(tiles.keys, dtype=np.float64).reshape(-1, 3)
    level, x, y = keys[:, 0], keys[:, 1], keys[:, 2]
    edge = np.minimum(np.minimum(x + 1, cols - x), np.minimum(y + 1, rows - y))
    gap = (2 * edge).astype(np.int64)
    for town in towns:
        cx = town.x - (town.footprint.width - 1) / 2.0
        cy = town.y - (town.footprint.height - 1) / 2.0
        d = np.where(np.equal(level, town.level), np.hypot(x - cx, y - cy), np.inf)
        gap = np.minimum(gap, np.minimum(d, rows + cols).astype(np.int64))
    return gap


def town_room(tiles: Tiles, sites: Sequence[ZoneSite]) -> Codes:
    """Per tile, the tiles of land, neither water nor rock, within NEAR of it on its level."""
    room = np.zeros(len(tiles.keys), dtype=np.int64)
    keys: NDArray[np.intp] = np.array(tiles.keys, dtype=np.intp).reshape(-1, 3)
    fields = {s.lf.level: s.lf for s in sites}
    for level, lf in fields.items():
        w, h = lf.size
        land = np.ones((h + 2 * NEAR, w + 2 * NEAR), dtype=np.int64)
        land[:NEAR, :] = 0
        land[-NEAR:, :] = 0
        land[:, :NEAR] = 0
        land[:, -NEAR:] = 0
        for x, y in lf.barrier:
            land[y + NEAR, x + NEAR] = 0
        sums = np.zeros((h + 2 * NEAR + 1, w + 2 * NEAR + 1), dtype=np.int64)
        sums[1:, 1:] = land.cumsum(axis=0).cumsum(axis=1)
        on = np.equal(keys[:, 0], level)
        x = cast(NDArray[np.intp], keys[on, 1])
        y = cast(NDArray[np.intp], keys[on, 2])
        side = 2 * NEAR + 1
        room[on] = sums[y + side, x + side] - sums[y, x + side] - sums[y + side, x] + sums[y, x]
    return room


def _unique_rows(rows: Codes) -> tuple[Codes, NDArray[np.intp]]:
    """``np.unique(rows, axis=0, return_inverse=True)`` for rows of small non-negative codes,
    each row read as one number so the sort runs over a single column."""
    base = int(cast(int, rows.max(initial=0))) + 1
    if base ** rows.shape[1] >= 2**62:
        return np.unique(rows, axis=0, return_inverse=True)
    key: Codes = np.zeros(rows.shape[0], dtype=np.int64)
    for j in range(rows.shape[1]):
        key = np.add(np.multiply(key, base), rows[:, j])
    _keys, first, back = np.unique(key, return_index=True, return_inverse=True)
    return rows[first], back


def place_slots(
    siting: Siting,
    slots: Sequence[Slot],
    rank: Callable[[str], int],
    price: Callable[[], Sequence[EffortMap]],
) -> Counter[str]:
    """Stand each slot in order, pricing the map again whenever the rank changes and after
    every REPRICE objects. Returns the count placed per family."""
    placed: Counter[str] = Counter()
    last: int | None = None
    since = 0
    for slot in slots:
        r = rank(family_purpose(slot.family))
        if r != last or since >= REPRICE:
            siting.price(price())
            last, since = r, 0
        stood = siting.stand(slot)
        if stood is not None:
            placed[stood[0]] += 1
            since += 1
    return placed
