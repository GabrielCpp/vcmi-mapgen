"""Learned procedural map generator for VCMI (one CLI, one pipeline).

Subcommands:
  generate        -> synthesize a full map via the marked-point-process pipeline
                     (CLI-selectable overlays, renderers, stop point and vegetation
                     sampler). `--mods` enables mods with their dependencies and `--ban`
                     keeps named objects, artifacts, spells and creatures off.
  regenerate      -> rebuild one or more maps in out/ directly from their run.json.
  pack            -> fill a VCMI map mod with generated maps: for each numbered slot of each
                     size, try seeds until one passes the fairness reading, the two-week mine
                     check and an AI game to day 28, then write the mod folder.
  render-vegetation -> run the pipeline through vegetation and save terrain-and-vegetation
                     PNGs for a few seeds, with either vegetation sampler.
  render-ontology -> render one sprite (+ passability mask overlay) per documented
                     ontology item — a documentation/debug tool, not part of the pipeline.
  mine-stats      -> mine every corpus statistic into data/pp/*.json.
  audit           -> report corpus objects the generator cannot reproduce, or print the
                     gameplay densities it draws from.
  extract-vmap    -> regenerate data/corpus/vmap/ from the .h3m corpus, or convert another
                     folder of .h3m maps, HotA ones with `--mods hota`, and render them.
  corpus-match    -> compare generated gameplay placement to the corpus.
  readings        -> print the map-math 8 readings of generated maps beside the corpus
                     spread, with the worst player's value claimed first over the best's.
  effort-report   -> print the opener, the effort, the band and the prize of every cut-off
                     place on a few generated maps.
  accounts        -> print each seat's gold by days 14, 28 and 40 on a few generated maps,
                     with the resource piles plain and as the seat plan dealt them.
  patch-report    -> compare how the corpus and generated maps dress their small enclosed
                     patches: cover, landmark rate, purpose mix and dragon dwellings.
  inspect         -> print one tile, the objects near a tile, the cheapest hero route
                     between two tiles or two players, or the territories of one level, on
                     a .vmap, a corpus map or a seed generated in memory.
  render-sprites  -> render a .vmap with real H3 sprites, optionally beside a corpus map.
  crop            -> cut a map PNG down to the tiles around one tile, with that tile outlined.
  regen-ontology  -> rebuild data/catalog/*.json from the editor's objects.txt.

`generate` and `render-vegetation` build and run a ``Pipeline`` (see
``core/pipeline.py``) from ``cli.steps.build_steps``; `render-ontology` stays outside that
model entirely — it renders the object taxonomy itself, never touches a generated map, and calls
``renderers.ontology_render`` directly.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import final

from vcmi_mapgen.cli.accounts_report import AccountsOptions, accounts_report
from vcmi_mapgen.cli.audit import audit, densities
from vcmi_mapgen.cli.corpus_match import corpus_match
from vcmi_mapgen.cli.crop import crop
from vcmi_mapgen.cli.effort_report import ReportOptions, effort_report
from vcmi_mapgen.cli.extract_vmap import extract_vmap
from vcmi_mapgen.cli.generate import (
    DEFAULT_OVERLAYS,
    DEFAULT_RENDERERS,
    INSTALL_FOLDER,
    OVERLAY_FACTORIES,
    RENDERER_CHOICES,
    GenerateOptions,
    VegetationRenderOptions,
    generate,
    open_catalog,
    render_vegetation,
    sprite_source,
)
from vcmi_mapgen.cli.inspect_map import (
    End,
    Loaded,
    RouteAsk,
    from_corpus,
    from_seed,
    from_vmap,
    near_lines,
    parse_end,
    parse_tile,
    route_lines,
    tile_lines,
)
from vcmi_mapgen.cli.inspect_territories import territory_lines
from vcmi_mapgen.cli.mine_stats import MINERS, mine_stats
from vcmi_mapgen.cli.pack.run import PackOptions, pack
from vcmi_mapgen.cli.patch_report import patch_report
from vcmi_mapgen.cli.readings import readings
from vcmi_mapgen.cli.regenerate import regenerate_maps, resolve_run_files
from vcmi_mapgen.cli.render_sprites import render_sprites
from vcmi_mapgen.cli.render_vmaps import render_vmaps
from vcmi_mapgen.cli.settings import Settings, load_settings, open_install
from vcmi_mapgen.cli.steps import (
    DEFAULT_FRONT,
    DEFAULT_VEGETATION,
    DEFAULT_WATER,
    FRONTS,
    GENERATE_STOP_POINTS,
    SAMPLERS,
    SURFACE_FORMS,
    StepConfig,
)
from vcmi_mapgen.core.model import Tile
from vcmi_mapgen.core.reading.routes import Spot
from vcmi_mapgen.corpus.priors import load_priors
from vcmi_mapgen.corpus.tiler import load_tiler
from vcmi_mapgen.renderers import PngRenderer
from vcmi_mapgen.renderers.ontology_render import render_ontology
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.catalog.adapter import VcmiCatalog
from vcmi_mapgen.vcmi.catalog.regen import regenerate
from vcmi_mapgen.vcmi.catalog.tables import CLUSTERS
from vcmi_mapgen.vcmi.config import load_config
from vcmi_mapgen.vcmi.content.enabled import ContentSetting
from vcmi_mapgen.vcmi.content.map_format import read_map_format
from vcmi_mapgen.vcmi.formats.lod import lod
from vcmi_mapgen.vcmi.install import VcmiInstall


@final
@dataclass
class Args(argparse.Namespace):
    func: Callable[[Args], None]
    out: str | None = None
    seed: int = 0
    size: int = 72
    no_water: bool = False
    players: int = 2
    density: float = 1.0
    spread: float = 1.0
    zone_spread: float = 0.0
    teams: str = "ffa"
    water_mode: str | None = None
    subterrain: bool = False
    overlays: str = DEFAULT_OVERLAYS
    renderers: str = DEFAULT_RENDERERS
    stop_after: str | None = None
    only: list[str] | None = None
    seeds: Sequence[int] = ()
    vmap: str | None = None
    compare: str | None = None
    json: bool = False
    level: int | None = None
    densities: bool = False
    vegetation: str = DEFAULT_VEGETATION
    front: str = DEFAULT_FRONT
    mods: Sequence[str] = ()
    ban: Sequence[str] = ()
    h3m_dir: str | None = None
    out_dir: str | None = None
    png_dir: str | None = None
    name: str | None = None
    install: bool = False
    corpus: str | None = None
    view: str = ""
    at: Tile = (0, 0)
    radius: int = 3
    ends: Sequence[End] = ()
    verbose: bool = False
    png: str = ""
    tiles_around: int = 20
    sizes: Sequence[int] = ()
    count: int = 50
    jobs: int = 4
    attempts: int = 8
    fair: float | None = None
    arena: str | None = None
    no_play: bool = False
    days: int = 28
    play_timeout: int = 1800
    author: str = "vcmi-mapgen"
    targets: Sequence[str] = ()
    all_maps: bool = False


def _open_catalog(settings: Settings) -> VcmiInstall:
    install = open_install(settings)
    ON.use_config(load_config(install))
    return install


def _content(args: Args) -> ContentSetting:
    return ContentSetting(frozenset(args.mods), frozenset(args.ban))


def cmd_render_ontology(args: Args) -> None:
    settings = load_settings()
    install = _open_catalog(settings)
    render_ontology(lod(install.data_dir), args.out or str(settings.out_dir / "ontology"))


def cmd_mine_stats(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    mine_stats(VcmiCatalog(), settings, args.only or ())


def cmd_audit(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    catalog = VcmiCatalog()
    if args.densities:
        densities(catalog, settings.pp_dir, args.level or 0)
        return
    levels = [args.level] if args.level is not None else [0, 1]
    raise SystemExit(0 if audit(catalog, settings.pp_dir, levels) else 1)


def cmd_generate(args: Args) -> None:
    settings = load_settings()
    _ = generate(
        _open_catalog(settings),
        settings,
        GenerateOptions(
            seed=args.seed,
            size=args.size,
            players=args.players,
            teams=args.teams,
            water_mode=args.water_mode or ("none" if args.no_water else DEFAULT_WATER),
            subterrain=args.subterrain,
            overlays=args.overlays,
            renderers=args.renderers,
            stop_after=args.stop_after,
            vegetation=args.vegetation,
            content=_content(args),
            density=args.density,
            spread=args.spread,
            zone_spread=args.zone_spread,
            name=args.name,
            install=args.install,
            front=args.front,
        ),
    )


def cmd_regenerate(args: Args) -> None:
    settings = load_settings()
    run_files = resolve_run_files(args.targets, settings.out_dir, all_maps=args.all_maps)
    _ = regenerate_maps(_open_catalog(settings), settings, run_files, jobs=args.jobs)


def cmd_pack(args: Args) -> None:
    settings = load_settings()
    arena = None if args.no_play else args.arena or settings.env.get("VCMI_ARENA")
    if not args.no_play and not arena:
        raise SystemExit(
            "pack plays each map: give the arena runner with --arena or skip it with --no-play"
        )
    install = _open_catalog(settings)
    out = Path(args.out) if args.out else settings.out_dir / "map-pack"
    opts = PackOptions(
        sizes=tuple(args.sizes),
        count=args.count,
        jobs=args.jobs,
        attempts=args.attempts,
        fair_floor=args.fair,
        arena=Path(arena) if arena else None,
        days=args.days,
        play_timeout=args.play_timeout,
        out=out,
        author=args.author,
    )
    raise SystemExit(pack(install, settings, opts))


def cmd_render_vegetation(args: Args) -> None:
    settings = load_settings()
    render_vegetation(
        _open_catalog(settings),
        settings,
        VegetationRenderOptions(
            seeds=args.seeds,
            size=args.size,
            players=args.players,
            water_mode=args.water_mode or DEFAULT_WATER,
            subterrain=args.subterrain,
            overlays=args.overlays,
            vegetation=args.vegetation,
            content=_content(args),
        ),
    )


def cmd_extract_vmap(args: Args) -> None:
    settings = load_settings()
    install = _open_catalog(settings)
    catalog = open_catalog(install, _content(args))
    fmt = read_map_format(catalog.mods.manifests)
    h3m_dir = Path(args.h3m_dir) if args.h3m_dir else settings.h3m_dir
    out_dir = Path(args.out_dir) if args.out_dir else settings.maps_dir
    extract_vmap(load_config(install), h3m_dir, out_dir, fmt, catalog.mods)
    if args.png_dir:
        index = sprite_source(install, catalog)
        renderer = PngRenderer(index, args.png_dir, load_tiler(settings.pp_dir))
        render_vmaps(renderer, out_dir, Path(args.png_dir))


def cmd_corpus_match(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    corpus_match(settings, args.seeds, args.size, args.subterrain)


def cmd_readings(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    readings(VcmiCatalog(), settings, args.seeds, args.size, args.players)


def cmd_accounts(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    options = AccountsOptions(
        args.seeds, args.size, args.players, args.water_mode or DEFAULT_WATER, args.json
    )
    accounts_report(VcmiCatalog(), settings, options)


def cmd_effort_report(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    effort_report(VcmiCatalog(), settings, ReportOptions(args.seeds, args.size))


def cmd_patch_report(args: Args) -> None:
    settings = load_settings()
    _ = _open_catalog(settings)
    patch_report(VcmiCatalog(), settings, args.seeds, args.size)


def cmd_render_sprites(args: Args) -> None:
    settings = load_settings()
    install = _open_catalog(settings)
    if args.vmap is None:
        raise SystemExit("render-sprites needs a .vmap path")
    render_sprites(install, settings, args.vmap, args.compare, args.out)


def cmd_crop(args: Args) -> None:
    _ = crop(Path(args.png), args.at, args.tiles_around, Path(args.out) if args.out else None)


def cmd_inspect(args: Args) -> None:
    settings = load_settings()
    catalog = open_catalog(_open_catalog(settings), _content(args))
    priors = load_priors(settings.pp_dir, settings.pockets_file)
    loaded: Loaded
    if args.vmap is not None:
        loaded = from_vmap(Path(args.vmap))
    elif args.corpus is not None:
        loaded = from_corpus(settings, args.corpus)
    else:
        water = args.water_mode or ("none" if args.no_water else DEFAULT_WATER)
        config = StepConfig(
            args.seed,
            args.size,
            args.players,
            water,
            args.subterrain,
            args.vegetation,
            args.density,
        )
        loaded = from_seed(catalog, priors, config)
    level = args.level or 0
    if args.view == "tile":
        lines = tile_lines(catalog, loaded, Spot(level, *args.at))
    elif args.view == "near":
        lines = near_lines(catalog, loaded, Spot(level, *args.at), args.radius)
    elif args.view == "territories":
        lines = territory_lines(catalog, loaded, level)
    else:
        first, second = args.ends
        ask = RouteAsk((first, second), level, args.verbose)
        lines = route_lines(catalog, loaded, ask, priors.effort.toll)
    print("\n".join(lines))


def cmd_regen_ontology(_args: Args) -> None:
    install = open_install(load_settings())
    tree = regenerate(lod(install.data_dir), load_config(install))
    print("ontology taxonomy (regenerated)")
    for cluster in CLUSTERS:
        purposes = tree.get(cluster, {})
        types = sum(len(t) for t in purposes.values())
        leaves = sum(1 for x in ON.iter_leaves(tree) if x[0] == cluster)
        print(f"  {cluster:11s} purposes={len(purposes):2d} types={types:3d} leaves={leaves}")
    print(f"  total leaves: {sum(1 for _ in ON.iter_leaves(tree))}")


def _add_vegetation_arg(parser: argparse.ArgumentParser) -> None:
    _ = parser.add_argument(
        "--vegetation",
        choices=list(SAMPLERS),
        default=DEFAULT_VEGETATION,
        help="vegetation sampler: 'gibbs' (the marked point process), 'field' (the cellular "
        + "field) or 'routes' (open bands along near-straight routes) "
        + f"(default: {DEFAULT_VEGETATION})",
    )


def _add_content_args(parser: argparse.ArgumentParser) -> None:
    _ = parser.add_argument(
        "--mods",
        nargs="+",
        default=[],
        help="installed VCMI mods to draw objects from, with their dependencies and submods "
        + "(default: the base game with AB and SoD)",
    )
    _ = parser.add_argument(
        "--ban",
        nargs="+",
        default=[],
        help="object types, subtypes or animations, or creature, artifact or spell names, "
        + "to keep off the map",
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Learned procedural map generator for VCMI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pro = sub.add_parser(
        "render-ontology",
        help="render one sprite per documented ontology item to "
        + "out/ontology/<CLUSTER>/<terrain>/<type>.png",
    )
    _ = pro.add_argument("--out", default=None, help="output dir (default out/ontology)")
    _ = pro.set_defaults(func=cmd_render_ontology)

    pms = sub.add_parser("mine-stats", help="mine every corpus statistic into data/pp/*.json")
    _ = pms.add_argument(
        "--only",
        nargs="+",
        choices=list(MINERS),
        default=None,
        help="mine only the named statistics (default: all)",
    )
    _ = pms.set_defaults(func=cmd_mine_stats)

    pau = sub.add_parser(
        "audit",
        help="report corpus objects the generator cannot reproduce (empty = full variety "
        + "reachable), on both terrain levels unless --level is given",
    )
    _ = pau.add_argument("--level", type=int, default=None, help="0=surface, 1=underground")
    _ = pau.add_argument(
        "--densities",
        action="store_true",
        help="print the per-terrain gameplay densities instead of auditing",
    )
    _ = pau.set_defaults(func=cmd_audit)

    pev = sub.add_parser(
        "extract-vmap",
        help="regenerate data/corpus/vmap/ from data/corpus/h3m/, or convert another folder",
    )
    _ = pev.add_argument("--h3m-dir", help="folder of .h3m maps (default: data/corpus/h3m/)")
    _ = pev.add_argument("--out-dir", help="folder for the .vmaps (default: data/corpus/vmap/)")
    _ = pev.add_argument("--png-dir", help="also render each converted map to a PNG in this folder")
    _ = pev.add_argument(
        "--mods",
        nargs="+",
        default=[],
        help="installed VCMI mods whose map format and objects name the maps' objects, "
        + "such as hota for HotA maps (default: the base game)",
    )
    _ = pev.set_defaults(func=cmd_extract_vmap)

    pcm = sub.add_parser("corpus-match", help="compare generated gameplay placement to the corpus")
    _ = pcm.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    _ = pcm.add_argument("--size", type=int, default=48)
    _ = pcm.add_argument("--subterrain", action="store_true")
    _ = pcm.set_defaults(func=cmd_corpus_match)

    prd = sub.add_parser(
        "readings", help="print the map-math 8 readings of generated maps beside the corpus"
    )
    _ = prd.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 11)))
    _ = prd.add_argument("--size", type=int, default=72)
    _ = prd.add_argument("--players", type=int, default=2)
    _ = prd.set_defaults(func=cmd_readings)

    per = sub.add_parser(
        "effort-report", help="print the effort, band and prize of every cut-off place"
    )
    _ = per.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 11)))
    _ = per.add_argument("--size", type=int, default=72)
    _ = per.set_defaults(func=cmd_effort_report)

    pac = sub.add_parser(
        "accounts", help="print each seat's gold by days 14, 28 and 40 before and after the plan"
    )
    _ = pac.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 11)))
    _ = pac.add_argument("--size", type=int, default=72)
    _ = pac.add_argument("--players", type=int, default=2)
    _ = pac.add_argument(
        "--water-mode",
        choices=list(SURFACE_FORMS),
        default=None,
        dest="water_mode",
        help=f"water style, as for generate (default: {DEFAULT_WATER})",
    )
    _ = pac.add_argument("--json", action="store_true", help="print one JSON line per map")
    _ = pac.set_defaults(func=cmd_accounts)

    ppr = sub.add_parser(
        "patch-report", help="compare how the corpus and generated maps dress small patches"
    )
    _ = ppr.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 11)))
    _ = ppr.add_argument("--size", type=int, default=72)
    _ = ppr.set_defaults(func=cmd_patch_report)

    prs = sub.add_parser(
        "render-sprites", help="render a .vmap with real H3 sprites to out/render/<name>_editor.png"
    )
    _ = prs.add_argument("vmap", nargs="?", default=None, help=".vmap path to render")
    _ = prs.add_argument("--compare", default=None, help="corpus map name to render alongside")
    _ = prs.add_argument("--out", default=None, help="output PNG path (default auto)")
    _ = prs.set_defaults(func=cmd_render_sprites)

    pcr = sub.add_parser(
        "crop",
        help="cut a map PNG down to the tiles around one tile, saved beside it as "
        + "<name>_crop_<x>_<y>_r<n>.png",
    )
    _ = pcr.add_argument("png", help="a map PNG at 32 pixels per tile, such as surface.png")
    _ = pcr.add_argument("--at", type=parse_tile, required=True, help="the tile, x,y")
    _ = pcr.add_argument(
        "--tiles-around", type=int, default=20, help="tiles kept on each side (default: 20)"
    )
    _ = pcr.add_argument("--out", default=None, help="output PNG path (default: beside the input)")
    _ = pcr.set_defaults(func=cmd_crop)

    pro_regen = sub.add_parser(
        "regen-ontology", help="rebuild data/catalog/*.json from the editor's objects.txt"
    )
    _ = pro_regen.set_defaults(func=cmd_regen_ontology)

    pg = sub.add_parser(
        "generate", help="full map synthesized by the marked-point-process pipeline"
    )
    _ = pg.add_argument("--seed", type=int, default=0)
    _ = pg.add_argument("--size", type=int, default=72, help="W=H of the generated map")
    _ = pg.add_argument(
        "--no-water",
        action="store_true",
        dest="no_water",
        help="reassign water tiles to the nearest land terrain (land-only map)",
    )
    _ = pg.add_argument(
        "--players",
        type=int,
        default=2,
        help="number of players; the N largest zones get start towns",
    )
    _ = pg.add_argument(
        "--density",
        type=float,
        default=1.0,
        help="multiplier on the corpus count of gameplay objects per tile",
    )
    _ = pg.add_argument(
        "--spread",
        type=float,
        default=1.0,
        help="multiplier on the corpus spread of each object count between maps, 0 for the mean",
    )
    _ = pg.add_argument(
        "--zone-spread",
        type=float,
        default=0.0,
        help="variance of each zone's factor on its area share of the rich objects",
    )
    _ = pg.add_argument(
        "--teams", default="ffa", help="team matrix: 'ffa', '2v2'-style, or explicit '0,0,1,1'"
    )
    _ = pg.add_argument(
        "--water-mode",
        choices=list(SURFACE_FORMS),
        default=None,
        dest="water_mode",
        help="water style: 'topology' carves water on the walls between territories once the "
        + f"places stand, the others draw it from noise first (default: {DEFAULT_WATER})",
    )
    _ = pg.add_argument(
        "--front",
        choices=list(FRONTS),
        default=DEFAULT_FRONT,
        help="how the surface territories are drawn: 'shapes' grows the places first and groups "
        + "them, 'planned' borrows one corpus map's arrangement and cuts places inside "
        + f"each territory (default: {DEFAULT_FRONT})",
    )
    _ = pg.add_argument(
        "--subterrain",
        action="store_true",
        help="add a second, underground level connected to the surface by Subterranean Gate pairs",
    )
    _ = pg.add_argument(
        "--overlays",
        default=DEFAULT_OVERLAYS,
        help="comma-separated overlays to render on the PNG output "
        + f"(choices: {', '.join(OVERLAY_FACTORIES)}; 'none' to disable) "
        + f"(default: {DEFAULT_OVERLAYS})",
    )
    _ = pg.add_argument(
        "--renderers",
        default=DEFAULT_RENDERERS,
        help="comma-separated renderer(s) to run "
        + f"(choices: {', '.join(RENDERER_CHOICES)}) "
        + f"(default: {DEFAULT_RENDERERS})",
    )
    _ = pg.add_argument(
        "--stop-after",
        choices=GENERATE_STOP_POINTS,
        default=None,
        dest="stop_after",
        help="stop the pipeline early, right after the named step (debug), "
        + "instead of running the full pipeline through RoadsStep",
    )
    _ = pg.add_argument(
        "--name",
        default=None,
        help="the map's title in VCMI, also the name of its folder in out/ and of its .vmap "
        + "(default: two words drawn from the seed and the flags, then the seed, "
        + "as in 'Epic Conundrum (234)')",
    )
    _ = pg.add_argument(
        "--install",
        action="store_true",
        help=f"also copy the .vmap into the VCMI install's Maps/{INSTALL_FOLDER}/ folder",
    )
    _add_vegetation_arg(pg)
    _add_content_args(pg)
    _ = pg.set_defaults(func=cmd_generate)

    prg = sub.add_parser(
        "regenerate",
        help="rebuild one or more maps in out/ from their run.json",
    )
    _ = prg.add_argument(
        "targets",
        nargs="*",
        help="map folder(s) under out/, run.json file(s), or a directory of map folders (e.g. out)",
    )
    _ = prg.add_argument(
        "--all",
        action="store_true",
        dest="all_maps",
        help="regenerate every map folder in out/ that has a run.json",
    )
    _ = prg.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="maps to regenerate in parallel (default: 1)",
    )
    _ = prg.set_defaults(func=cmd_regenerate)

    pin = sub.add_parser(
        "inspect",
        help="print one tile, the objects near a tile, the cheapest hero route or the "
        + "territories of one map",
    )
    source = pin.add_mutually_exclusive_group(required=True)
    _ = source.add_argument("--vmap", help="a .vmap from any folder")
    _ = source.add_argument("--corpus", help="a corpus map by name, such as 'All for One'")
    _ = source.add_argument(
        "--seed", type=int, help="generate the map in memory with this seed and the flags below"
    )
    _ = pin.add_argument("--size", type=int, default=72, help="W=H of the generated map")
    _ = pin.add_argument("--players", type=int, default=2)
    _ = pin.add_argument("--density", type=float, default=1.0)
    _ = pin.add_argument(
        "--water-mode", choices=list(SURFACE_FORMS), default=None, dest="water_mode"
    )
    _ = pin.add_argument("--no-water", action="store_true", dest="no_water")
    _ = pin.add_argument("--subterrain", action="store_true")
    _add_vegetation_arg(pin)
    _add_content_args(pin)
    views = pin.add_subparsers(dest="view", required=True)
    pit = views.add_parser(
        "tile", help="the terrain, objects, place and guard of one tile, and whether it blocks"
    )
    _ = pit.add_argument("at", type=parse_tile, help="the tile, x,y")
    _ = pit.add_argument("--level", type=int, default=0, help="0=surface, 1=underground")
    pnr = views.add_parser("near", help="every object near a tile, with its mask and visit tiles")
    _ = pnr.add_argument("at", type=parse_tile, help="the tile, x,y")
    _ = pnr.add_argument("--radius", type=int, default=3)
    _ = pnr.add_argument("--level", type=int, default=0, help="0=surface, 1=underground")
    prt = views.add_parser(
        "route", help="the cheapest hero route between two ends, its hero-days and its guards"
    )
    _ = prt.add_argument(
        "ends", type=parse_end, nargs=2, help="each end is a tile x,y or a player P0, P1 ..."
    )
    _ = prt.add_argument("--level", type=int, default=0, help="the level of a tile end")
    _ = prt.add_argument("--verbose", action="store_true", help="also list the route's tiles")
    pte = views.add_parser(
        "territories",
        help="each territory's owners, size, zones and doors, an ASCII map, and where the "
        + "planned territories part from the read ones",
    )
    _ = pte.add_argument("--level", type=int, default=0, help="0=surface, 1=underground")
    _ = pin.set_defaults(func=cmd_inspect)

    pk = sub.add_parser(
        "pack",
        help="fill a VCMI map mod with generated maps that pass the fairness reading, the mine "
        + "check and an AI game",
    )
    _ = pk.add_argument("--sizes", type=int, nargs="+", default=[36, 72, 108, 144])
    _ = pk.add_argument("--count", type=int, default=50, help="maps per size (default: 50)")
    _ = pk.add_argument("--jobs", type=int, default=4, help="slots filled at once (default: 4)")
    _ = pk.add_argument("--attempts", type=int, default=8, help="seeds tried per slot (default: 8)")
    _ = pk.add_argument(
        "--fair",
        type=float,
        default=None,
        help="one floor for every seat count, in place of the table by seats (2 and 3 seats "
        + "0.5, 4 seats 0.4, more 0.33), the least share of the strongest seat's town, hero "
        + "and army accounts the weakest holds on days 14, 28 and 40",
    )
    _ = pk.add_argument(
        "--arena",
        default=None,
        help="the arena runner script that plays a map (default: the VCMI_ARENA variable)",
    )
    _ = pk.add_argument("--no-play", action="store_true", help="skip the AI game")
    _ = pk.add_argument("--days", type=int, default=28, help="the day an AI game must reach")
    _ = pk.add_argument(
        "--play-timeout", type=int, default=1800, help="seconds before an AI game is stopped"
    )
    _ = pk.add_argument("--out", default=None, help="output folder (default: out/map-pack)")
    _ = pk.add_argument("--author", default="vcmi-mapgen", help="the mod's author")
    _ = pk.set_defaults(func=cmd_pack)

    prv = sub.add_parser(
        "render-vegetation",
        help="run the pipeline through vegetation and save terrain-and-vegetation PNGs to "
        + "out/render/vegetation/veg_s<seed>_<step>.png",
    )
    _ = prv.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    _ = prv.add_argument("--size", type=int, default=72, help="W=H of the generated map")
    _ = prv.add_argument("--players", type=int, default=2)
    _ = prv.add_argument(
        "--water-mode", choices=list(SURFACE_FORMS), default=None, dest="water_mode"
    )
    _ = prv.add_argument("--subterrain", action="store_true")
    _ = prv.add_argument(
        "--overlays",
        default="none",
        help=f"comma-separated overlays (choices: {', '.join(OVERLAY_FACTORIES)}) "
        + "(default: none)",
    )
    _add_vegetation_arg(prv)
    _add_content_args(prv)
    _ = prv.set_defaults(func=cmd_render_vegetation)

    args = ap.parse_args(namespace=Args(func=cmd_render_ontology))
    args.func(args)


if __name__ == "__main__":
    main()
