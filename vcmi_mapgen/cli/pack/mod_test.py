from pathlib import Path

from vcmi_mapgen.cli.pack.judge import Verdict
from vcmi_mapgen.cli.pack.lineup import Recipe, Slot
from vcmi_mapgen.cli.pack.mod import Credits, version_of, write_mod
from vcmi_mapgen.cli.pack.select import Attempt, SlotRecord
from vcmi_mapgen.cli.provenance import PROJECT_LINK
from vcmi_mapgen.core.model import JsonValue
from vcmi_mapgen.vcmi.formats import json_value as jv

GENERATOR = "vcmi-mapgen 0.1.0 (06f8bc1)"
CREDITS = Credits(GENERATOR, "someone", "the license text")


def kept(work: Path, index: int, seed: int) -> SlotRecord:
    slot = Slot(index, Recipe(36, 2, "none", index == 1))
    folder = work / slot.stem / f"s{seed}"
    folder.mkdir(parents=True)
    _ = (folder / f"{slot.stem}.vmap").write_text(f"map {index}")
    verdicts = (Verdict("reading", True, {"fair_share": 0.7}),)
    return SlotRecord(slot, (Attempt(seed, verdicts),), seed, f"s{seed}/{slot.stem}.vmap")


def test_the_mod_holds_the_sheet_the_maps_and_the_listing(tmp_path: Path) -> None:
    work = tmp_path / "work"
    records = [kept(work, 0, 1), kept(work, 1, 1002)]
    folder = write_mod(tmp_path / "mod", work, records, CREDITS, ["play"])
    sheet = jv.as_object(jv.loads((folder / "mod.json").read_text()))
    assert sheet["modType"] == "Maps"
    assert sheet["version"] == "0.1.0"
    assert sheet["contact"] == PROJECT_LINK
    assert sheet["licenseName"] == "MIT"
    assert sheet["licenseURL"] == "https://opensource.org/license/mit"
    assert sheet["author"] == "someone"
    assert "play" in jv.as_str(sheet["description"])
    maps = folder / "content" / "maps" / "Mapgen"
    assert sorted(p.name for p in maps.iterdir()) == ["mapgen_s_01.vmap", "mapgen_s_02.vmap"]
    assert (maps / "mapgen_s_02.vmap").read_text() == "map 1"
    listing = jv.as_object(jv.loads((folder / "maps.json").read_text()))
    entries = [jv.as_object(m) for m in jv.as_list(listing["maps"])]
    assert [m["seed"] for m in entries] == [1, 1002]
    assert entries[0]["title"] == "Mapgen S 01"
    first: JsonValue = jv.as_list(entries[0]["verdicts"])[0]
    assert jv.as_object(first)["facts"] == {"fair_share": 0.7}
    assert listing["skipped_checks"] == ["play"]
    assert "MIT License" in (folder / "README.md").read_text()
    assert (folder / "LICENSE").read_text() == "the license text"


def test_an_empty_slot_ships_no_map_and_a_second_write_replaces_the_folder(tmp_path: Path) -> None:
    work = tmp_path / "work"
    empty = SlotRecord(Slot(2, Recipe(36, 2, "none", False)), (), None, "")
    first = write_mod(tmp_path / "mod", work, [kept(work, 0, 1), empty], CREDITS, [])
    _ = (first / "stale.txt").write_text("old")
    again = write_mod(tmp_path / "mod", work, [empty], CREDITS, [])
    assert not (again / "stale.txt").exists()
    assert list((again / "content" / "maps" / "Mapgen").iterdir()) == []


def test_the_version_is_the_number_alone() -> None:
    assert version_of(GENERATOR) == "0.1.0"
