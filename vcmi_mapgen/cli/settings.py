from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from vcmi_mapgen.vcmi.install import InstallNotFoundError, VcmiInstall, find_install


def project_root() -> Path:
    """The checkout directory that holds the ``vcmi_mapgen`` package."""
    return Path(__file__).resolve().parent.parent.parent


def _bundled_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "_data"


def _is_checkout(root: Path) -> bool:
    return (root / "pyproject.toml").is_file() and (root / "vcmi_mapgen").is_dir()


@dataclass(frozen=True, slots=True)
class Settings:
    """The environment facts one run reads: the process environment, the platform, and the
    checkout root every cache, corpus and output directory hangs off."""

    env: Mapping[str, str]
    platform: str
    root: Path
    out: Path | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str], platform: str) -> Settings:
        root = project_root()
        out = root / "out" if _is_checkout(root) else Path.cwd() / "out"
        return cls(dict(environ), platform, root, out)

    @property
    def pp_dir(self) -> Path:
        """The mined corpus statistics, ``data/pp/``."""
        local = self.root / "data" / "pp"
        if local.is_dir():
            return local
        bundled = _bundled_data_dir() / "pp"
        if bundled.is_dir():
            return bundled
        return local

    @property
    def pockets_file(self) -> Path:
        local = self.root / "data" / "pockets.txt"
        if local.is_file():
            return local
        bundled = _bundled_data_dir() / "pockets.txt"
        if bundled.is_file():
            return bundled
        return local

    @property
    def maps_dir(self) -> Path:
        """The corpus maps as ``.vmap``, ``data/corpus/vmap/``."""
        return self.root / "data" / "corpus" / "vmap"

    @property
    def h3m_dir(self) -> Path:
        """The corpus maps as ``.h3m``, ``data/corpus/h3m/``."""
        return self.root / "data" / "corpus" / "h3m"

    @property
    def out_dir(self) -> Path:
        """Every rendered or generated file, ``out/``."""
        return self.out if self.out is not None else self.root / "out"

    def install(self) -> VcmiInstall:
        return find_install(self.env, self.platform)


def load_settings() -> Settings:
    return Settings.from_env(os.environ, sys.platform)


def open_install(settings: Settings) -> VcmiInstall:
    try:
        return settings.install()
    except InstallNotFoundError as e:
        raise SystemExit(str(e)) from None
