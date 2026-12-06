"""Tests for vcmi.export: a MapState becomes an editor-shaped .vmap."""

import json
import zipfile
from pathlib import Path

import pytest

from vcmi_mapgen.conftest import corpus_tiler, find_install
from vcmi_mapgen.core.model import Identity, JsonValue, MapState, PlacedObject, Town, TownPay
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.content.mods_test import LAIR, fair_content
from vcmi_mapgen.vcmi.export import NO_PROVENANCE, Provenance, build_document
from vcmi_mapgen.vcmi.formats import json_value as jv
from vcmi_mapgen.vcmi.formats import vmap as VM
from vcmi_mapgen.vcmi.install import VcmiInstall
from vcmi_mapgen.vcmi.options import TOWN_OPTIONS
from vcmi_mapgen.vcmi.players import apply_playability

INSTALL = find_install()
needs_vcmi = pytest.mark.skipif(
    INSTALL is None or not any((INSTALL.home / "Maps" / "RandomMaps").glob("*.vmap")),
    reason="VCMI template .vmap not available",
)


def _town(ident: Identity, x: int, y: int) -> PlacedObject:
    return PlacedObject.at(ident, (x, y), purpose="TOWN")


def _load(z: zipfile.ZipFile, name: str) -> JsonValue:
    return jv.loads(z.read(name).decode())


def _objects(p: str) -> list[dict[str, JsonValue]]:
    return [jv.as_object(o) for o in jv.as_list(_load(zipfile.ZipFile(p), "objects.json"))]


def _template_mask(vo: dict[str, JsonValue]) -> list[str]:
    return jv.str_list(jv.as_object(vo["template"]).get("mask"))


def _players(h: dict[str, JsonValue]) -> dict[str, dict[str, JsonValue]]:
    return {pid: pl for pid, pl in jv.as_object(h.get("players")).items() if isinstance(pl, dict)}


def _write(state: MapState, path: Path) -> str:
    return VM.write(build_document(state, "test", INSTALL, corpus_tiler()), str(path))


@needs_vcmi
def test_vmap_export_roundtrip(tmp_path: Path) -> None:
    """build_document writes an editor-shaped .vmap: reads back, visitables carry
    visitableFrom, and a playable slot is wired to the town."""
    grid = [[2] * 16 for _ in range(16)]
    terrain = [[Terrain(t) for t in row] for row in grid]
    town = ON.gameplay_pool("grass", "TOWN")[0]
    objs = [_town(town, 8, 8)]
    state = MapState(size=max(len(terrain), len(terrain[0])), terrain={0: terrain}, objs=objs)
    p = _write(state, tmp_path / "test_pp_export.vmap")
    z = zipfile.ZipFile(p)
    surf = jv.as_list(_load(z, "surface_terrain.json"))
    vobjs = _objects(p)
    header = jv.as_object(_load(z, "header.json"))
    assert len(surf) == 16 and len(vobjs) == 1
    assert jv.as_object(vobjs[0]["template"]).get("visitableFrom"), "town must carry visitableFrom"
    # VCMI's mask parser only knows ' 0VBHAT' — our internal 'X' (entrance cell) must be
    # exported as 'A' or the object is silently unvisitable in-game (found in playtest:
    # "ERROR Unrecognized char X in template mask", mines could not be flagged)
    for vo in vobjs:
        for row in _template_mask(vo):
            assert set(row) <= set(" 0VBHAT"), f"invalid VCMI mask row {row!r}"
    assert any("A" in row for row in _template_mask(vobjs[0])), (
        "the town's entrance cell must survive as a VCMI-visitable 'A'"
    )
    wired = [pl for pl in _players(header).values() if pl.get("mainTown")]
    assert wired, "a player slot must be wired to the town"


@needs_vcmi
def test_the_grail_is_written_as_its_tile_with_no_radius(tmp_path: Path) -> None:
    terrain = [[Terrain(2)] * 16 for _ in range(16)]
    grail = PlacedObject.at(ON.identity_of("avzgrail"), (5, 9), purpose="SPECIAL")
    state = MapState(size=16, terrain={0: terrain}, objs=[grail])
    (written,) = _objects(_write(state, tmp_path / "grail.vmap"))
    assert (written["type"], written["x"], written["y"]) == ("grail", 5, 9)
    assert "options" not in written


@pytest.mark.skipif(INSTALL is None, reason="VCMI install not available")
@pytest.mark.parametrize("kind", ["avcgar20", "avcvgr"])
def test_a_garrison_can_be_attacked_from_either_side(kind: str) -> None:
    terrain = [[Terrain.GRASS] * 8 for _ in range(8)]
    garrison = PlacedObject.at(ON.identity_of(kind), (4, 4), purpose="SPECIAL")
    doc = build_document(
        MapState(size=8, terrain={0: terrain}, objs=[garrison]), "t", None, corpus_tiler()
    )
    (placed,) = doc.objects
    assert placed.visitable_from == ["+++", "+-+", "+++"]


def test_a_placed_mod_object_makes_the_map_require_its_mod() -> None:
    mods = fair_content()
    terrain = [[Terrain.SAND] * 8 for _ in range(8)]
    lair = PlacedObject.at(mods.objects[LAIR].identity, (4, 4), purpose="BANK")
    town = _town(ON.gameplay_pool("sand", "TOWN")[0], 6, 6)
    with_lair = MapState(size=8, terrain={0: terrain}, objs=[lair, town])
    doc = build_document(with_lair, "test", None, corpus_tiler(), mods)
    assert [jv.as_object(m)["modId"] for m in jv.as_list(doc.extra["mods"])] == ["fair"]
    placed = next(o for o in doc.objects if o.animation == LAIR)
    assert (placed.type, placed.subtype, placed.mask) == ("creatureBank", "lair", ["VV", "BA"])
    without = MapState(size=8, terrain={0: terrain}, objs=[town])
    assert "mods" not in build_document(without, "test", None, corpus_tiler(), mods).extra


