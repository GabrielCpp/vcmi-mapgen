"""The selection: fill one slot by trying seeds until a candidate passes every judge."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from vcmi_mapgen.cli.pack.judge import Judge, Verdict
from vcmi_mapgen.cli.pack.lineup import Recipe, Slot, seed_of
from vcmi_mapgen.core.model import JsonValue
from vcmi_mapgen.vcmi.formats import json_value as jv

RECORD_FILE = "slot.json"

type Mapmaker = Callable[[Slot, int, Path], Path]


@dataclass(frozen=True, slots=True)
class Attempt:
    """One seed tried for one slot: the verdicts it earned, or the error that stopped it."""

    seed: int
    verdicts: tuple[Verdict, ...]
    error: str = ""


@dataclass(frozen=True, slots=True)
class SlotRecord:
    """The attempts of one slot and the map it kept. ``vmap`` is the kept file relative to the
    work folder, empty when none."""

    slot: Slot
    attempts: tuple[Attempt, ...]
    kept_seed: int | None
    vmap: str


def _discard(vmap: Path, work: Path) -> None:
    if vmap.parent != work:
        shutil.rmtree(vmap.parent, ignore_errors=True)
        return
    vmap.unlink(missing_ok=True)
    shutil.rmtree(work / f"play_{vmap.stem}", ignore_errors=True)


def _judged(vmap: Path, recipe: Recipe, judges: Sequence[Judge]) -> tuple[Verdict, ...]:
    verdicts: list[Verdict] = []
    for judge in judges:
        verdict = judge.judge(vmap, recipe)
        verdicts.append(verdict)
        if not verdict.passed:
            break
    return tuple(verdicts)


def fill(  # noqa: PLR0913, PLR0917
    slot: Slot,
    mapmaker: Mapmaker,
    judges: Sequence[Judge],
    max_attempts: int,
    work: Path,
    tried: Sequence[Attempt] = (),
) -> SlotRecord:
    """Try seeds ``len(tried)`` to ``max_attempts`` of ``slot`` in order and keep the first
    candidate every judge passes. ``tried`` holds the attempts an earlier run made, so the
    record lists them first and no seed repeats. With ``max_attempts`` or more tried, nothing
    runs and the record is empty. A mapmaker that raises ends only its own attempt. The files
    of a failed candidate go."""
    attempts: list[Attempt] = list(tried)
    for attempt in range(len(attempts), max_attempts):
        seed = seed_of(slot, attempt)
        try:
            vmap = mapmaker(slot, seed, work)
        except (Exception, SystemExit) as e:
            attempts.append(Attempt(seed, (), f"{type(e).__name__}: {e}"))
            continue
        verdicts = _judged(vmap, slot.recipe, judges)
        attempts.append(Attempt(seed, verdicts, ""))
        if all(v.passed for v in verdicts):
            return SlotRecord(slot, tuple(attempts), seed, str(vmap.relative_to(work)))
        _discard(vmap, work)
    return SlotRecord(slot, tuple(attempts), None, "")


def write_record(folder: Path, record: SlotRecord) -> Path:
    """Write ``slot.json`` into ``folder`` and return its path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / RECORD_FILE
    _ = path.write_text(json.dumps(asdict(record), indent=2, sort_keys=True) + "\n", "utf-8")
    return path


def _fact(value: JsonValue) -> float | int | str:
    return value if isinstance(value, float | int | str) else str(value)


def _verdict(raw: JsonValue) -> Verdict:
    entry = jv.as_object(raw)
    facts = {k: _fact(v) for k, v in jv.as_object(entry.get("facts")).items()}
    return Verdict(jv.as_str(entry.get("judge")), entry.get("passed") is True, facts)


def _attempt(raw: JsonValue) -> Attempt:
    entry = jv.as_object(raw)
    verdicts = tuple(_verdict(v) for v in jv.as_list(entry.get("verdicts")))
    return Attempt(jv.as_int(entry.get("seed")), verdicts, jv.as_str(entry.get("error")))


def read_record(folder: Path) -> SlotRecord | None:
    """The record ``write_record`` saved in ``folder``. None when the file is missing or
    unreadable, or when it names a kept map that no longer exists."""
    try:
        entry = jv.as_object(jv.loads((folder / RECORD_FILE).read_text(encoding="utf-8")))
        slot = jv.as_object(entry.get("slot"))
        recipe = jv.as_object(slot.get("recipe"))
        kept = jv.opt_int(entry.get("kept_seed"))
        record = SlotRecord(
            Slot(
                jv.as_int(slot.get("index")),
                Recipe(
                    jv.as_int(recipe.get("size")),
                    jv.as_int(recipe.get("players")),
                    jv.as_str(recipe.get("water_mode")),
                    recipe.get("subterrain") is True,
                ),
            ),
            tuple(_attempt(a) for a in jv.as_list(entry.get("attempts"))),
            kept,
            jv.as_str(entry.get("vmap")),
        )
    except (OSError, ValueError, TypeError):
        return None
    if kept is not None and not (folder / record.vmap).is_file():
        return None
    return record
