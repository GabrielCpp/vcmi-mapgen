"""MapState to VmapDocument: the one translation from a finished map to a writable .vmap."""

from __future__ import annotations

from dataclasses import dataclass

from vcmi_mapgen.core.model import Identity, JsonValue, MapState, PlacedObject, Town
from vcmi_mapgen.vcmi.catalog import objects as OB
from vcmi_mapgen.vcmi.catalog.tables import FORBIDDEN_ARTIFACTS, FORBIDDEN_SPELLS
from vcmi_mapgen.vcmi.content.mods import NO_MODS, ModContent
from vcmi_mapgen.vcmi.footprint import mask_rows
from vcmi_mapgen.vcmi.formats import json_value as jv
from vcmi_mapgen.vcmi.formats import vmap as VM
from vcmi_mapgen.vcmi.install import VcmiInstall
from vcmi_mapgen.vcmi.options import options_of, raw_text
from vcmi_mapgen.vcmi.players import main_town
from vcmi_mapgen.vcmi.tiles import TilerTables, tile_strings

ALL_SIDES: tuple[str, ...] = ("+++", "+-+", "+++")


@dataclass(frozen=True, slots=True)
class Provenance:
    """Who made a map and how to rebuild it: the generator and its version, the project
    link and the ``generate`` arguments that replay the map. An empty field is left out of
    the description."""

    generator: str = ""
    link: str = ""
    replay: str = ""


NO_PROVENANCE = Provenance()


def _default_header(install: VcmiInstall | None) -> dict[str, JsonValue]:
    """A real RMG-produced .vmap header if a local VCMI install has one (richer fidelity
    -- rumors, difficulty, description, ... -- preserved via VmapDocument.extra), else
    the static template. The header always lists all 8 player colours: an RMG map made
    for fewer players gets the template's closed slot for each colour it lacks."""
    rmg = list((install.home / "Maps" / "RandomMaps").glob("*.vmap")) if install else []
    template = VM.header_template()
    if not rmg:
        return template
    header = dict(VM.read_header(str(rmg[0])))
    header["players"] = {
        **jv.as_object(template.get("players")),
        **jv.as_object(header.get("players")),
    }
    return header


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _pay_lines(state: MapState) -> list[str]:
    """One line per seat whose home town holds a pay: the days it is paid and why."""
    lines: list[str] = []
    for seat, home in enumerate(state.player_towns):
        if not isinstance(home.payload, Town) or not home.payload.pay:
            continue
        pays = home.payload.pay
        rich = any(p.resources for p in pays)
        armed = any(p.creatures for p in pays)
        paid = [w for w, held in (("resources", rich), ("creatures", armed)) if held]
        why = [w for w, held in (("fewer mines", rich), ("a smaller army", armed)) if held]
        unit = "days" if len(pays) > 1 else "day"
        lines.append(
            f"{VM.PLAYER_COLOURS[seat].capitalize()}'s home town is paid {_listed(paid)} on {unit}"
            + f" {_listed([str(p.day) for p in pays])}, for {_listed(why)} in reach than the"
            + " richest player."
        )
    return lines


def _description(
    doc: VM.VmapDocument, players: int, provenance: Provenance, state: MapState
) -> dict[str, JsonValue]:
    levels = ", two levels" if doc.two_level else ""
    lines = [f"Generated map, {doc.width}x{doc.height}{levels}, {players} players."]
    made = ", ".join(
        part
        for part in (
            f"Made by {provenance.generator}" if provenance.generator else "",
            provenance.link,
        )
        if part
    )
    if made:
        lines.append(made)
    if provenance.replay:
        lines.append(f"Replay: {provenance.replay}")
    return raw_text("\n".join([*lines, *_pay_lines(state)]))


def _identity(mods: ModContent, kind: str) -> Identity:
    entry = mods.object(kind)
    return OB.identity_of(kind) if entry is None else entry.identity


def _shape(
    mods: ModContent, o: PlacedObject, ident: Identity
) -> tuple[list[str], list[str] | None]:
    entry = mods.object(o.kind)
    if entry is not None and entry.visitable_from is not None:
        return list(entry.mask), list(entry.visitable_from)
    if entry is not None:
        return list(entry.mask), VM.visitable_from(mask_rows(o.footprint))
    if ident.type == "borderGate":
        return VM.export_mask(o), list(ALL_SIDES)
    return VM.export_mask(o), VM.visitable_from(OB.vmap_mask_of(o.kind) or mask_rows(o.footprint))


