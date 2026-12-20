"""Rebuild maps in out/ directly from the run.json recorded beside each map."""

from __future__ import annotations

import contextlib
import io
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from vcmi_mapgen.cli.generate import GenerateOptions, generate, read_run
from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.config import load_config
from vcmi_mapgen.vcmi.install import VcmiInstall

_WORKER_KEY = "worker"
_held: dict[str, tuple[VcmiInstall, Settings]] = {}


def _init_worker(install: VcmiInstall, settings: Settings) -> None:
    ON.use_config(load_config(install))
    _held[_WORKER_KEY] = (install, settings)


def _run_one(opts: GenerateOptions) -> tuple[Path, str]:
    install, settings = _held[_WORKER_KEY]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        folder = generate(install, settings, opts)
    return folder, buf.getvalue()


def _child_runs(directory: Path) -> list[Path]:
    return sorted(
        child / "run.json"
        for child in directory.iterdir()
        if child.is_dir() and (child / "run.json").is_file()
    )


def _expand_target(target: str, out_dir: Path) -> list[Path]:
    p = Path(target)
    if p.is_file():
        return [p]
    if (p / "run.json").is_file():
        return [p / "run.json"]
    if (out_dir / target / "run.json").is_file():
        return [out_dir / target / "run.json"]
    if p.is_dir():
        runs = _child_runs(p)
        if not runs:
            sys.exit(f"no run.json found in {target!r}")
        return runs
    sys.exit(f"no run.json found for {target!r}")


def resolve_run_files(targets: Sequence[str], out_dir: Path, all_maps: bool = False) -> list[Path]:
    """Resolve map folders, bare names under ``out_dir``, ``run.json`` files or ``--all``
    into a deduplicated list of ``run.json`` paths."""
    raw: list[Path] = []
    if all_maps:
        runs = _child_runs(out_dir) if out_dir.is_dir() else []
        if not runs:
            sys.exit(f"no maps with run.json found in {out_dir}")
        raw.extend(runs)
    for target in targets:
        raw.extend(_expand_target(target, out_dir))
    if not raw:
        sys.exit('pass one or more map folders (e.g. "out/Stormy Frontier (7)"), or --all')
    found: list[Path] = []
    seen: set[Path] = set()
    for path in raw:
        key = path.resolve()
        if key not in seen:
            seen.add(key)
            found.append(path)
    return found


def regenerate_maps(
    install: VcmiInstall,
    settings: Settings,
    run_files: Sequence[Path],
    jobs: int = 1,
) -> list[Path]:
    """Rebuild each map described by ``run_files``, running up to ``jobs`` in parallel."""
    if jobs < 1:
        sys.exit("--jobs must be at least 1")
    plans = [(path, read_run(path)) for path in run_files]
    if jobs == 1 or len(plans) <= 1:
        return [generate(install, settings, opts) for _path, opts in plans]

    ordered = sorted(plans, key=lambda item: item[1].size, reverse=True)
    written: list[Path] = []
    failed = 0
    with ProcessPoolExecutor(
        max_workers=min(jobs, len(ordered)),
        initializer=_init_worker,
        initargs=(install, settings),
    ) as pool:
        futures = {pool.submit(_run_one, opts): path for path, opts in ordered}
        for future in as_completed(futures):
            path = futures[future]
            try:
                folder, log = future.result()
            except Exception as exc:
                failed += 1
                print(f"failed {path}: {exc}", file=sys.stderr, flush=True)
                continue
            print(log, end="", flush=True)
            written.append(folder)
    if failed:
        sys.exit(1)
    return written
