# The PP map generator: full solution reference

**Status:** living reference for the 15-step pipeline (2026-12).
**Scope:** this document describes the current map generator, its layer contracts, and its invariants. Historical July 2026 design notes live in [marked-point-process-generation.md](marked-point-process-generation.md). The July 2026 v5 change record lives in [pp-generator-v5-changes.md](pp-generator-v5-changes.md).

**Demo commands:**

```bash
uv run python -m vcmi_mapgen.cli generate --seed 7 --size 72 --players 4 --teams 2v2
uv run python -m vcmi_mapgen.cli generate --seed 7 --size 144 --players 4 --teams 2v2
uv run python -m vcmi_mapgen.cli generate --seed 7 --size 72 --subterrain --install
uv run python -m vcmi_mapgen.cli regenerate --all --jobs 4
uv run python -m vcmi_mapgen.cli pack --sizes 36 --count 7 --jobs 4 --no-play --out out/map-pack-probe
```

The old `vcmi_mapgen.pp_map` and `vcmi_mapgen.zone_engine` entrypoints no longer exist. `pack` replaces `--batch` for curated multi-map sets.

---

## 1. What it produces

The generator builds a playable Heroes III map for VCMI from one integer seed and its flags.

- **Terrain:** `PlacesTerrain` grows place shapes with optional seas, islands, topology-carved water, and an optional underground level joined by Subterranean Gates.
- **Vegetation:** `VegetationStep` places blocking trees, rocks, and ponds through `routes`, `field`, or `gibbs` before doors and gameplay run.
- **Doors:** `DoorsStep` guards territory passages and upgrades sealed chokepoints to directional garrisons or quest barriers.
- **Gameplay objects:** `GameplayStep` places towns, mines, dwellings, banks, visitables, shipyards, prisons, and accent landmarks.
- **Gated and treasure regions:** `GatedStep` seals small one-passage zones behind Border Gates, Quest Barriers, or monolith pairs. `TreasureStep` fills gated loot zones and boat-only islands with priced prizes.
- **Portals and obelisks:** `PortalStep` rescues cut-off land zones with two-way monolith pairs and adds up to one safe one-way pair. `ObeliskStep` places up to one obelisk per player at balanced arrival times.
- **Loot and fairness:** `LootStep` places artifact Seer Huts, guarded pocket caches, and seat compensation. `SetsStep` deals complete artifact sets into held prize slots.
- **Scatter, remote, sea, roads, grail:** `ScatterStep` adds unguarded resource piles, open pickups, and up to two wild guards per level. `RemoteStep` populates far free-land runs. `SeaStep` dresses water bodies with decor and overlays. `RoadsStep` lays roads, road gift events, and ground holes. `GrailStep` marks the most contested free tile.
- **Playability:** `apply_playability` wires player slots, owned start towns, teams, and standard victory conditions into the exported `.vmap`.
- **Outputs:** `generate` writes `run.json`, `topology.json`, `decisions.jsonl`, PNG renders, and `<stem>.vmap` inside `out/<stem>/`.

Each seed produces the same output for the same flags and generator version. The test suite collects 1,658 tests under `uv run python -m pytest`.

---

## 2. Design principles

1. **Learn statistics from the corpus and take identities from `Catalog`.**
   The 159-map corpus supplies densities, curves, spacing priors, and tile statistics. `Catalog` in `vcmi_mapgen/core/catalog.py` is the only source of object identity, footprint mask, terrain coupling, and category inside `core/`. `VcmiCatalog` in `vcmi_mapgen/vcmi/catalog/adapter.py` backs `Catalog` from `data/catalog/taxonomy.json` and `data/catalog/leaf_meta.json`. The command `regen-ontology` rebuilds those tables from the editor's `objects.txt`. Import contracts block `core/` from importing `vcmi/`, `corpus/`, or `renderers/`.

2. **Fit statistics where the corpus carries signal and enforce gameplay rules explicitly.**
   Corpus priors in `data/pp/` hold counts, curves, spacing weights, transition tables, and vegetation statistics. Gameplay rules assert reachability, supply mines beside each town, gold mine distance bounds, and rival separation of at least seven hero-days.