def _objects(real: list[tuple[PlacedObject, Identity]], mods: ModContent) -> list[VM.VmapObject]:
    objects: list[VM.VmapObject] = []
    for o, ident in real:
        mask, vf = _shape(mods, o, ident)
        objects.append(
            VM.VmapObject(
                instance_name="",
                type=ident.type or "",
                subtype=ident.subtype,
                level=o.level,
                x=o.x,
                y=o.y,
                animation=o.kind,
                mask=mask,
                visitable_from=vf,
                options=options_of(o.payload),
            )
        )
    for n, vo in enumerate(objects, 1):
        vo.instance_name = f"{vo.type}_{n}"
    return objects


def _forbidden(names: frozenset[str]) -> JsonValue:
    return {"allOf": [], "anyOf": [], "noneOf": ["core:" + n for n in sorted(names)]}


def build_document(  # noqa: PLR0913, PLR0917
    state: MapState,
    name: str,
    install: VcmiInstall | None,
    tables: TilerTables,
    mods: ModContent = NO_MODS,
    provenance: Provenance = NO_PROVENANCE,
) -> VM.VmapDocument:
    """A finished MapState -> a full, writable VmapDocument: tiles each level's terrain
    and roads with ``tables``, derives each object's VCMI
    type and subtype from its kind, turns its payload into VCMI options, builds its
    VCMI-charset mask/visitableFrom (a borderGate opens from every side), resolves
    `options["sameAsTown"]` markers
    ([x, y, l]) to the real town's instanceName, and gives every player slot a
    starting town in reading order (surface first) so the map opens playable even
    before `players.apply_playability` runs its own, player-order-aware wiring. An object
    from one of ``mods`` keeps its mod's mask, and the header then lists every mod the
    map's objects come from.

    This computes straight from MapState -- no intermediate faithful-shaped dict:
    that shape existed for the (now-retired) identity-rebuild engine's corpus
    comparisons, which this export never needed (see vcmi_mapgen/AGENTS.md)."""
    terrain = [
        tile_strings(state.terrain[lvl], tables, state.roads.get(lvl, {}))
        for lvl in sorted(state.terrain)
    ]
    height, width = len(terrain[0]), len(terrain[0][0]) if terrain[0] else 0

    typed = [(o, _identity(mods, o.kind)) for o in state.objs]
    real = [(o, ident) for o, ident in typed if ident.type]
    real_objs = [o for o, _ident in real]
    objects = _objects(real, mods)

    # dwelling->town faction links: the generator marks `sameAsTown` with the town's
    # [x, y, l] (instance names are minted only here, above); VCMI wants the town's
    # instanceName. A marker whose town vanished is dropped (dwelling stays any-faction).
    town_names: dict[tuple[JsonValue, ...], str] = {
        (vo.x, vo.y, vo.level): vo.instance_name
        for vo in objects
        if vo.type in ("town", "randomTown")
    }
    for vo in objects:
        opts = vo.options
        tag = opts.get("sameAsTown") if opts else None
        if opts is not None and isinstance(tag, list):
            town_name = town_names.get(tuple(tag))
            if town_name:
                opts["sameAsTown"] = town_name
            else:
                del opts["sameAsTown"]
                if not opts:
                    vo.options = None

    doc = VM.VmapDocument(
        name=name,
        width=width,
        height=height,
        two_level=len(terrain) > 1,
        terrain=terrain,
        objects=objects,
        **VM.header_fields(_default_header(install)),
    )
    # VCMI's player order, whatever the header source's own key order (see AGENTS.md's
    # determinism rule).
    doc.players.sort(key=lambda p: VM.PLAYER_COLOURS.index(p.id))
    required = mods.requirement(o.kind for o in real_objs)
    if required:
        doc.extra["mods"] = required
    doc.extra["allowedArtifacts"] = _forbidden(FORBIDDEN_ARTIFACTS)
    doc.extra["allowedSpells"] = _forbidden(FORBIDDEN_SPELLS)

    # Wire each player slot to its own starting town, surface towns first, then the
    # FIRST town encountered in state.objs put first (a stand-in "main town" when
    # `players.apply_playability` doesn't run below, i.e. a neutral map with no
    # `player_towns`).
    town_objs = [o for o in real_objs if o.purpose == "TOWN"]
    main = town_objs[0] if town_objs else None
    town_objs.sort(key=lambda o: (o.level, o.y, o.x))
    if main is not None:
        town_objs.sort(key=lambda o: o is not main)
    for i, pl in enumerate(doc.players):
        if i < len(town_objs):
            t = town_objs[i]
            pl.main_town = main_town(t)
            pl.can_play = "PlayerOrAI"
        else:
            pl.main_town = None
            pl.can_play = "false"
    wired = sum(pl.can_play != "false" for pl in doc.players)
    doc.extra["description"] = _description(
        doc, len(state.player_towns) or wired, provenance, state
    )
    return doc
