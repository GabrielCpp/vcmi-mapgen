# Map generator reference

**Reader:** contributors and coding agents maintaining the generator.
**Scope:** this page states the architecture, 15-step pipeline order, stage contracts, and invariants of the current generator. Detailed formulas, thresholds, and sampling rules live in [docs/math/README.md](../math/README.md). Users start at [README.md](../../README.md), [how-it-works.md](../how-it-works.md), and [commands.md](../commands.md). Historical July 2026 notes stay in [marked-point-process-generation.md](marked-point-process-generation.md) and [pp-generator-v5-changes.md](pp-generator-v5-changes.md).

---

## 1. Design invariants

- **`Catalog` owns object identity.** `core/` learns object identity, footprint masks, terrain coupling, and categories only from `Catalog` (`vcmi_mapgen/core/catalog.py`). `VcmiCatalog` (`vcmi_mapgen/vcmi/catalog/adapter.py`) backs it from `data/catalog/taxonomy.json` and `data/catalog/leaf_meta.json`. The command `regen-ontology` rebuilds those tables from `objects.txt`. Import contracts block `core/` from importing `vcmi/`, `corpus/`, or `renderers/`.
- **The corpus supplies priors only.** The 159-map corpus supplies densities, curves, spacing weights, tile tables, and vegetation statistics stored in `data/pp/`.
- **Reachability combines construction, carving, and a final check.** `VegetationStep` reserves passages and keeps open ground connected. Placement carving lifts blocking decor under door cells and refills exposed sides. `PortalStep` rescues cut-off land zones with monolith pairs and runs `check_reach` before continuing.
- **Every random draw uses a seed.** `StepConfig.seed` feeds each stochastic step in `vcmi_mapgen/cli/steps.py`. `GrailStep` takes no seed because it is deterministic. `terrain_gen` hashes `(seed, *parts)` with `blake2b` into `random.Random` in `vcmi_mapgen/core/steps/terrain_gen/streams.py`. Other steps derive XOR-salted integer seeds or string-keyed `random.Random` instances. `vcmi_mapgen/core/steps/gameplay/siting.py` derives a NumPy generator from `self.rng.getrandbits(64)`. `Pipeline` preserves step insertion order. `build_document` sorts player slots by `PLAYER_COLOURS`.

---

## 2. Architecture and data flow

```text
data/corpus/h3m/*.h3m (159 maps)
        |
        v  cli extract-vmap
data/corpus/vmap/*.vmap (159 maps)
        |
        v  cli mine-stats (vcmi_mapgen/corpus/mine/)
data/pp/*.json (31 prior files)
        (four miners also read player counts and town owners from data/corpus/h3m/)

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
```

| Package | Owns |
|---|---|
| `vcmi_mapgen/core/` | `Catalog`, `Pipeline`, `MapState`, grid helpers, placement rules, planning, priors, readings, and all 15 steps |
| `vcmi_mapgen/vcmi/` | `VcmiCatalog`, ontology tables, VCMI config and mod loading, `.h3m`/`.vmap`/`def`/`lod` formats, tiling, export, playability, and install lookup |
| `vcmi_mapgen/corpus/` | Corpus loading, prior serialization, and `mine/` miners writing `data/pp/` |
| `vcmi_mapgen/renderers/` | `PngRenderer`, `territories` renderer, `VmapRenderer`, sprite decoding, and overlays |
| `vcmi_mapgen/cli/` | Argument parsing, `StepConfig`, `build_steps`, output writers, and CLI subcommands |

User-facing outputs and flags live in [commands.md](../commands.md).

---

## 3. Tiling and segmentation

`tile` in `vcmi_mapgen/vcmi/tiles.py` converts terrain grids and road maps into VCMI tile cells using `data/pp/tiler.json`.

`segment_level` in `vcmi_mapgen/core/grid/segment.py` flood-fills same-terrain zones. `TerrainStep` segments from `PlaceMap` labels through `zones_of_labels` in `vcmi_mapgen/core/steps/terrain_gen/levels.py`.

Water (`8`) and rock (`9`) act as segmentation barriers with `zone_label = -1` in `Terrain.is_barrier`.

