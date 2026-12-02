"""The binding: kept maps written out as a VCMI map mod folder."""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vcmi_mapgen.cli.pack.lineup import SIZE_LETTERS
from vcmi_mapgen.cli.pack.select import SlotRecord
from vcmi_mapgen.cli.provenance import PROJECT_LINK
from vcmi_mapgen.core.model import JsonValue

MOD_NAME = "Mapgen Map Pack"
MAP_FOLDER = Path("content") / "maps" / "Mapgen"
LICENSE_NAME = "MIT"
LICENSE_URL = "https://opensource.org/license/mit"
LICENSE_FILE = "LICENSE"
ENGINE_FLOOR = "1.7.0"
VERSION_PATTERN = re.compile(r"\d+(?:\.\d+)+")


@dataclass(frozen=True, slots=True)
class Credits:
    """Who made the pack: the generator's version line, the author the mod names and the text
    of the license the maps ship under."""

    generator: str
    author: str
    license_text: str


def version_of(generator: str) -> str:
    """The version number alone out of ``vcmi-mapgen 0.1.0 (06f8bc1)``, ``0.0.0`` when none."""
    found = VERSION_PATTERN.search(generator)
    return found.group(0) if found else "0.0.0"


def _kept(records: Sequence[SlotRecord]) -> list[SlotRecord]:
    return [r for r in records if r.kept_seed is not None]


def _description(count: int, skipped: Sequence[str]) -> str:
    text = (
        f"{count} generated maps made by vcmi-mapgen. Each passed a fairness reading, a "
        + "two-week mine check and a 28-day AI game."
    )
    if skipped:
        text = (
            f"{count} generated maps made by vcmi-mapgen. Each passed a fairness reading and "
            + f"a two-week mine check. The {', '.join(skipped)} check was skipped."
        )
    return text


def _sheet(
    kept: Sequence[SlotRecord], credits: Credits, skipped: Sequence[str]
) -> dict[str, JsonValue]:
    version = version_of(credits.generator)
    return {
        "name": MOD_NAME,
        "description": _description(len(kept), skipped),
        "author": credits.author,
        "contact": PROJECT_LINK,
        "modType": "Maps",
        "version": version,
        "licenseName": LICENSE_NAME,
        "licenseURL": LICENSE_URL,
        "compatibility": {"min": ENGINE_FLOOR},
        "changelog": {version: ["First release."]},
    }


def _entry(record: SlotRecord, generator: str) -> dict[str, JsonValue]:
    slot, recipe = record.slot, record.slot.recipe
    winner = next(a for a in record.attempts if a.seed == record.kept_seed)
    verdicts: list[JsonValue] = [
        {"judge": v.judge, "passed": v.passed, "facts": dict(v.facts)} for v in winner.verdicts
    ]
    return {
        "title": slot.title,
        "file": (MAP_FOLDER / f"{slot.stem}.vmap").as_posix(),
        "size": recipe.size,
        "players": recipe.players,
        "water_mode": recipe.water_mode,
        "subterrain": recipe.subterrain,
        "seed": record.kept_seed,
        "generator": generator,
        "verdicts": verdicts,
    }


def _readme(kept: Sequence[SlotRecord], generator: str, skipped: Sequence[str]) -> str:
    counts = {size: 0 for size in SIZE_LETTERS}
    for record in kept:
        counts[record.slot.recipe.size] += 1
    rows = [
        f"| {SIZE_LETTERS[size]} | {size}x{size} | {count} |"
        for size, count in counts.items()
        if count
    ]
    table = "\n".join(["| Size | Tiles | Maps |", "| --- | --- | --- |", *rows])
    checked = "a fairness reading, a two-week mine check and a 28-day AI game"
    if skipped:
        checked = (
            f"a fairness reading and a two-week mine check, without the {', '.join(skipped)} check"
        )
    return f"""# {MOD_NAME}

{len(kept)} maps for VCMI, made by [vcmi-mapgen]({PROJECT_LINK}) with {generator}.
Every map is free for all. Each one passed {checked}.

The maps and the generator are under the {LICENSE_NAME} License ({LICENSE_URL}).
The file `{LICENSE_FILE}` holds the text.

## Maps

{table}

## Rebuild a map

Each map's description names the generator version and a `Replay:` line.
Check out the project at that version.
Run `uv run python -m vcmi_mapgen.cli` with the `Replay:` line to write the same map.
The file `maps.json` lists the seed and the checks of every map.
"""


def write_mod(
    folder: Path,
    work: Path,
    records: Sequence[SlotRecord],
    credits: Credits,
    skipped: Sequence[str],
) -> Path:
    """Empty ``folder`` and write the mod into it: ``mod.json``, each kept map copied from its
    slot's folder under ``work``, ``maps.json``, ``README.md`` and the license text."""
    if folder.exists():
        shutil.rmtree(folder)
    maps = folder / MAP_FOLDER
    maps.mkdir(parents=True)
    kept = _kept(records)
    for record in kept:
        _ = shutil.copy2(work / record.slot.stem / record.vmap, maps / f"{record.slot.stem}.vmap")
    generator = credits.generator
    sheet = _sheet(kept, credits, skipped)
    _ = (folder / "mod.json").write_text(json.dumps(sheet, indent=2) + "\n", encoding="utf-8")
    listing: dict[str, JsonValue] = {
        "maps": [_entry(r, generator) for r in kept],
        "skipped_checks": list(skipped),
    }
    _ = (folder / "maps.json").write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
    _ = (folder / "README.md").write_text(_readme(kept, generator, skipped), encoding="utf-8")
    _ = (folder / LICENSE_FILE).write_text(credits.license_text, encoding="utf-8")
    return folder
