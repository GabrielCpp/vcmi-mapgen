"""The project link and the generator version a map's description names."""

from __future__ import annotations

import importlib.metadata
import subprocess
import tomllib
from pathlib import Path
from typing import cast

from vcmi_mapgen.core.model import JsonValue
from vcmi_mapgen.vcmi.formats import json_value as jv

PROJECT_LINK = "https://github.com/GabrielCpp/vcmi-mapgen"
GIT_TIMEOUT = 5


def _short_commit(root: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def generator_version(root: Path) -> str:
    """``vcmi-mapgen <version> (<short commit>)`` from ``root``'s ``pyproject.toml`` and
    git, without the commit when git gives none."""
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        with pyproject.open("rb") as handle:
            data = jv.as_object(cast("JsonValue", tomllib.load(handle)))
        version = jv.as_str(jv.as_object(data.get("project")).get("version"))
    else:
        version = importlib.metadata.version("vcmi-mapgen")
    commit = _short_commit(root)
    text = f"vcmi-mapgen {version}"
    return f"{text} ({commit})" if commit else text
