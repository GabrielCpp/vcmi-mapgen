from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from vcmi_mapgen.cli.decisions import write_decisions
from vcmi_mapgen.cli.naming import map_title
from vcmi_mapgen.cli.provenance import PROJECT_LINK, generator_version
from vcmi_mapgen.cli.settings import Settings
from vcmi_mapgen.cli.steps import (
    DEFAULT_FRONT,
    DEFAULT_VEGETATION,
    DEFAULT_WATER,
    StepConfig,
    build_steps,
)
from vcmi_mapgen.core.grid.pockets import Pockets
from vcmi_mapgen.core.model import JsonValue, MapState, Zone
from vcmi_mapgen.core.pipeline import Pipeline
from vcmi_mapgen.core.steps.doors.result import DoorGuard, DoorGuards
from vcmi_mapgen.core.steps.gameplay.result import GameplayResult, TownsIndex
from vcmi_mapgen.core.steps.loot.result import LootResult
from vcmi_mapgen.core.steps.portal.result import PortalResult
from vcmi_mapgen.core.steps.terrain_gen.result import PlaceMap, PlannedDoor, Segmentation
from vcmi_mapgen.core.steps.vegetation.result import VegetationResult
from vcmi_mapgen.corpus.priors import load_priors
from vcmi_mapgen.corpus.tiler import load_tiler
from vcmi_mapgen.renderers import PngRenderer, VmapRenderer
from vcmi_mapgen.renderers.overlays import (
    BlockingOverlay,
    GridOverlay,
    GuardOverlay,
    MapOverlay,
    PassageOverlay,
    PocketOverlay,
    TileTypeOverlay,
    ZoneOverlay,
)
from vcmi_mapgen.renderers.territories import render_territories
from vcmi_mapgen.vcmi.catalog.adapter import VcmiCatalog
from vcmi_mapgen.vcmi.content.enabled import (
    BASE_CONTENT,
    ContentConflictError,
    ContentSetting,
    UnknownModError,
    enable,
)
from vcmi_mapgen.vcmi.content.manifest import read_manifests
from vcmi_mapgen.vcmi.content.mods import load_mods
from vcmi_mapgen.vcmi.content.sprites import SpriteSource
from vcmi_mapgen.vcmi.export import Provenance
from vcmi_mapgen.vcmi.formats import json_value as jv
from vcmi_mapgen.vcmi.formats.lod import lod
from vcmi_mapgen.vcmi.formats.vmap import PLAYER_COLOURS
from vcmi_mapgen.vcmi.install import VcmiInstall
from vcmi_mapgen.vcmi.players import parse_teams

# Every factory takes `pockets` (LootStep's LootResult.pockets) and `zones`
# (TerrainStep's Segmentation.zones) uniformly, even though only a few overlays use
# them -- they're disposable analysis, not a MapState fact
# (see vcmi_mapgen/core/model/AGENTS.md), so it must reach the overlay through its own
# constructor rather than the overlay reading/recomputing them off MapState.
#
# "zone" is fill-only here -- PngRenderer composites overlays in list order, so a
# zone-id label drawn at its normal stack position gets painted over by whatever
# overlay follows it. parse_overlays appends a second, label-only ZoneOverlay last
# whenever "zone" is requested, so the label always survives on top of the stack.


type Zones = Mapping[int, Mapping[int, Zone]]


def _zone(_pockets: Pockets, zones: Zones) -> MapOverlay:
    return ZoneOverlay(zones, labels=False)


def _blocking(_pockets: Pockets, _zones: Zones) -> MapOverlay:
    return BlockingOverlay(tiers=True)


def _passage(_pockets: Pockets, zones: Zones) -> MapOverlay:
    return PassageOverlay(zones)


def _pocket(pockets: Pockets, _zones: Zones) -> MapOverlay:
    return PocketOverlay(pockets)


def _guard(_pockets: Pockets, _zones: Zones) -> MapOverlay:
    return GuardOverlay()


def _grid(_pockets: Pockets, _zones: Zones) -> MapOverlay:
    return GridOverlay()