3. **Build reachability constructively and verify it at the boundary.**
   `protected_web` reserves passages and routes during vegetation. `wall_shares` and `seal_borders` enforce wall thickness between territories. `VegetationStep` fails fast if a pocket loses access. Placement carving lifts blocking decor under door cells and refills exposed sides. `PortalStep` rescues water- or rock-separated zones with monolith pairs and runs `check_reach` before finishing. The old `g2_repair` loop no longer exists.

4. **Seed every random draw per step.**
   No wall clock or unseeded randomness enters generation. `StepConfig.seed` feeds each stochastic step in `vcmi_mapgen/cli/steps.py`. `GrailStep` takes no seed because it is deterministic. `terrain_gen` derives `random.Random` instances with `blake2b` hashes in `vcmi_mapgen/core/steps/terrain_gen/streams.py`. Other steps derive XOR-salted integer seeds or formatted string seeds. `vcmi_mapgen/core/steps/gameplay/siting.py` derives a seeded NumPy generator from `self.rng.getrandbits(64)`.

5. **Match H3 mapmaking conventions with calibrated guards.**
   Most towns and dwellings use random classes. `Stacks.post` posts calibrated named creature stacks 65 percent of the time and `randomMonsterLevel` 1 through 7 only 35 percent of the time when `allow_random=True` and `floor == 0` on tiers 1 through 7. Calls with `floor > 0` or tiers above 7 always post named stacks. `Keepers` protect high-value and late prizes.

---

## 3. Architecture and data flow

```text
data/corpus/h3m/*.h3m (159 maps)
        |
        v  cli extract-vmap
data/corpus/vmap/*.vmap (159 maps)
        |
        v  cli mine-stats (vcmi_mapgen/corpus/mine/)
data/pp/*.json (31 prior files)
        (player counts and town owners for four miners also read data/corpus/h3m/)

seed + StepConfig -> cli/steps.py build_steps -> core/pipeline.py Pipeline.run
  1.  terrain     TerrainStep      places, water, surface paint, optional underground
  2.  vegetation  VegetationStep   routes / field / gibbs sampler, protected web, border seals
  3.  doors       DoorsStep        door guards, rival cut, garrisons, quest barriers
  4.  gameplay    GameplayStep     towns, mines, dwellings, banks, visitables, shipyards, prisons
  5.  gated       GatedStep        sealed one-passage zones behind gates, barriers, monoliths
  6.  treasure    TreasureStep     prizes in gated loot zones and boat-only islands
  7.  portal      PortalStep       two-way rescue portals, one-way pair, check_reach gate
  8.  obelisk     ObeliskStep      balanced obelisk placement
  9.  loot        LootStep         artifact Seer Huts, pocket caches, SeatPlan compensation
  10. sets        SetsStep         complete artifact sets in held prize slots
  11. scatter     ScatterStep      intensity-weighted resource piles, open pickups, wild guards
  12. remote      RemoteStep       guarded landmarks in far free-land runs
  13. sea         SeaStep          water decor and sea overlays
  14. roads       RoadsStep        passage roads, road gift events, ground holes
  15. grail       GrailStep        grail marker on the most contested free tile
        |
        v  renderers + cli writers -> out/<stem>/
  run.json, topology.json, decisions.jsonl
  territories.png, territories_underground.png (if --subterrain)
  surface.png, underground.png (if --subterrain), overlays.png
  <stem>.vmap  (optional copy to <VCMI_HOME>/Maps/pp-gen/<stem>.vmap with --install)
```

**Package inventory:**

| Package | Role |
|---|---|
| `vcmi_mapgen/core/` | `Catalog` port, `Pipeline`, `MapState`, grid algorithms, placement rules, planning, priors, readings, and all 15 steps |
| `vcmi_mapgen/vcmi/` | `VcmiCatalog`, ontology tables, VCMI config and mod loading, `.h3m`/`.vmap`/`def`/`lod` formats, tiling, export, playability, and install lookup |
| `vcmi_mapgen/corpus/` | Corpus loading, prior serialization, and `mine/` miners feeding `data/pp/` |
| `vcmi_mapgen/renderers/` | `PngRenderer`, `territories` renderer, `VmapRenderer`, sprite decoding, and overlays |
| `vcmi_mapgen/cli/` | Argument parsing, `StepConfig`, `build_steps`, `generate`, `regenerate`, `inspect`, `pack`, `audit`, `mine-stats`, `extract-vmap`, and reports |