---

## 4. Pipeline stage contracts

### Terrain (`vcmi_mapgen/core/steps/terrain_gen/`)

`TerrainStep` runs `PlacesTerrain` with a `TerritoryFront` (`shapes` or `planned`, default `shapes`) and a `SurfaceForm` (`topology`, `none`, `normal`, or `islands`, default `topology`). `paint.py` grades surface borders, grows accents, and textures place interiors with Markov sweeps. When `--subterrain` is set, `macro.py` draws level 1 caverns and tunnels with Markov boundary texturing, and `PlacesTerrain` plans Subterranean Gate pairs.

### Vegetation (`vcmi_mapgen/core/steps/vegetation/`)

`VegetationStep` runs before doors and gameplay. `protected_web` (`vcmi_mapgen/core/planning/web.py`) reserves routes and entrance bands. `wall_shares` (`vcmi_mapgen/core/planning/borders.py`) marks wall tiles along closed and deep borders. `seal_borders` (`border_plan.py`) seals remaining closing touches and deep layers. `ZoneCanvas` keeps open ground connected to `prot`, and `VegetationStep` raises `ValueError` if a pocket loses access.

`vcmi_mapgen/cli/steps.py` picks one sampler: `routes` (default), `field`, or `gibbs`. Only `gibbs` reads `data/pp/veg_<terrain>.json`.

### Doors (`vcmi_mapgen/core/steps/doors/`)

`DoorsStep` guards passages between territories while skipping home doors, sealed loot zones, and dead-end treasure places. It posts guards through `Stacks.post` with `allow_random=True`. It caps door levels near player starts, eases doors via `WayOut`, and raises enemy-separating doors so rivals stand at least seven hero-days apart where possible.

On sealed chokepoints, `upgrade_to_garrisons` upgrades selected guards to directional `Garrison` or `QuestBarrier` objects with `allow_random=False`. Flank carving lifts blocking border decor under flank tiles and refills exposed sides with single-cell blocking decor.

### Gameplay (`vcmi_mapgen/core/steps/gameplay/`)

`GameplayStep` runs after vegetation and doors. `Siting` (`siting.py`) places objects using effort and band parity across players, spacing weights, hard-radius exclusion, and footing passes from snug to open. It does not call `intensity_weights`; only `ScatterStep` uses `vcmi_mapgen/core/placement/intensity.py`.

`SitePlacer.carve` (`vcmi_mapgen/core/placement/site.py`) lifts blocking decor under `door_cells` and refills exposed bare sides with blocking decor. `Abundance` (`quota.py`) scales corpus counts, inter-map variance, and per-zone cap variance.

Load-bearing placement contracts:

- **Player towns** place first and fall back to the largest hostable zone when a home fails.
- **Town supply** (`supply.py`) places one sawmill and one ore pit near each player and neutral town, own territory first.
- **Basic resource promise** (`allocate.py`) keeps all six basic resources reachable within 14 hero-days, repairing gaps before and after general placement.
- **Gold mines** take their count from the shared `RESOURCE_MINES` curve plus accent landmarks. They enforce more than eight hero-days from every home and prefer contested placement.
- **Random classes and linkage** (`pick.py`, `economy.py`) favour random towns and random tier 1 through 7 dwellings, and always place tier 0 dwellings as random. Random dwellings carry `sameAsTown` pointing to the nearest town in hero-days.
- **Land banks, prisons, shipyards, landmarks** place directly from corpus quotas and plans. Prisons assign distinct heroes from `catalog.heroes()` and lift excess prisons when heroes run out. Linking shipyards connect players separated by water.

### Guards and Keepers (`vcmi_mapgen/core/placement/`)

`Stacks.post` (`stack.py`) posts calibrated named creature stacks scaled to `starting_strength(level)` deflated by weekly growth, or to an explicit `floor`. When `allow_random=True` and `floor == 0.0` on tiers 1 through 7, 35 percent of posts use `randomMonsterLevel` 1 through 7 and 65 percent use named creature stacks. Calls with `floor > 0` or tiers above 7 always post named stacks.

