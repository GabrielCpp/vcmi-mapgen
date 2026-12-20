from __future__ import annotations

from pathlib import Path

import pytest

from vcmi_mapgen.cli import settings as settings_mod
from vcmi_mapgen.cli.settings import Settings


def test_settings_default_out_dir_uses_root(tmp_path: Path) -> None:
    assert Settings({}, "linux", tmp_path).out_dir == tmp_path / "out"


def test_pp_dir_and_pockets_prefer_local_and_fall_back_to_bundled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    bundled = tmp_path / "bundled"
    (bundled / "pp").mkdir(parents=True)
    _ = (bundled / "pockets.txt").write_text("nook\n")
    monkeypatch.setattr(settings_mod, "_bundled_data_dir", lambda: bundled)

    s = Settings({}, "linux", root)
    assert s.pp_dir == bundled / "pp"
    assert s.pockets_file == bundled / "pockets.txt"

    (root / "data" / "pp").mkdir(parents=True)
    _ = (root / "data" / "pockets.txt").write_text("local\n")
    assert s.pp_dir == root / "data" / "pp"
    assert s.pockets_file == root / "data" / "pockets.txt"


def test_from_env_uses_cwd_out_outside_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings_mod, "project_root", lambda: tmp_path / "site-packages")
    s = Settings.from_env({}, "linux")
    assert s.out_dir == Path.cwd() / "out"