All 17 legacy top-level modules (`pp_map.py`, `zone_engine.py`, `macro_topo.py`, `pp_stats.py`, `pp_sample.py`, `pp_gameplay.py`, `pp_pickup.py`, `ontology.py`, `obj_resolve.py`, `faithful.py`, `vmapwrite.py`, `render_editor.py`, `markov_terrain.py`, `zone_field.py`, `zone_skeleton.py`, `mapeval.py`, and `test_pp.py`) have been removed.

---

## 4. Terrain (`vcmi_mapgen/core/steps/terrain_gen/`)

`TerrainStep` runs `PlacesTerrain` with a `TerritoryFront` and a `SurfaceForm` chosen by `vcmi_mapgen/cli/steps.py`.

1. **Front modes (`--front`).**
   `shapes` runs `ShapesFirst` as the default. It grows place shapes first and groups them into territories. `planned` runs `PlannedFront`. It borrows one corpus map arrangement and cuts places inside each territory.
2. **Water modes (`--water-mode`).**
   `topology` is the default and uses `TopologyForm` with coast sway amplitudes `2.0` for `shapes` and `4.0` for `planned`. `none`, `normal`, and `islands` use `NoiseForm` in `macro.py`. `normal` uses a noise cell of `max(6, min(W, H) // 5)`. `islands` uses `max(4, min(W, H) // 10)`.
3. **Surface painting (`paint.py`).**
   Surface generation does not call `texture_boundaries`. `paint_places` grades inter-place borders with `MAX_HALF_DEPTH = 3`, grows accents, and runs `SWEEPS = 3` Gibbs sweeps of `MarkovTables.chain4` from `markov_places` inside place interiors.
4. **Underground (`--subterrain`).**
   Level 1 runs `macro.generate` with cavern and random-walk corridor masks plus `texture_boundaries` at `BAND = 2`. `PlacesTerrain` splits seats across levels, houses underground seats, plans Subterranean Gate pairs, and carves entrance sites with `UNDERGROUND_ENTRANCE_W = 1`.
5. **Growth constants.**
   `macro.py` keeps `MIN_ZONE_AREA = 40` for target-area sampling and `JITTER = 1.4` for Dijkstra growth noise. `levels.py` uses `MIN_ZONE_AREA = 25` as a sliver warning threshold. `planned.py` uses `JITTER = 0.03` on unit-square sites.

---

## 5. Tiling and segmentation

`tile` in `vcmi_mapgen/vcmi/tiles.py` converts terrain grids and road maps into VCMI tile cells. It reads corpus-learned autotile tables from `data/pp/tiler.json`.

`segment_level` in `vcmi_mapgen/core/grid/segment.py` flood-fills same-terrain zones. `TerrainStep` uses `segment_places` in `vcmi_mapgen/core/steps/terrain_gen/levels.py`, which builds zones from `PlaceMap` labels through `zones_of_labels`.

Water (`8`) and rock (`9`) remain segmentation barriers with `zone_label = -1` in `Terrain.is_barrier`.

---

## 6. Vegetation and protected web (`vcmi_mapgen/core/steps/vegetation/`)

Vegetation runs second, before `DoorsStep` and `GameplayStep`.

### 6.1 Protected web and border walls

`protected_web` in `vcmi_mapgen/core/planning/web.py` reserves the walkable skeleton and planned entrance bands inside each zone. `wall_shares` in `vcmi_mapgen/core/planning/borders.py` computes wall tiles along closed or deep territory borders. `grow.py` removes entrance bands and forbidden tiles from the border set. `seal_borders` in `vcmi_mapgen/core/steps/vegetation/border_plan.py` seals remaining closing touches and deep border layers.

`ZoneCanvas` in `canvas.py` and `connect.py` keep open ground connected to `prot`. `VegetationStep` checks for walled-off islands and raises `ValueError` if one appears.

### 6.2 Samplers (`--vegetation`)

`vcmi_mapgen/cli/steps.py` selects one of three samplers.

