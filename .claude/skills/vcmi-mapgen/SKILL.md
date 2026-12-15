---
name: vcmi-mapgen
description: "VCMI map-generator repo root: what the project is, uv tooling, the package layout, how to run the CLI and the checks, and the repo-wide rules. Load first for any work in this repo."
metadata:
  name: vcmi-mapgen
  tags: [python, backend, standards, entrypoint]
---

# VCMI map-generator: repository root

A procedural map generator for VCMI, the open-source Heroes of Might and Magic III
engine. It learns its statistics from a corpus of 159 real maps and generates playable
`.vmap` maps: terrain, towns, mines, dwellings, guarded treasure and vegetation. The same
seed always gives the same map.

Load `vcmi-mapgen-maps` for the domain: formats, object identity, segmentation and
rendering. Load `vcmi-mapgen-pipeline` before adding or changing a pipeline step or a
`cli/` subcommand.

## Tooling: this is a `uv` Python project

- Run everything through uv as a module: `uv run python -m vcmi_mapgen.<module> [...]`.
  Never `pip install`, and never assume a system interpreter.
- `make check` is the gate: `make lint` (ruff check, ruff format, basedpyright in
  `all` mode) then `make test` (pytest). CI runs `make check`. The pre-commit hook runs
  only `make lint`, so run `make test` yourself before committing a behavior change.
- `make sweep` runs the slow whole-pipeline seed sweep.
- Determinism: every random draw comes from a seeded `random.Random`. Never introduce
  unseeded randomness or time.

## Where things are