def _install_with_rmg_colours(home: Path, colours: list[str]) -> VcmiInstall:
    header = dict(VM.header_template())
    full = jv.as_object(header["players"])
    header["players"] = {c: full[c] for c in colours}
    rmg = home / "Maps" / "RandomMaps"
    rmg.mkdir(parents=True)
    with zipfile.ZipFile(rmg / "five.vmap", "w") as z:
        z.writestr("header.json", json.dumps(header))
    return VcmiInstall(home=home, data_dir=home, config_dirs=())


def test_six_players_keep_six_slots_when_the_installed_header_has_five(tmp_path: Path) -> None:
    install = _install_with_rmg_colours(tmp_path, ["blue", "green", "orange", "red", "tan"])
    terrain = [[Terrain.GRASS] * 64 for _ in range(64)]
    town = ON.gameplay_pool("grass", "TOWN")[0]
    towns = [_town(town, 5 + 9 * i, 8) for i in range(6)]
    state = MapState(size=64, terrain={0: terrain}, objs=towns, player_towns=towns)
    doc = build_document(state, "test", install, corpus_tiler())
    apply_playability(doc, towns, [0, 0, 1, 1, 2, 2])
    playable = [p for p in doc.players if p.can_play == "PlayerOrAI"]
    assert [p.id for p in playable] == ["red", "blue", "tan", "green", "orange", "purple"]
    assert len(doc.teams or []) == 3
    description = jv.str_list(jv.as_object(doc.extra["description"]).get("exactStrings"))
    assert description == ["Generated map, 64x64, 6 players."]


def _description_of(provenance: Provenance) -> list[str]:
    terrain = [[Terrain.GRASS] * 8 for _ in range(8)]
    state = MapState(size=8, terrain={0: terrain}, objs=[])
    doc = build_document(state, "test", None, corpus_tiler(), provenance=provenance)
    strings = jv.str_list(jv.as_object(doc.extra["description"]).get("exactStrings"))
    return strings[0].split("\n")


def test_the_description_holds_the_generator_the_link_and_the_replay() -> None:
    full = Provenance("vcmi-mapgen 0.1.0 (abc1234)", "https://example.org/p", "generate --seed 7")
    assert _description_of(full) == [
        "Generated map, 8x8, 0 players.",
        "Made by vcmi-mapgen 0.1.0 (abc1234), https://example.org/p",
        "Replay: generate --seed 7",
    ]


def _paid_description(*pays: tuple[TownPay, ...]) -> list[str]:
    terrain = [[Terrain.GRASS] * 8 for _ in range(8)]
    ident = ON.gameplay_pool("grass", "TOWN")[0]
    towns = [_town(ident, 2 + 3 * i, 4) for i in range(len(pays))]
    for town, pay in zip(towns, pays, strict=True):
        town.payload = Town(pay)
    state = MapState(size=8, terrain={0: terrain}, objs=towns, player_towns=towns)
    doc = build_document(state, "test", None, corpus_tiler())
    strings = jv.str_list(jv.as_object(doc.extra["description"]).get("exactStrings"))
    return strings[0].split("\n")[1:]


def test_a_paid_home_town_is_named_in_the_description_with_its_days_and_why() -> None:
    both = (TownPay(8, (("gold", 9),), (1, 1, 1), (1, 2, 3)), TownPay(15, (("gold", 9),)))
    only = (TownPay(8, (), (1, 1, 1), (1, 2, 3)), TownPay(29, (), (1, 1, 1)))
    hall = (TownPay(8, (), (), (), (0, 11, 12, 14, 15, 16)),)
    assert _paid_description((), both, only, hall) == [
        "Blue's home town is paid resources and creatures on days 8 and 15, for fewer mines and"
        + " a smaller army in reach than the richest player.",
        "Tan's home town is paid creatures on days 8 and 29, for a smaller army in reach than"
        + " the richest player.",
        "Green's home town is paid resources on day 8, for fewer mines in reach than the richest"
        + " player.",
    ]


def test_a_map_with_no_paid_seat_keeps_its_description() -> None:
    assert _paid_description((), ()) == []


def test_the_description_without_provenance_is_the_first_line_only() -> None:
    assert _description_of(NO_PROVENANCE) == ["Generated map, 8x8, 0 players."]


def test_the_description_drops_the_empty_provenance_parts() -> None:
    assert _description_of(Provenance(generator="g"))[1:] == ["Made by g"]
    assert _description_of(Provenance(link="l"))[1:] == ["l"]


def test_the_header_forbids_no_artifact_and_no_spell() -> None:
    """Defect caught: the header kept the engine from rolling the artifacts and spells of
    flight."""
    terrain = [[Terrain.GRASS] * 8 for _ in range(8)]
    state = MapState(
        size=8, terrain={0: terrain}, objs=[_town(ON.gameplay_pool("grass", "TOWN")[0], 4, 4)]
    )
    extra = build_document(state, "test", None, corpus_tiler()).extra
    assert "allowedArtifacts" not in extra
    assert "allowedSpells" not in extra


def test_a_guild_may_roll_fly_and_dimension_door() -> None:
    spells = TOWN_OPTIONS["possibleSpells"]
    assert isinstance(spells, list)
    assert {"core:fly", "core:dimensionDoor", "core:townPortal"} <= set(spells)
