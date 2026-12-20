"""The composition: fill every slot of every size in a process pool, then write the mod."""

from __future__ import annotations

import contextlib
import importlib.metadata
import shutil
import statistics
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from vcmi_mapgen.cli.generate import GenerateOptions, file_stem, generate, open_catalog
from vcmi_mapgen.cli.pack.judge import Judge, PlayJudge, ReadingJudge
from vcmi_mapgen.cli.pack.lineup import Slot, lineup
from vcmi_mapgen.cli.pack.mod import LICENSE_FILE, Credits, write_mod
from vcmi_mapgen.cli.pack.select import Attempt, SlotRecord, fill, read_record, write_record
from vcmi_mapgen.cli.provenance import generator_version
from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import DEFAULT_VEGETATION
from vcmi_mapgen.core.priors.army import Ladder
from vcmi_mapgen.corpus.priors import load_priors
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.config import load_config
from vcmi_mapgen.vcmi.content.enabled import BASE_CONTENT
from vcmi_mapgen.vcmi.install import VcmiInstall

MOD_FOLDER = "mapgen-map-pack"
NO_SHARE = -1.0
WORKER_KEY = "worker"


@dataclass(frozen=True, slots=True)
class PackOptions:
    sizes: tuple[int, ...]
    count: int
    jobs: int
    attempts: int
    fair_floor: float | None
    arena: Path | None
    days: int
    play_timeout: int
    out: Path
    author: str


@dataclass(frozen=True, slots=True)
class Worker:
    """What one worker process holds for every slot it fills."""

    install: VcmiInstall
    settings: Settings
    opts: PackOptions
    judges: tuple[Judge, ...]


_held: dict[str, Worker] = {}


def _init_worker(install: VcmiInstall, settings: Settings, opts: PackOptions) -> None:
    ON.use_config(load_config(install))
    catalog = open_catalog(install, BASE_CONTENT)
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    ladder = Ladder(priors.effort.toll, priors.army)
    judges: list[Judge] = [ReadingJudge(catalog, ladder, opts.fair_floor)]
    if opts.arena is not None:
        judges.append(PlayJudge(opts.arena, opts.days, opts.play_timeout))
    _held[WORKER_KEY] = Worker(install, settings, opts, tuple(judges))


def make_candidate(
    install: VcmiInstall, settings: Settings, slot: Slot, seed: int, work: Path
) -> Path:
    """Generate the map of ``slot`` at ``seed`` into ``work/s<seed>/<stem>.vmap`` and log what
    ``generate`` prints to ``work/attempt_<seed>.log``."""
    work.mkdir(parents=True, exist_ok=True)
    recipe = slot.recipe
    opts = GenerateOptions(
        seed=seed,
        size=recipe.size,
        players=recipe.players,
        teams="ffa",
        water_mode=recipe.water_mode,
        subterrain=recipe.subterrain,
        overlays="none",
        renderers="vmap",
        stop_after=None,
        vegetation=DEFAULT_VEGETATION,
        name=slot.title,
    )
    with (
        (work / f"attempt_{seed}.log").open("w", encoding="utf-8") as log,
        contextlib.redirect_stdout(log),
    ):
        written = generate(install, settings, opts)
    target = work / f"s{seed}"
    if target.exists():
        shutil.rmtree(target)
    _ = shutil.move(written, target)
    vmap = target / f"{file_stem(slot.title)}.vmap"
    return vmap.rename(target / f"{slot.stem}.vmap")


def _fill_slot(slot: Slot, tried: tuple[Attempt, ...]) -> SlotRecord:
    w = _held[WORKER_KEY]
    folder = w.opts.out / "work" / slot.stem

    def mapmaker(s: Slot, seed: int, work: Path) -> Path:
        return make_candidate(w.install, w.settings, s, seed, work)

    record = fill(slot, mapmaker, w.judges, w.opts.attempts, folder, tried)
    _ = write_record(folder, record)
    return record


def _describe(slot: Slot) -> str:
    r = slot.recipe
    ground = "underground" if r.subterrain else "surface"
    return f"{slot.title} ({r.players} players, {r.water_mode}, {ground})"


def _line(record: SlotRecord) -> str:
    used = len(record.attempts)
    outcome = "empty" if record.kept_seed is None else f"kept seed {record.kept_seed}"
    return f"{_describe(record.slot)}: {outcome} after {used} attempts"


def _size_lines(records: Sequence[SlotRecord], sizes: Sequence[int]) -> list[str]:
    lines = ["per size: slots, kept, empty, attempts"]
    for size in sizes:
        group = [r for r in records if r.slot.recipe.size == size]
        kept = sum(r.kept_seed is not None for r in group)
        attempts = sum(len(r.attempts) for r in group)
        lines.append(
            f"  {size}: {len(group)} slots, {kept} kept, {len(group) - kept} empty, "
            + f"{attempts} attempts"
        )
    return lines