- **`vcmi_mapgen/`**, the package, in four layers:
  - `cli/`: the CLI. `__main__.py` holds the subcommands, `generate.py` runs one map and
    `steps.py` `build_steps` builds the pipeline. `decisions.py` writes each map's
    `decisions.jsonl` beside its `run.json`, one decision per line led by its section and
    level: the loot zones, the cut-off treasure, the quests, each pocket's outcome, each
    gameplay slot's ranking, the obelisks with the days each seat spends to visit them all, and the grail tile with each seat's days to it, with tiles written `[x,y]`. The corpus and report tools sit beside
    them: `extract_vmap.py`, `corpus_match.py`, `mine_stats.py`, `audit.py` and
    `readings.py`, which prints the map-math 8 readings beside the corpus spread, with each player's value claimed first, `effort_report.py`, which prints each gated place's hero-days,
    band and top prize, `accounts_report.py`, which prints each seat's gold by days 14, 28 and 40
    before and after the seat plan dealt the piles, with each seat's hero account, bound hut and major artifacts first by day 14, each seat's army account before and after its boxes, banks and joining stack with what stood and what found no room, and the sum of the town, hero and army accounts with the pays of each home town and the fair floor they stand against, then a flyer's line per seat, its day-40 sum when it alone flies beside its walking sum and the first day it holds a late prize, and `patch_report.py`, which prints how the corpus and
    generated maps dress their small enclosed patches. `inspect_map.py` prints one tile,
    the objects near a tile, or the cheapest hero route between two tiles or two players,
    on a `.vmap`, a corpus map or a seed generated in memory. `crop.py` cuts a map PNG
    down to the tiles around one tile. `inspect_territories.py`
    prints the same map's territories, their doors and an ASCII map of them.
    `naming.py` draws the two-word title of a map the user gave no `--name`, from its replay flags.
    `provenance.py` holds the project link and the generator version that `generate` writes
    into each map's description beside the flags that replay it. `pack/` fills a VCMI map mod:
    `lineup.py` gives each numbered slot of a size its recipe, `select.py` tries seeds on a
    slot until one passes every judge in `judge.py`, where the reading judge holds each seat's development against the fair floor and the play judge fails a map that loses the same seat in two games, `mod.py` writes the mod folder, and
    `run.py` runs the slots in a process pool.
  - `core/`: the pure generator. It imports nothing from `vcmi/`, `corpus/` or `renderers/`.
    - `pipeline.py`: `PipelineStep`, `Pipeline` and `ProviderRegistry`.
    - `catalog.py`: the `Catalog` port, the only way the core learns about objects, plus
      `PlacementContext` (29 contexts driving every object type's placement or explicit exclusion)
      and `Crossing` (including `Crossing.BARRIER` for garrisons and quest guards).
    - `model/`: `MapState`, the map's tile grid and object list, its `CoverIndex` that
      owns claims, the payloads (`Guard`, `Keeper`, `Prison`, `Garrison`, `QuestBarrier`, `Pile`,
      `Town`, `Gift`, ...), plus the plain data types `PlacedObject`, `Cell`, `Tile` and `Zone`.
    - `steps/`: one subpackage per pipeline step, each with a `step.py` and a `result.py`
      for the values it publishes. A named artifact stands at most once on a map.
      `roads/gift.py` picks the first road tile out of a seat's home that the seat owns and the cover accepts, where the roads step stands the `Gift` map event of a seat the loot step found no room for its hut (`RoadsResult` lists the gifts and the seats left without). `roads/step.py` also places non-blocking `NON_BLOCKING_DRESSING` holes via `planning/overlays.py`. No step places `LAND_OVERLAY` terrain modifiers: the corpus lays them as thematic zones, and the generator has no zone theme.
      `obelisk/choose.py` ranks the tiles for two obelisks per player, outside every object allowance: one on the room each home kept near its town, then one per player on ground the seats reach on days alike, so one hero visits them all within 100 days and no seat holds one alone at its door. The step runs before the loot step, so the guards it posts later stay off the way to each obelisk. `obelisk/stand.py` stands each one unguarded, in the sprite of its terrain.
      `gameplay/home_rooms.py` stands the sawmill, ore pit and obelisk of each home on the rooms the zone plan kept, before any other object takes the land.
      `grail/site.py` names the tile the grail lies under: the free land tile every seat
      reaches on days as alike as the map allows.
      `doors/way_out.py` weakens the door from a short land to neutral land, by up to two levels.
      `doors/garrison.py` upgrades eligible inter-zone chokepoint doors into axis-matched neutral `Garrison`s or level-gated `QuestBarrier`s with zero local 8-connected bypass.
      `vegetation/ponds.py` places decorative `INTERIOR_POND` lakes inside zone interiors before island checks.
      `scatter/wild.py` places off-route `WILD_GUARD` random monsters and open blocking pickups (`corpse`, `wagon`, `leanTo`).
      `portal/one_way.py` places safe matched `(monolithOneWayEntrance, monolithOneWayExit)` pairs between two zones of one player or two neutral zones, so no pair leads into a rival's land, whose exit shares the main connected land component so no hero can soft-lock.
    - `grid/`: pure grid algorithms: segmentation (`segment.py`), the quota flood (`quota.py`), components, geodesic
      paths, pockets, edge distance and noise.
    - `placement/`: where an object stands: footprint cells (`footprint.py`), the ground
      rule that every solid cell stands on terrain its identity allows (`ground.py`),
      guards, sites, `place_one` and scatter. `stack.py` turns a guard level into the named
      creature and starting count of each guard the generator posts, mixing tier-only guards (`randomMonsterLevel1..7`) with fixed monsters when `allow_random=True`. `power.py` prices a prize in
      army strength (including `Prison`, `warriorTomb`, `randomArtifact`, `corpse`, `wagon`, `leanTo` and `refugeeCamp`), and `keeper.py` gives a prize its own `Keeper` guard when the front guard
      leaves the price short, and a late prize keeps its whole day-40 guard on itself. `late.py` names the prizes no seat may hold before day 40: a relic,
      a scroll of a fifth-level spell, a place that upgrades an army and any `Catalog.can_roll_late` object (`randomArtifact`). A `Catalog.rolls_prize` object (`randomArtifact`, `warriorTomb`) is priced by its `hero_gain`, the worth of the roll the game makes. `pile.py` fixes the resource
      of one resource pile and sets its amount, as a `Pile` payload. `rewards.py` also makes the `ArmyPay` of a seat. A dwelling's guard stands at least at `front_floor(dwelling_power(...))`, the price of its week of creatures.
    - `planning/`: the zone plan `VegetationStep` starts from (`zone_plan.py`), the map-wide
      placement conditions (`conditions.py`, `MapConditions` for navigable sea and coastal zones),
      the ground holes (`overlays.py`), the entrance
      geometry (`entrances.py`), the one `ZoneRecord` per zone (`zone_index.py`) and the
      content intent per place, its role, hop from home, reward and guard level
      (`content.py`), and the guard level in front of each prize in a cut-off place
      (`guarding.py`). `rooms.py` keeps a room in each home for its own sawmill, ore pit and obelisk before any tree grows (`PlanZone.kept`). `finished.py` reads a level once its gameplay objects stand, as the remote and obelisk steps build on it. `seat_plan.py` makes the `SeatPlan`, which the loot step provides once its guards stand: the seat
      forecast first to each tile within 40 days, each seat's forecast gold, and the factor on
      its piles, held between 0.75 and 3, with `deal_piles` to apply it. It also holds each seat's hero account by those days, with the prize slots the places hold counted at their fallback artifact (its `Forecast` carries the zones and those slots), and the hero power its bound seer hut owes, which `place_seat_huts` in the loot step pays on the seat's own land. It holds each seat's army account the same way (`SeatPlan.army`) and the army strength it owes (`army_owed`, from `seat_gap`, the gap to the mean), which `place_seat_army` in the loot step pays on the seat's own land with creature banks and creature boxes, the carrier drawn by corpus share (`army_pay` in `placement/rewards.py`), and one `Joiner` stack that joins any hero for free. `SeatLand` and `mostly` in `steps/loot/lands.py` name the land both pay on. `town_pay.py` owes each seat's home town what its sum, town row or army row lacks against a fair floor (`fair_floor`) and spreads it over five dated pays (`TownPay`, days 8, 15, 22, 29 and 36). `pay_home_towns` in `steps/loot/home.py` sets them as the `Town` payload once the loot objects stand, from the town account of what stands plus `scatter_forecast`, the piles the scatter step is still to add counted at the least fill seen, and `vcmi.options` writes each as a timed event of the town.
    - `reading/`: the place reader both sides share. It infers places from a corpus or a
      generated map (`ground.py`, `places.py`), and measures them: borders, palettes
      (`palette.py`), content by role and hop (`content.py`), object value and guard
      level (`value.py`), roads, and one map's reading vector beside the corpus
      spread (`vector.py`, `spread.py`). It also routes a hero over a map (`routes.py`) and
      prices each tile in hero-days from the nearest home (`effort.py`). The `Reach` role there is what the accounts ask of a seat: the ways it reaches a door. `flyer.py` is a second `Reach`, a seat whose hero flies from day 28 over rock, water and gates and still fights the guard on the door and the keeper on the prize. Its `lone_flyers` reads a map once per seat, with that seat alone flying. It reads the
      small enclosed patches with their cover and content (`patches.py`), and counts the
      objects closed on both flanks (`flanks.py`) and the objects that sit snug for
      their size (`snug.py`). It gives each gameplay object its
      family and the days from the nearest home to reach it (`families.py`). It splits
      the walkable land into territories at the guards and gates, with the doors
      between them and the players that own them (`territories.py`). It measures each
      town's tiles to its nearest sawmill and ore pit (`supply.py`). It reads each
      player's way out to the rare mines, where it repeats a resource, and the rare mines
      with one of their resource close by (`way.py`). It reads where the players fight
      over a tile: the days between the first player to reach it and that player's
      nearest enemy, and each gold mine's days from home and its contest (`contest.py`).
      It measures how far each visitable stands from the nearest copy of its kind
      (`repeats.py`), and reads each copy's nearest-copy distance as the normalised u that the spacing prior fits. It reads the value each player claims first within 5, 10, 20 and 40
      hero-days, against the best player's (`claimed.py`, where `keeper_days` adds a prize's own guard to a door's toll). It reads the days one hero spends to visit a set of objects one after the other, each guard level paid once (`tour.py`). It reads the free land far from
      every object worth the walk (`remote.py`). It reads each seat's town account, the gold it can have by days 14, 28 and 40
      with resources counted as gold and a neutral town as a town hall's pay (`accounts.py`). It reads each seat's hero account, the experience, skill points, artifacts and spells its first-reached huts, boxes and places give (`hero.py`, where `held_incomes` counts the held prize slots and a `Gift` pays its seat alone). It reads each seat's army account, the strength of the creature boxes, joining stacks, creature banks, prison armies and dwellings it reaches first, a dwelling counted at its week of creatures (`army.py`). It reads the lanes and rooms of the walkable land: the share of tiles outside every open 2x2 square, the share inside an open 3x3, the count, median size and largest share of the core rooms, and the largest blocked component's share (`rooms.py`). It reads the route winding: the median walk between two walkable tiles over their straight-line distance (`winding.py`). It adds each seat's town, hero and army accounts into its development, and reads the weakest seat's share of the strongest on the day that share is lowest (`development.py`), the fairness the pack's reading judge holds against the fair floor.
    - `steps/terrain_gen/`: the places terrain model. It grows the place shapes on
      the land, chooses the homes and the roles on them, and paints each place. `palette.py` groups the places of the places model into
      palette regions, one dominant terrain each. A `TerritoryFront` draws the layout, homes and
      territories: `ShapesFirst` (`shapes_first.py`) grows the shapes first, and `PlannedFront`
      (`planned.py`) cuts the land by a corpus territory plan first. `--front shapes|planned` picks it.
      `homes.py` plans the town points on the bare land before any shape grows, and `seats.py` sends a seat to live underground when the surface is too small for every home.
      `outline.py` grows each home round and uneven, and bends every place that reads as a square or a rectangle, on the land and again once painted.
      `islands.py` raises the corpus islands out of the flooded sea, each a new place.
    - `priors/`: the corpus priors as frozen values. `army.py` holds the army curve, the army a
      seat fields on each day, and the `Ladder` that maps a guard level to its strength.
  - `vcmi/`: everything that knows VCMI. `catalog/` is `VcmiCatalog`, the production
    `Catalog`, with its tables in `data/catalog/`. `content/` resolves the enabled mods
    and the banned names the catalog filters by. It also reads each enabled mod's
    objects and sprites, and the header's list of the mods a map needs. `formats/` reads and writes `.h3m`,
    `.vmap`, LOD and DEF files. `tiles.py` autotiles terrain, `export.py` and `players.py`
    build a playable map, `load.py` `load_map` reads a `.vmap` back into a `MapState`
    with its roads, its guard, keeper and box payloads and the town each random dwelling follows. `map_owners` seats the players in the game's colour order, the order export uses, and `seat_homes` gives the `player_towns` list of those seats. `config.py`
    finds the local VCMI install. No artifact and no spell is banned by default, and `export.py` writes no `allowedArtifacts` or `allowedSpells` header list, so the game rolls from all of them. `--ban` keeps a name off the objects the generator places.
  - `corpus/`: the corpus loader (`maps.py`), the 168-type corpus object inventory (`inventory.py`,
    backed by `data/pp/corpus_inventory.json` and audited by `cli/audit.py`), the priors loader (`priors.py`), the
    corpus-versus-generated tally (`match.py`) and the miners in `mine/`.
  - `renderers/`: `PngRenderer` with real H3 sprites (`png.py`, `sprites.py`), the
    terrain colours (`palette.py`), `VmapRenderer` for playable `.vmap` export
    (`vmap.py`), the debug overlays (`overlays/`), the territory view `generate` writes as
    `territories.png` (`territories.py`), and the `render-ontology` catalog
    (`ontology_render.py`).
- **`data/`**: every map and data file the project keeps. `corpus/h3m/` holds the
  `.h3m` corpus, 159 maps. `corpus/vmap/` holds one `.vmap` per corpus map, regenerated
  from `corpus/h3m/` by `extract-vmap`. `catalog/*.json` holds the VCMI object tables,
  rebuilt by `regen-ontology`. `pp/*.json` holds the corpus-derived priors and `golden.json`
  the golden map hashes. `pp/place_stats*.json` holds the place statistics, with the
  place content and the road statistics the places model draws from. The fixed `.vmap`
  header lives with its reader, in `vcmi/formats/vmap/header_template.json`.
- **`out/`**: transient renders and maps. It is gitignored.
- **`vcmi-h3m-format-reference/`**: verbatim VCMI C++ sources for the `.h3m` format,
  described in `docs/vcmi-h3m-format-reference.md`.

## How to run

```bash
uv run python -m vcmi_mapgen.cli generate --seed 3 --size 72
uv run python -m vcmi_mapgen.cli generate --seed 3 --size 72 --subterrain --stop-after vegetation
uv run python -m vcmi_mapgen.cli generate --seed 3 --size 72 --stop-after roads
uv run python -m vcmi_mapgen.cli generate --seed 3 --size 72 --mods hota --ban pandoraBox angel
uv run python -m vcmi_mapgen.cli render-vegetation --seeds 1 2 3 --vegetation field
uv run python -m vcmi_mapgen.cli render-ontology
uv run python -m vcmi_mapgen.cli regen-ontology
uv run python -m vcmi_mapgen.cli audit
uv run python -m vcmi_mapgen.cli extract-vmap
uv run python -m vcmi_mapgen.cli corpus-match --seeds 1 2 3 --size 48
uv run python -m vcmi_mapgen.cli readings --seeds 1 2 3 4 5 6 7 8 9 10 --size 72
uv run python -m vcmi_mapgen.cli readings --seeds 1 2 3 --size 144 --players 6
uv run python -m vcmi_mapgen.cli effort-report --seeds 1 2 3 4 5 6 7 8 9 10 --size 72
uv run python -m vcmi_mapgen.cli accounts --seeds 1 2 3 4 5 6 7 8 --size 72 --players 4
uv run python -m vcmi_mapgen.cli patch-report --seeds 1 2 3 4 5 6 7 8 9 10 --size 72
uv run python -m vcmi_mapgen.cli pack --sizes 36 --count 7 --jobs 4 --no-play --out out/map-pack-probe
uv run python -m vcmi_mapgen.cli inspect --seed 25 --size 72 route P0 P1 --verbose
uv run python -m vcmi_mapgen.cli inspect --corpus "All for One" tile 23,8
uv run python -m vcmi_mapgen.cli inspect --corpus "All for One" territories
uv run python -m vcmi_mapgen.cli inspect --vmap "out/Stormy Frontier (7)/Stormy Frontier (7).vmap" near 30,30 --radius 4
uv run python -m vcmi_mapgen.cli crop --at 5,138 --tiles-around 20 "out/Daring Throne (1029)/surface.png"
make check
make golden
```

Sprite rendering reads the H3 LOD files from a local VCMI install, found per OS or
through `VCMI_HOME`. The rendering tests skip when those files are absent.

## Rules

- **`Catalog` (`core/catalog.py`) is the only way the core learns about objects.**
  A step receives one `Catalog` in `run` and passes it first to every function that asks
  about an object: `identity_of`, `spec`, `allowed_on`, `candidates`, `decor`,
  `decor_category`, `decor_categories`, `mines_by_resource`, `spells`, `spell_level`, `heroes`, `upgraders`, `garrison`,
  `pile_resource`, `pile_amounts`, `mine_yield`, `pickup_gold`, `terrain_name`, `seat_gift`,
  `dwelling_week`, `dwelling_one`, `context_of`, `exclusion_reason`, `by_context`, `can_roll_late`, `rolls_prize`.
  No module under `core/` imports `vcmi.catalog`. `vcmi/catalog/` is the production source,
  `VcmiCatalog` in `adapter.py`. Its identity, footprint mask, terrain coupling and
  decoration category come from `data/catalog/taxonomy.json` and
  `data/catalog/leaf_meta.json`. `python -m vcmi_mapgen.cli regen-ontology` re-derives
  them from the editor table `objects.txt`. When the pipeline needs something the
  catalog lacks, add a `Catalog` method and extend the ontology behind it. The corpus may inform spatial statistics such as
  density, openness and frequency weights. It never decides object identity, mask or
  category.
- Generated artifacts live in `out/`. Do not copy them into the VCMI `Maps/` folder.
- Farrier generates each `.claude/skills/` folder whose `SKILL.md` says
  `generated_by: farrier`. Edit the library source that `farrier source <file>` prints,
  then run `make agent-install`. The `vcmi-mapgen`, `vcmi-mapgen-maps` and
  `vcmi-mapgen-pipeline` skills live only in this repo, as does every `AGENTS.md`. Edit
  them in place. The root `AGENTS.md` repeats the `vcmi-mapgen` skill and
  `vcmi_mapgen/AGENTS.md` repeats `vcmi-mapgen-maps`, so a change to one goes in both. `[code-review]` in `.agent-checks.toml` configures the `code-review`
  reviewer.
- **A rename or deletion updates the docs in the same change.** When you rename, move or
  delete a module, class, function or CLI subcommand, grep for the old name in the
  `AGENTS.md` files, `README.md`, `docs/architecture.md` and the library skill sources.
  Fix every hit before committing. These files load into every session, so a stale name
  sends the next change toward code that no longer exists.