- `routes` (`RoutesSampler`) is the default. It keeps open bands along near-straight routes joining entrances and waypoints, then fills the rest with blocking decor.
- `field` (`FieldSampler`) covers regions with a cellular field.
- `gibbs` (`GibbsSampler`) runs the corpus-fitted Gibbs marked point process.

Only `gibbs` uses the fitted statistics in `data/pp/veg_<terrain>.json`. It keeps `COX_CELL = 7`, `RINT = 2`, `SAT = 2`, `STEPS_PER_TILE = 40`, `STACK_CAP = 2`, and target `veg_blocked_frac`. `ATTRACT` no longer exists. `BORDER_W = 2.5` biases growth along territory walls and rims instead.

---

## 7. Doors (`vcmi_mapgen/core/steps/doors/`)

`DoorsStep` guards passages between territories after vegetation seals the walls. It skips home doors, sealed loot zones, and dead-end treasure places.

It posts guards through `Stacks.post` with `allow_random=True`. It caps door levels around player starts, eases doors via `WayOut`, and raises enemy-separating doors in `cut_rivals` so enemies stand at least seven hero-days apart where possible.

On sealed chokepoints, `upgrade_to_garrisons` replaces guards with directional `Garrison` objects (`GARRISON_SHARE = 0.65`, max `MAX_GARRISONS_PER_LEVEL = 3`, levels 2 through 7, `allow_random=False`) or `QuestBarrier` objects (`QUEST_GUARD_SHARE = 0.40`, max `MAX_QUEST_GUARDS_PER_LEVEL = 1`, `MIN_QUEST_LEVEL = 3`). Flank carving lifts blocking border decor under the flank tiles and refills exposed sides with single-cell blocking decor.

---

## 8. Gameplay (`vcmi_mapgen/core/steps/gameplay/`)

`GameplayStep` runs fourth, after vegetation and doors.

### 8.1 Placement and quotas

`GameplayStep` does not use `intensity_weights`. Only `ScatterStep` calls `intensity_weights`, `theta_covariates`, and `scaled_cap` from `vcmi_mapgen/core/placement/intensity.py`.

`Siting` in `vcmi_mapgen/core/steps/gameplay/siting.py` places objects using effort and band parity across players, spacing weights, hard-radius exclusion, and footing passes from `SnugFooting` to `SidedFooting` to `OpenFooting` to smaller footprints. When an object needs room, `SitePlacer.carve` in `vcmi_mapgen/core/placement/site.py` lifts blocking decor under `door_cells` and refills exposed bare sides with blocking decor.

`Abundance(density=1.0, spread=1.0, zone_spread=0.0)` in `quota.py` scales corpus counts, inter-map variance, and per-zone cap variance. Capped purposes get per-zone area-share caps with a lax overflow pass.

### 8.2 Towns, dwellings, banks, shipyards, prisons, landmarks

- **Player towns** place first. A start moves to the largest hostable zone with at least `TOWN_MIN_AREA = 150` tiles if its home fails.
- **Neutral towns** require `TOWN_ROOM = 238` land tiles within `NEAR = 12`.
- **Random shares** in `pick.py` use `RANDOM_SHARE = 0.7` for towns and `RANDOM_DWELLING_SHARE = 0.8` for tier 1 through 7 dwellings. Tier 0 dwellings always place `random_dwelling(None)`.
- **Dwelling linkage** in `economy.py` links random dwellings to the nearest town in hero-days via `sameAsTown`, exported as `options["sameAsTown"]` in `vcmi_mapgen/vcmi/export.py`. Random dwellings still omit `allowedFactions`, `minLevel`, and `maxLevel` option fields.
- **Land banks** place creature banks, crypts, pyramids, and Dragon Utopias directly from corpus quotas.
- **Prisons** assign distinct heroes from `catalog.heroes()` and lift excess prisons if heroes run out.
- **Shipyards** place planned coastal seaports and add linking shipyards when players cannot reach each other on land.
- **Accent landmarks** in `landmark.py` populate small accent patches of at least `LANDMARK_FLOOR = 20` tiles.

### 8.3 Mine economy