def _water_lines(records: Sequence[SlotRecord], sizes: Sequence[int]) -> list[str]:
    lines = ["per size and water mode: attempts, generation errors, reading passes, play passes"]
    for size in sizes:
        group = [r for r in records if r.slot.recipe.size == size]
        for mode in sorted({r.slot.recipe.water_mode for r in group}):
            attempts = [a for r in group if r.slot.recipe.water_mode == mode for a in r.attempts]
            errors = sum(bool(a.error) for a in attempts)
            reading = sum(v.passed for a in attempts for v in a.verdicts if v.judge == "reading")
            play = sum(v.passed for a in attempts for v in a.verdicts if v.judge == "play")
            lines.append(
                f"  {size} {mode}: {len(attempts)} attempts, {errors} errors, "
                + f"{reading} reading, {play} play"
            )
    return lines


def _fair_shares(records: Sequence[SlotRecord], size: int) -> list[float]:
    found: list[float] = []
    for r in records:
        if r.slot.recipe.size != size:
            continue
        for a in r.attempts:
            for v in a.verdicts:
                share = v.facts.get("fair_share")
                if v.judge == "reading" and isinstance(share, float | int) and share != NO_SHARE:
                    found.append(float(share))
    return found


def _share_lines(records: Sequence[SlotRecord], sizes: Sequence[int]) -> list[str]:
    lines = [
        "fair share per size over every attempt that reached the reading judge: min, median, max"
    ]
    for size in sizes:
        found = _fair_shares(records, size)
        if not found:
            lines.append(f"  {size}: no reading")
            continue
        low, middle, high = min(found), statistics.median(found), max(found)
        lines.append(f"  {size}: {low:.3f}, {middle:.3f}, {high:.3f} over {len(found)} attempts")
    return lines


def summary_lines(records: Sequence[SlotRecord]) -> list[str]:
    """Per size the slots, kept, empty and attempts, then per size and water mode the attempts,
    the generation errors and the reading and play passes, then over every attempt that reached
    the reading judge, per size the min, median and max of its fair share. An attempt whose map
    no seat claims anything on has no share and stays out of the last block."""
    sizes = sorted({r.slot.recipe.size for r in records})
    return [
        *_size_lines(records, sizes),
        *_water_lines(records, sizes),
        *_share_lines(records, sizes),
    ]


@dataclass(frozen=True, slots=True)
class Resume:
    """The slots of a rerun by what their saved record says."""

    kept: dict[str, SlotRecord]
    tried_out: dict[str, SlotRecord]
    to_fill: list[tuple[Slot, tuple[Attempt, ...]]]


def split_resume(
    slots: Sequence[Slot], saved: Mapping[str, SlotRecord | None], attempts: int
) -> Resume:
    """Sort ``slots`` by their saved record. A kept slot stays kept. An empty slot that made
    ``attempts`` or more attempts is tried out and costs nothing. Any other slot is to fill,
    with the attempts its record holds."""
    resume = Resume({}, {}, [])
    for slot in slots:
        record = saved.get(slot.stem)
        if record is not None and record.kept_seed is not None:
            resume.kept[slot.stem] = record
        elif record is not None and len(record.attempts) >= attempts:
            resume.tried_out[slot.stem] = record
        else:
            resume.to_fill.append((slot, () if record is None else record.attempts))
    return resume


def _read_license(root: Path) -> str:
    path = root / LICENSE_FILE
    if path.is_file():
        return path.read_text(encoding="utf-8")
    text = importlib.metadata.distribution("vcmi-mapgen").read_text(f"licenses/{LICENSE_FILE}")
    return text if text is not None else ""


def pack(install: VcmiInstall, settings: Settings, opts: PackOptions) -> int:
    """Fill every slot not yet kept or tried out, write the mod from every kept slot and print
    the summary. Returns 0 when every slot holds a map, 1 otherwise."""
    work = opts.out / "work"
    slots = [slot for size in opts.sizes for slot in lineup(size, opts.count)]
    resume = split_resume(
        slots, {slot.stem: read_record(work / slot.stem) for slot in slots}, opts.attempts
    )
    records = {**resume.kept, **resume.tried_out}
    print(
        f"{len(slots)} slots, {len(resume.kept)} kept already, "
        + f"{len(resume.tried_out)} tried out, {len(resume.to_fill)} to fill"
    )
    with ProcessPoolExecutor(
        max_workers=opts.jobs, initializer=_init_worker, initargs=(install, settings, opts)
    ) as pool:
        futures = [pool.submit(_fill_slot, slot, tried) for slot, tried in resume.to_fill]
        for future in as_completed(futures):
            record = future.result()
            records[record.slot.stem] = record
            print(_line(record), flush=True)
    ordered = [records[slot.stem] for slot in slots]
    skipped = [] if opts.arena is not None else ["play"]
    license_text = _read_license(settings.root)
    credits = Credits(generator_version(settings.root), opts.author, license_text)
    mod = write_mod(opts.out / MOD_FOLDER, work, ordered, credits, skipped)
    print(f"mod: {mod}")
    for line in summary_lines(ordered):
        print(line)
    empty = [r for r in ordered if r.kept_seed is None]
    for record in empty:
        print(f"empty: {_describe(record.slot)}")
    return 1 if empty else 0