def _tile_type(_pockets: Pockets, _zones: Zones) -> MapOverlay:
    return TileTypeOverlay()


OVERLAY_FACTORIES: dict[str, Callable[[Pockets, Zones], MapOverlay]] = {
    "zone": _zone,
    "blocking": _blocking,
    "passage": _passage,
    "pocket": _pocket,
    "guard": _guard,
    "tile_type": _tile_type,
    "grid": _grid,
}
DEFAULT_OVERLAYS = "zone,blocking,guard,pocket,grid"
RENDERER_CHOICES = ("png", "vmap")
DEFAULT_RENDERERS = "png,vmap"
INSTALL_FOLDER = "pp-gen"


def parse_overlays(spec: str, pockets: Pockets, zones: Zones) -> list[MapOverlay]:
    spec = spec.strip().lower()
    names = [] if spec in ("", "none") else [s.strip() for s in spec.split(",")]
    unknown = [n for n in names if n not in OVERLAY_FACTORIES]
    if unknown:
        sys.exit(
            f"unknown overlay(s): {', '.join(unknown)} "
            + f"(choices: {', '.join(OVERLAY_FACTORIES)}, or 'none')"
        )
    overlays = [OVERLAY_FACTORIES[n](pockets, zones) for n in names if n != "grid"]
    if "zone" in names:
        overlays.append(ZoneOverlay(zones, fill=False))
    if "grid" in names:
        overlays.append(GridOverlay())
    return overlays


def _parse_renderers(spec: str) -> list[str]:
    names = [s.strip() for s in spec.split(",") if s.strip()]
    unknown = [n for n in names if n not in RENDERER_CHOICES]
    if unknown:
        sys.exit(
            f"unknown renderer(s): {', '.join(unknown)} (choices: {', '.join(RENDERER_CHOICES)})"
        )
    return names


@dataclass(frozen=True, slots=True)
class GenerateOptions:
    seed: int
    size: int
    players: int
    teams: str
    water_mode: str
    subterrain: bool
    overlays: str
    renderers: str
    stop_after: str | None
    vegetation: str
    content: ContentSetting = BASE_CONTENT
    density: float = 1.0
    spread: float = 1.0
    zone_spread: float = 0.0
    name: str | None = None
    install: bool = False
    front: str = DEFAULT_FRONT


@dataclass(frozen=True, slots=True)
class VegetationRenderOptions:
    seeds: Sequence[int]
    size: int
    players: int
    water_mode: str
    subterrain: bool
    overlays: str
    vegetation: str
    content: ContentSetting = BASE_CONTENT


def open_catalog(install: VcmiInstall, setting: ContentSetting) -> VcmiCatalog:
    """The catalog of the content the user enabled. A mod that is not installed, or two
    enabled mods that conflict, stop generation with a message."""
    manifests = read_manifests(install.mods_dir) if setting.mods else {}
    try:
        enabled = enable(setting, manifests)
    except (UnknownModError, ContentConflictError) as e:
        sys.exit(f"content setting refused: {e}")
    return VcmiCatalog(enabled, load_mods(manifests, enabled))


def sprite_source(install: VcmiInstall, catalog: VcmiCatalog) -> SpriteSource:
    """The sprites of the base game, then of each mod the catalog holds."""
    return SpriteSource(lod(install.data_dir), catalog.mods.archives())


def _run_pipeline(
    catalog: VcmiCatalog, settings: Settings, config: StepConfig, stop_after: str | None
) -> Pipeline:
    pipeline = Pipeline(catalog, config.size)
    for point_name, step in build_steps(
        load_priors(settings.pp_dir, settings.pockets_file), config
    ):
        _ = pipeline.add_step(step)
        if point_name == stop_after:
            break
    _ = pipeline.run()
    return pipeline