- **Town supply:** `stand_pairs` in `supply.py` places one sawmill and one ore pit within `NEAR = 12` Chebyshev tiles of each player and neutral town, own territory first. Each supply mine takes a level 1 guard (`OWN_GUARD = {"sawmill": 1, "orePit": 1}`). `supply_gaps` warns if either is missing.
- **Basic resource promise:** `keep_promise` in `allocate.py` checks `OWN_MINE_RES` and `BASIC_MINE_RES` (`sawmill`, `orePit`, `alchemistLab`, `sulfurDune`, `crystalCavern`, `gemPond`) before and after general placement. It targets `PROMISE_DAYS = 14` with `PROMISE_GAP = 3` and steps rare cover guards down from `RARE_GUARD = 3` to 0 if needed.
- **Gold mines:** gold count comes from the shared `RESOURCE_MINES` curve plus family share and accent landmarks, not from `towns - 1`. Placement enforces `FAR_FLOOR = 8` hero-days from every home and prefers `CONTEST = 3` hero-days between the first player and the nearest enemy.
- **Abandoned mines:** `ABANDONED_MINE` spawns through accent landmarks and `RemoteStep`, with `MINE_GUARD_LVL["abandoned"] = 5`.
- **Mine flanking:** no vegetation-attraction bonus exists during vegetation. Instead, `site.py` flanks `FLANKED` objects, including mines, with single-cell blocking decor and scores backed tiles higher.

### 8.4 Variety audit

The command `uv run python -m vcmi_mapgen.cli audit` replaces `pp_gameplay --audit`. `audit_inventory` checks every object type in `corpus_inventory.json` against `VcmiCatalog` and `ACTIVE_CONTEXTS`. `audit_variety` checks every land `(purpose, animation)` per level by default across levels 0 and 1. `--densities` prints per-terrain densities, `border_open_frac`, and `guard_frac`.

---

## 9. Guards and Keepers (`vcmi_mapgen/core/placement/`)

`Stacks.post` in `vcmi_mapgen/core/placement/stack.py` posts calibrated named creature stacks for tiers 1 through 7 with `COUNT_MIN = 5` and `COUNT_MAX = 100`. Stack strength scales to `starting_strength(level)` deflated by weekly growth from the opening day, or to an explicit `floor`.

When `allow_random=True` and `floor == 0.0` on tiers 1 through 7, `RANDOM_MONSTER_SHARE = 0.35` posts `randomMonsterLevel` 1 through 7. The other 65 percent posts a named creature stack. Calls with `floor > 0` or tiers above 7 always post named stacks.

`Keepers` in `vcmi_mapgen/core/placement/keeper.py` attach non-deflated `Keeper` guards directly to valuable or late prizes. Late prizes (relics, fifth-level scrolls, army upgrades) carry guards sized to hold until day 40.

In `vcmi_mapgen/core/placement/site.py`, guarded gameplay objects with `level > 0` receive `Purpose.MINE_SEAL` single-cell blocking decor on the four flanking approach tiles around the guard. That rule applies to all guarded gameplay objects, not only mines.

| Guard | Source |
|---|---|
| Door | `DoorsStep` via `Stacks.post(..., allow_random=True)`, eased by `WayOut`, raised by `cut_rivals` |
| Garrison / Quest Barrier | `DoorsStep` directional upgrade, levels 2 through 7, `allow_random=False` |
| Mine | `MINE_GUARD_LVL` (1 for supply, up to 6 for gold, 5 for abandoned) with +1 at 25% for non-supply mines |
| Pocket cache | Mouth guard via `Stacks.post(..., allow_random=True)` plus `Keepers` inside |
| Wild roaming | `ScatterStep`, up to `MAX_WILD_PER_LEVEL = 2` per level at `WILD_GUARD_RATE = 0.0005` |
| Prize keeper | `Keepers` covering prize strength and day-40 holding power |
| Sea | None |

---

## 10. Downstream steps (steps 5 through 15)

