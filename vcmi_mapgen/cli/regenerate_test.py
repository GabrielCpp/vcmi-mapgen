"""Tests for cli.regenerate: resolving run.json targets and forwarding options to generate."""

from __future__ import annotations

from pathlib import Path

import pytest

from vcmi_mapgen.cli import regenerate as regen_mod
from vcmi_mapgen.cli.generate import GenerateOptions, write_run
from vcmi_mapgen.cli.regenerate import regenerate_maps, resolve_run_files
from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.vcmi.install import VcmiInstall


def _opts(seed: int, size: int = 36) -> GenerateOptions:
    return GenerateOptions(
        seed=seed,
        size=size,
        players=2,
        teams="ffa",
        water_mode="topology",
        subterrain=False,
        overlays="none",
        renderers="vmap",
        stop_after=None,
        vegetation="routes",
    )


def _make_run(out_dir: Path, name: str, seed: int) -> Path:
    folder = out_dir / name
    folder.mkdir(parents=True)
    return write_run(folder, _opts(seed))


def test_resolve_run_files_accepts_folder_bare_name_and_file(tmp_path: Path) -> None:
    out = tmp_path / "out"
    first = _make_run(out, "Alpha (1)", 1)
    second = _make_run(out, "Beta (2)", 2)
    third = _make_run(out, "Gamma (3)", 3)
    resolved = resolve_run_files([str(first.parent), "Beta (2)", str(third)], out)
    assert resolved == [first, second, third]


def test_resolve_run_files_expands_directory_and_all_without_duplicates(tmp_path: Path) -> None:
    out = tmp_path / "out"
    alpha = _make_run(out, "Alpha (1)", 1)
    beta = _make_run(out, "Beta (2)", 2)
    assert resolve_run_files([str(out), "Alpha (1)"], out) == [alpha, beta]
    assert resolve_run_files([], out, all_maps=True) == [alpha, beta]


def test_resolve_run_files_refuses_missing_or_empty_targets(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(SystemExit):
        _ = resolve_run_files([], out)
    with pytest.raises(SystemExit):
        _ = resolve_run_files(["No Such Map (9)"], out)
    with pytest.raises(SystemExit):
        _ = resolve_run_files([str(out)], out)


def test_regenerate_maps_forwards_options_from_run_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    first = _make_run(out, "Alpha (1)", 1)
    second = _make_run(out, "Beta (2)", 2)
    seen: list[GenerateOptions] = []

    def fake_generate(_install: VcmiInstall, _settings: Settings, opts: GenerateOptions) -> Path:
        seen.append(opts)
        return out / f"done-{opts.seed}"

    monkeypatch.setattr(regen_mod, "generate", fake_generate)
    install = VcmiInstall(tmp_path / "vcmi", tmp_path / "vcmi" / "Data", ())
    settings = Settings({}, "linux", tmp_path)
    written = regenerate_maps(install, settings, [first, second], jobs=1)
    assert written == [out / "done-1", out / "done-2"]
    assert seen == [_opts(1), _opts(2)]