def render_vegetation(
    install: VcmiInstall, settings: Settings, opts: VegetationRenderOptions
) -> None:
    """Run the pipeline through the vegetation step for each seed and save one PNG of the
    terrain and the vegetation per level to out/render/vegetation/."""
    out = settings.out_dir / "render" / "vegetation"
    os.makedirs(out, exist_ok=True)
    tables = load_tiler(settings.pp_dir)
    catalog = open_catalog(install, opts.content)
    index = sprite_source(install, catalog)
    for seed in opts.seeds:
        config = StepConfig(
            seed,
            opts.size,
            opts.players,
            opts.water_mode,
            opts.subterrain,
            opts.vegetation,
        )
        pipeline = _run_pipeline(catalog, settings, config, "vegetation")
        map_state = pipeline.map_state
        zones = pipeline.ctx.get(Segmentation, Segmentation({}, {})).zones
        renderer = PngRenderer(index, str(out), tables, parse_overlays(opts.overlays, {}, zones))
        print(f"vegetation s{seed} ({opts.vegetation}): {len(map_state.objs)} objects")
        for level in sorted(map_state.terrain):
            suffix = "" if level == 0 else f"_L{level}"
            name = f"veg_s{seed}_{opts.vegetation}{suffix}.png"
            print(f"  {renderer.save(map_state, name, level=level)}")


def file_stem(name: str) -> str:
    """The file name a map title gives, with the characters a file system refuses replaced."""
    stem = re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
    if not stem:
        sys.exit(f"map name {name!r} gives no usable file name")
    return stem


def install_map(vmap: str, install: VcmiInstall) -> Path:
    """Copy a written .vmap into the install's ``Maps/pp-gen`` folder, where VCMI lists it."""
    folder = install.maps_dir / INSTALL_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(vmap, folder / Path(vmap).name))


def title_of(opts: GenerateOptions) -> str:
    return opts.name or map_title(opts.seed, replay_flags(opts))


def fresh_folder(out_dir: Path, name: str) -> Path:
    """The folder ``out_dir/name``, emptied of every file an earlier run left. A name that
    leads outside ``out_dir`` stops generation with a message."""
    folder = out_dir / name
    if folder.resolve().parent != out_dir.resolve():
        sys.exit(f"map folder {name!r} is not directly under {out_dir}")
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    return folder


def run_record(opts: GenerateOptions) -> dict[str, object]:
    """The seed, the size and every generate flag, enough to rebuild the same map."""
    record: dict[str, object] = asdict(opts)
    record["content"] = {
        "mods": sorted(opts.content.mods),
        "banned": sorted(opts.content.banned),
    }
    return record


def replay_flags(opts: GenerateOptions) -> str:
    """The ``generate`` arguments that rebuild the map: the seed, the size and the players,
    then each flag whose value differs from the ``generate`` default."""
    mods = " ".join(sorted(opts.content.mods))
    banned = " ".join(shlex.quote(b) for b in sorted(opts.content.banned))
    flags = (
        (f"--water-mode {opts.water_mode}", opts.water_mode != DEFAULT_WATER),
        ("--subterrain", opts.subterrain),
        (f"--teams {shlex.quote(opts.teams)}", opts.teams != "ffa"),
        (f"--front {opts.front}", opts.front != DEFAULT_FRONT),
        (f"--vegetation {opts.vegetation}", opts.vegetation != DEFAULT_VEGETATION),
        (f"--density {opts.density}", opts.density != 1.0),
        (f"--spread {opts.spread}", opts.spread != 1.0),
        (f"--zone-spread {opts.zone_spread}", opts.zone_spread != 0.0),
        (f"--mods {mods}", bool(mods)),
        (f"--ban {banned}", bool(banned)),
    )
    parts = [f"--seed {opts.seed}", f"--size {opts.size}", f"--players {opts.players}"]
    parts.extend(text for text, changed in flags if changed)
    return f"generate {' '.join(parts)}"


def provenance_of(root: Path, opts: GenerateOptions) -> Provenance:
    """The generator version at ``root``, the project link and the replay flags of ``opts``."""
    return Provenance(generator_version(root), PROJECT_LINK, replay_flags(opts))