- **`GatedStep`:** seals small one-passage zones behind a Border Gate and guarded Keymaster tent, a `QuestBarrier`, or a two-way monolith pair with a guarded outer partner.
- **`TreasureStep`:** fills gated loot zones and boat-only islands with guarded prizes priced by hero effort, holding back artifact slots (`HeldPrize`) for `SetsStep`.
- **`PortalStep`:** rescues unreachable non-priced zones with guarded two-way monolith pairs and hoard prizes, up to `MAX_PORTALS = 8`, never linking two player territories. It adds up to `MAX_ONE_WAY_PAIRS = 1` safe same-component one-way pair. It then runs `check_reach` and raises `ValueError` if any required target remains unreachable on foot.
- **`ObeliskStep`:** places up to one obelisk per player where seats arrive on similar days.
- **`LootStep`:** places up to `MAX_SEER_HUTS = 6` artifact Seer Huts and guarded pocket caches, then builds `SeatPlan`. Using 14, 28, and 40-day accounts from `vcmi_mapgen/core/reading/accounts.py`, `SeatPlan` drives four compensation levers: resource-pile factors from `0.75` to `3.0`, seat-bound hero-power Seer Huts, Pandora army boxes and free joiners, and dated `TownPay` home-town deliveries.
- **`SetsStep`:** deals complete artifact sets round-robin across homes into matching held prize slots and fills leftover slots with fallback artifacts.
- **`ScatterStep`:** places unguarded `RESOURCE_PILE`s outside zones of control using `intensity_weights` and `scaled_cap` scaled by `SeatPlan`, plus blocking `OPEN_PICKUP`s (`OPEN_PICKUP_RATE = 0.0014`) and up to two `WILD_GUARD`s per level.
- **`RemoteStep`:** places guarded landmarks in free-land runs farther than `priors.remote.at(size)` from worthwhile objects.
- **`SeaStep`:** dresses water bodies with corpus water decor and places `SEA_OVERLAY` objects on seas meeting `SEA_ZONE_MIN_AREA`. Sea placement adds no sea guards.
- **`RoadsStep`:** lays `PassageRoads` into `map_state.roads` while lifting conflicting decor and straightening corners. It places `SeatGift` map events on home roads for seats that had no room for hero-power Seer Huts. It also places ground-hole overlays.
- **`GrailStep`:** marks the free land tile with the smallest hero-day gap between the first and last seat.

---

## 11. Playability, export, rendering, CLI, determinism, and tests

### 11.1 Playability and `.vmap` export

Playability is no longer a post-export zip patch. `VmapRenderer.render` in `vcmi_mapgen/renderers/vmap.py` builds an in-memory `VmapDocument` through `build_document` in `vcmi_mapgen/vcmi/export.py`. It calls `apply_playability` in `vcmi_mapgen/vcmi/players.py` when `state.player_towns` is non-empty. It then writes the file once through `VM.write` in `vcmi_mapgen/vcmi/formats/vmap/writer.py`.

`apply_playability` performs four updates:

1. **Player slots:** marks the first N slots `canPlay: "PlayerOrAI"` and points `mainTown` at `(x - 2, y - 2, level)` with `generateHero: True`. Unused slots stay disabled. Concrete starts set `allowedFactions` to the town faction. `randomTown` starts set `randomFaction: True` and clear `allowedFactions`.
2. **Town ownership:** sets `options["owner"] = pl.id` on each starting town object. `mainTown` alone leaves the town neutral in VCMI.
3. **Teams:** accepts `ffa`, `2v2`-style splits, or comma-separated integers via `parse_teams`. It sets `pl.team` on each active slot and populates `doc.teams` with multi-player lobby groups.
4. **Victory and defeat:** overwrites `triggered_events` with `standardVictory` (`standardWin`) and `standardDefeat` (`daysWithoutTown` = 7), with stock victory and defeat icon indices and messages.

### 11.2 Rendering, outputs, and `--install`

`generate` creates and empties `out/<stem>/`. It always writes `run.json` and `decisions.jsonl`. It writes `topology.json`, `territories.png`, and `territories_underground.png` (when `--subterrain` has level 1) if `PlaceMap` is present. The default `png` renderer writes `surface.png`, `underground.png` (when `--subterrain`), and `overlays.png`. The default `vmap` renderer writes `<stem>.vmap`.