`Keepers` (`keeper.py`) attach non-deflated guards to valuable or late prizes so late prizes hold until day 40. In `site.py`, every guarded gameplay object with `level > 0` flanks its guard with `Purpose.MINE_SEAL` single-cell blocking decor. `SeaStep` adds no sea guards.

### Downstream steps (steps 5 through 15)

- **`GatedStep`:** seals small one-passage zones behind a Border Gate and guarded Keymaster tent, a `QuestBarrier`, or a two-way monolith pair with a guarded outer partner.
- **`TreasureStep`:** fills gated loot zones and boat-only islands with priced prizes and holds back artifact slots for `SetsStep`.
- **`PortalStep`:** rescues unreachable non-priced zones with guarded two-way monolith pairs and hoard prizes, never linking two player territories. It adds up to one safe same-component one-way pair. It then runs `check_reach` and raises `ValueError` if any required target stays unreachable on foot.
- **`ObeliskStep`:** places up to one obelisk per player at balanced arrival times.
- **`LootStep`:** places artifact Seer Huts and guarded pocket caches, then builds `SeatPlan`. Using 14, 28, and 40-day accounts from `vcmi_mapgen/core/reading/accounts.py`, `SeatPlan` drives pile scaling, seat-bound hero-power Seer Huts, Pandora army boxes and free joiners, and dated `TownPay` home-town deliveries.
- **`SetsStep`:** deals complete artifact sets round-robin into held prize slots and fills leftover slots with fallback artifacts.
- **`ScatterStep`:** places unguarded resource piles outside zones of control using `intensity_weights` and `SeatPlan`, plus open pickups and up to two `WILD_GUARD`s per level.
- **`RemoteStep`:** places guarded landmarks in far free-land runs.
- **`SeaStep`:** dresses water bodies with corpus water decor and sea overlays without sea guards.
- **`RoadsStep`:** lays `PassageRoads` into `map_state.roads`, places `SeatGift` road map events for seats without room for hero-power Seer Huts, and places ground-hole overlays.
- **`GrailStep`:** marks the free land tile with the smallest hero-day gap between the first and last seat.

---

## 5. Export and playability contract

`VmapRenderer.render` (`vcmi_mapgen/renderers/vmap.py`) builds an in-memory `VmapDocument` through `build_document` (`vcmi_mapgen/vcmi/export.py`). It calls `apply_playability` (`vcmi_mapgen/vcmi/players.py`) in place when `state.player_towns` is non-empty. It then writes `<stem>.vmap` once through `VM.write` (`vcmi_mapgen/vcmi/formats/vmap/writer.py`).

`apply_playability` enforces four invariants:

1. **Player slots:** active slots use `canPlay: "PlayerOrAI"` and point `mainTown` at `(x - 2, y - 2, level)` with `generateHero: True`. Unused slots stay disabled. Concrete starts restrict `allowedFactions`; `randomTown` starts set `randomFaction: True` and clear `allowedFactions`.
2. **Town ownership:** each starting town object receives `options["owner"] = pl.id`. `mainTown` alone leaves the town neutral in VCMI.
3. **Teams:** `parse_teams` sets `pl.team` on each active slot and writes multi-player lobby groups into `doc.teams`.
4. **Victory and defeat:** `triggered_events` holds only `standardVictory` (`standardWin`) and `standardDefeat` (`daysWithoutTown` = 7).

---

## 6. Verification

Run `make check` for lint, type checks, import boundaries, and tests. Run `make golden` to check `data/golden.json`, and run `uv run python -m vcmi_mapgen.cli audit` to verify corpus object reachability.

---

## 7. Known limitations

- **No generated rivers.** `vcmi/export.py` passes terrain and roads to `tile_strings` without a river layer.
- **No free wandering heroes.** Only `Prison` objects carry heroes.
- **No multi-step quest chains.** Generated quests cover Border Gate and Keymaster pairs, `QuestBarrier` objects, single-step artifact Seer Huts, and seat-bound hero-power Seer Huts.
- **No faction or level bounds on random dwellings.** Exported random dwellings carry `sameAsTown` and level subtypes (`avrcgen1..7` or `avrcgen0`), without `allowedFactions`, `minLevel`, or `maxLevel` option fields.