def write_run(folder: Path, opts: GenerateOptions) -> Path:
    """Write ``run.json`` into the map's folder and return its path."""
    path = folder / "run.json"
    _ = path.write_text(json.dumps(run_record(opts), indent=2, sort_keys=True) + "\n")
    return path


def _req_int(raw: Mapping[str, JsonValue], key: str, path: Path) -> int:
    value = raw.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        sys.exit(f"invalid run.json at {path}: missing integer {key!r}")
    return value


def read_run(path: Path) -> GenerateOptions:
    """Read a ``run.json`` file back into the ``GenerateOptions`` that rebuild the map."""
    try:
        parsed = jv.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"could not read {path}: {e}")
    raw = jv.opt_object(parsed)
    if raw is None:
        sys.exit(f"invalid run.json at {path}: expected a JSON object")
    content_raw = jv.as_object(raw.get("content"))
    stop_after = raw.get("stop_after")
    name = raw.get("name")
    return GenerateOptions(
        seed=_req_int(raw, "seed", path),
        size=_req_int(raw, "size", path),
        players=_req_int(raw, "players", path),
        teams=jv.as_str(raw.get("teams"), "ffa"),
        water_mode=jv.as_str(raw.get("water_mode"), DEFAULT_WATER),
        subterrain=jv.opt_bool(raw.get("subterrain")) or False,
        overlays=jv.as_str(raw.get("overlays"), DEFAULT_OVERLAYS),
        renderers=jv.as_str(raw.get("renderers"), DEFAULT_RENDERERS),
        stop_after=stop_after if isinstance(stop_after, str) else None,
        vegetation=jv.as_str(raw.get("vegetation"), DEFAULT_VEGETATION),
        content=ContentSetting(
            frozenset(jv.str_list(content_raw.get("mods"))),
            frozenset(jv.str_list(content_raw.get("banned"))),
        ),
        density=jv.as_float(raw.get("density"), 1.0),
        spread=jv.as_float(raw.get("spread"), 1.0),
        zone_spread=jv.as_float(raw.get("zone_spread"), 0.0),
        name=name if isinstance(name, str) else None,
        install=jv.opt_bool(raw.get("install")) or False,
        front=jv.as_str(raw.get("front"), DEFAULT_FRONT),
    )


def topology_record(places: PlaceMap, guards: DoorGuards) -> dict[str, object]:
    """Each level's planned topology: the zone pairs that touch, the territory of each zone,
    the owner of each territory, and each door with its zones, territories, owners, tiles and
    guard. Then the enemy pairs the rival cut left under a week apart."""
    return {
        "levels": {
            str(level): {
                "adjacency": [list(pair) for pair in sorted(lp.adjacency)],
                "territories": {str(z): t for z, t in sorted(lp.territories.zones.items())},
                "owners": list(lp.territories.owners),
                "doors": [_door_record(d, guards.on(level)) for d in lp.territories.doors],
            }
            for level, lp in sorted(places.levels.items())
        },
        "rivals": [
            {"players": list(p.players), "days": p.days, "reason": str(p.reason)}
            for p in guards.short
        ],
    }


def _door_record(door: PlannedDoor, guards: Sequence[DoorGuard]) -> dict[str, object]:
    guard = next((g for g in guards if g.tile in door.tiles), None)
    return {
        "zones": list(door.zones),
        "territories": list(door.territories),
        "owners": list(door.owners),
        "tiles": [list(t) for t in door.tiles],
        "guard": None
        if guard is None
        else {
            "tile": list(guard.tile),
            "level": guard.guard_level,
            "raised": guard.raised,
            "eased": guard.eased,
        },
    }


def write_territories(
    folder: Path, places: PlaceMap, map_state: MapState, underground: bool
) -> str:
    """Write ``territories.png`` for the surface and, when the map has an underground,
    ``territories_underground.png`` into the map's folder, and return their paths, one per line."""
    names = {0: "territories.png", 1: "territories_underground.png"}
    paths: list[Path] = []
    for level, name in names.items():
        lp = places.levels.get(level)
        if lp is None or (level == 1 and not underground):
            continue
        plan = lp.territories
        homes = [(t.x, t.y) for t in map_state.player_towns if t.level == level]
        doors = [tile for door in plan.doors for tile in door.tiles]
        image = render_territories(lp.label, plan.zones, plan.owners, doors, homes)
        path = folder / name
        image.save(path)
        paths.append(path)
    return "\n  ".join(str(p) for p in paths)