`vcmi_mapgen/vcmi/install.py` locates `VCMI_HOME` first. Without `VCMI_HOME`, it searches Windows (`%USERPROFILE%\Documents\My Games\vcmi`), macOS (`$HOME/Library/Application Support/vcmi`), Linux Flatpak (`$HOME/.var/app/eu.vcmi.VCMI/data/vcmi`), XDG (`${XDG_DATA_HOME:-$HOME/.local/share}/vcmi`), and WSL paths. `--install` requires `vmap` in `--renderers` and copies `<stem>.vmap` into `<VCMI_HOME>/Maps/pp-gen/<stem>.vmap`.

See [README.md](../../README.md) and [commands.md](../commands.md) for user-facing examples and sprite preview details.

### 11.3 CLI subcommands

`uv run python -m vcmi_mapgen.cli --help` exposes 17 subcommands: `render-ontology`, `mine-stats`, `audit`, `extract-vmap`, `corpus-match`, `readings`, `effort-report`, `accounts`, `patch-report`, `render-sprites`, `crop`, `regen-ontology`, `generate`, `regenerate`, `inspect`, `pack`, and `render-vegetation`.

`generate` accepts `--seed`, `--size`, `--no-water`, `--players`, `--density`, `--spread`, `--zone-spread`, `--teams`, `--water-mode {none,normal,islands,topology}`, `--front {shapes,planned}`, `--subterrain`, `--overlays`, `--renderers`, `--stop-after`, `--name`, `--install`, `--vegetation {gibbs,field,routes}`, `--mods`, and `--ban`.

### 11.4 Determinism

`StepConfig.seed` seeds every step except deterministic `GrailStep`. `terrain_gen/streams.py` hashes `(seed, *parts)` with `blake2b` into `random.Random`. Other steps use XOR-salted integers or string-keyed `random.Random` instances. `siting.py` derives a NumPy generator from `self.rng.getrandbits(64)`. `Pipeline` runs steps in fixed order and `build_document` sorts player slots by `PLAYER_COLOURS`.

### 11.5 Testing

`uv run python -m pytest --collect-only -q` collects 1,658 tests (1,629 active, 29 deselected by default). The repository gate is `make check` (`make lint` plus `make test`). Golden map hashes are checked by `make golden` against `data/golden.json`.

| Area | Verification entry |
|---|---|
| Full lint, types, import boundaries, tests | `make check` |
| Golden `.vmap` hashes | `make golden` |
| Corpus variety and object reachability | `uv run python -m vcmi_mapgen.cli audit` |
| Slow seed sweep | `make sweep` |
| Corpus placement comparison | `uv run python -m vcmi_mapgen.cli corpus-match` |

Sprite-dependent tests skip cleanly when `VCMI_HOME` has no Heroes III data files.

---

## 12. Historical July 2026 decisions

The original 22-entry v5 decision log covered the retired July 2026 single-file pipeline. Some principles survived: macro structure before texture, corpus priors separated from `Catalog` identities, constructive reachability before verification, and `options.owner` on starting towns. Other v5 mechanisms were replaced: `g2_repair` gave way to `PortalStep` rescue and `check_reach`, post-export patching moved into `VmapRenderer`, `towns - 1` gold quotas moved to curve plus distance rules, `pp_gameplay --audit` became `cli audit`, and `mapeval.py` was removed. Full July 2026 history remains in [pp-generator-v5-changes.md](pp-generator-v5-changes.md).

---

## 13. Known limitations

- **No generated rivers.** `vcmi/export.py` passes terrain and roads to `tile_strings` with no river layer, although `h3m.py` and `tiles.py` decode rivers from corpus maps.
- **No free wandering heroes.** Only `Prison` objects carry heroes.
- **No multi-step quest chains.** Generated quests consist of Border Gate and Keymaster pairs, `QuestBarrier` objects, single-step artifact Seer Huts, and seat-bound hero-power Seer Huts.
- **No faction or level bounds on random dwellings.** Exported random dwellings carry `sameAsTown` and level subtypes (`avrcgen1..7` or `avrcgen0`), without `allowedFactions`, `minLevel`, or `maxLevel` option fields.

Earlier July 2026 limitations no longer apply. The generator now builds underground levels with Subterranean Gates, roads, prisons, portals, Keymaster and Border Gates, Seer Huts, and multi-layer seat-account fairness.