def write_topology(folder: Path, places: PlaceMap, guards: DoorGuards) -> Path:
    """Write ``topology.json`` into the map's folder and return its path."""
    path = folder / "topology.json"
    _ = path.write_text(json.dumps(topology_record(places, guards), indent=2) + "\n")
    return path


def generate(install: VcmiInstall, settings: Settings, opts: GenerateOptions) -> Path:
    renderers = _parse_renderers(opts.renderers)
    if opts.install and "vmap" not in renderers:
        sys.exit("--install needs the vmap renderer")
    config = StepConfig(
        opts.seed,
        opts.size,
        opts.players,
        opts.water_mode,
        opts.subterrain,
        opts.vegetation,
        opts.density,
        opts.spread,
        opts.zone_spread,
        tuple(parse_teams(opts.teams, opts.players)),
        opts.front,
    )
    catalog = open_catalog(install, opts.content)
    pipeline = _run_pipeline(catalog, settings, config, opts.stop_after)
    map_state = pipeline.map_state

    for line in (
        *pipeline.ctx.get(VegetationResult, VegetationResult()).log,
        *(r.log if (r := pipeline.ctx.get(GameplayResult)) is not None else ()),
        *pipeline.ctx.get(PortalResult, PortalResult()).log,
    ):
        print(f"  {line}")
    loot_result = pipeline.ctx.get(LootResult, LootResult())

    objs = map_state.objs
    veg_n = sum(1 for o in objs if not o.purpose)
    player_zids = pipeline.ctx.get(TownsIndex, TownsIndex()).player_zids
    print(
        f"generate s{opts.seed} {opts.size}x{opts.size}: "
        + f"{len(objs) - veg_n} gameplay+pickups, {veg_n} vegetation objects, "
        + f"towns={len(player_zids)}"
    )

    tables = load_tiler(settings.pp_dir)
    title = title_of(opts)
    stem = file_stem(title)
    folder = fresh_folder(settings.out_dir, stem)
    print(f"  {write_run(folder, opts)}")
    if (places := pipeline.ctx.get(PlaceMap)) is not None:
        guards = pipeline.ctx.get(DoorGuards, DoorGuards())
        print(f"  {write_topology(folder, places, guards)}")
        print(f"  {write_territories(folder, places, map_state, opts.subterrain)}")
    print(f"  {write_decisions(folder, catalog, pipeline.ctx, map_state)}")

    if "png" in renderers:
        index = sprite_source(install, catalog)
        png_renderer = PngRenderer(index, str(folder), tables, colours=PLAYER_COLOURS)
        print(f"  {png_renderer.save(map_state, 'surface.png', level=0)}")
        if opts.subterrain and 1 in map_state.terrain:
            print(f"  {png_renderer.save(map_state, 'underground.png', level=1)}")

        zones = pipeline.ctx.get(Segmentation, Segmentation({}, {})).zones
        overlays = parse_overlays(opts.overlays, loot_result.pockets, zones)
        if overlays:
            overlay_renderer = PngRenderer(index, str(folder), tables, overlays, PLAYER_COLOURS)
            print(f"  {overlay_renderer.save(map_state, 'overlays.png', level=0)}")

    if "vmap" in renderers:
        vmap_renderer = VmapRenderer(str(folder), tables, install, catalog.mods)
        vmap = vmap_renderer.render(
            map_state,
            f"{stem}.vmap",
            name=title,
            teams_spec=opts.teams,
            provenance=provenance_of(settings.root, opts),
        )
        if map_state.player_towns:
            print(f"  playable: {len(map_state.player_towns)} players, victory=defeat-all")
        print(f"  {vmap}")
        if opts.install:
            print(f"  installed: {install_map(vmap, install)}")
    return folder
