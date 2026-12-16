# vcmi-mapgen

Procedural map generation for [VCMI](https://vcmi.eu) (the open-source Heroes of
Might & Magic III engine), learned from a corpus of 159 real maps. It generates
**playable `.vmap` maps** — terrain, towns, mines, creature dwellings, guarded
treasure, vegetation — that you can open in the VCMI editor and play right away.

![Generated 72×72 island map](docs/img/vcmi-random-map-islands.png)

*A 72×72 two-player island map generated from a single seed
(`cli generate --seed 7 --size 72 --water-mode islands --players 2`)
and rendered with the real H3 sprites, exactly as the VCMI editor shows it.*

The colored discs are the editor's **random-object** sprites: random towns, dwellings,
artifacts, resources and some monsters. VCMI rolls them when the game starts, so two games
on one map differ. Most guards are a fixed creature, and they stay the same.

![Detail: a generated coastline with a random town, roads and a dwelling](docs/img/vcmi-random-map-detail.png)

## How it works

Everything is **learned from real maps** (`data/corpus/h3m/`, 159 classic `.h3m` maps) and
**deterministic** (the same seed, flags and generator version give the same map):

1. **Places.** Place shapes grown on the land at the corpus count and sizes,
   then the homes chosen on them as far apart as the corpus spaces towns, and the
   roles of the rest: treasure grounds and pockets, each with its hop count from
   the nearest home. Each border between two places is closed, gated or
   open. Ocean, islands and an underground level linked by Subterranean Gate
   pairs are optional. The underground splits into territories at the corpus
   count of an underground with no home. Its doors follow the surface rule, and
   each gate counts as one door between the levels.
2. **Terrain.** Each palette region of places takes one dominant terrain, and
   corpus-learned transition bands and accents paint it so coastlines and
   terrain borders look hand-drawn.
3. **Vegetation.** Each region first draws its open ground: near-straight routes
   join its ways in, its doors and waypoints spread over it, with a loop wherever
   the net would walk a pair far past the line. Corpus-weighted trees, rocks and
   lakes then cover the rest at the corpus density. The `--vegetation field`
   option covers a cellular field instead, and `--vegetation gibbs` uses a
   corpus-fitted Gibbs marked point process. A protected walkable web keeps
   every planned passage reachable. A wall between two territories one door apart is one tree line.
   Two doors apart it is 3 tiles thick at side 72, and further apart 4, both
   growing with the map side. A player reads a thin line as one fight away and
   a thick band as the long way round.
4. **Doors.** A monster stands in every door between two territories, its
   level drawn from the corpus door guards. The doors near a home stay weak
   enough that each player still reaches its mines within 14 days. A door into a
   sealed loot room or a dead-end treasure place stays open.
5. **Gameplay.** Gates, towns, mines, shipyards, dwellings, banks and shrines
   settle with their backs against the vegetation. The whole map holds each kind
   of object at a count drawn around its corpus curve for the map's land and
   players, as widely as the corpus maps of its size vary. `--density` scales the curve,
   `--spread` scales the variation between maps, and `--zone-spread` lets one
   zone hold more than its area share. A player whose land reaches no rival gets a
   shipyard that sails to the rival's land. Each player should reach a mine of
   each basic resource within 14 hero-days, and the step log warns when one
   cannot. A gold mine stands at least 8 hero-days from every home. Where the walk
   is shorter, as on a small map, its guard grows until the fight makes up the
   difference. Each kind of object sits at the corpus effort from home, stretched
   with the map's land so a large map spreads its towns and high dwellings out,
   and the players reach the same count of it band by band, within one or two.
   Reward value and guard level follow each place's hop count from home.
6. **Loot.** Unguarded scatter along routes, and guarded caches in pockets with a
   monster on the mouth. Guard level scales with the guarded value. A seat under the mean army account is paid on its own land with creature banks and creature boxes, drawn by their corpus share, and one stack that joins any hero for free. Half the prisons hold a hero who brings an army.
7. **Roads.** Roads link the towns through the planned passages. A seat with no room for its seer hut gets a map event on its road that pays it alone.

## Requirements

- [`uv`](https://docs.astral.sh/uv/) — run everything through `uv run`; it
  installs the Python dependencies.
- A local **VCMI install with the Heroes III data files** — the generator
  reads the game's object definitions and sprites from it. The standard per-OS locations
  are auto-detected (Linux flatpak `~/.var/app/eu.vcmi.VCMI/data/vcmi`, Linux
  `~/.local/share/vcmi`, macOS `~/Library/Application Support/vcmi`, Windows
  `Documents/My Games/vcmi`); point the `VCMI_HOME` environment variable at the
  `vcmi` data directory if yours lives elsewhere.
  A command that needs the install and finds none stops with a message
  naming `VCMI_HOME`.

## Generate maps

```bash
# One 72x72 two-player island map -> out/Stormy Frontier (7)/ holds the playable
# Stormy Frontier (7).vmap, surface.png, territories.png, overlays.png, run.json, topology.json and decisions.jsonl (each player slot is
# wired to its own starting town, so the map is playable immediately — victory:
# defeat all)
uv run python -m vcmi_mapgen.cli generate \
    --seed 7 --size 72 --water-mode islands --players 2

# Two levels: surface + underground, linked by subterranean gates; the folder
# also holds underground.png and territories_underground.png
uv run python -m vcmi_mapgen.cli generate \
    --seed 3 --size 72 --subterrain

# 4 players in two teams
uv run python -m vcmi_mapgen.cli generate \
    --seed 5 --size 108 --players 4 --teams 2v2

# Named "Twin Lakes", written to out/Twin Lakes/ and copied into the VCMI
# install's Maps/pp-gen/ folder, so it shows in the game's map list
uv run python -m vcmi_mapgen.cli generate \
    --seed 9 --size 72 --name "Twin Lakes" --install
```

Without `--name`, `generate` names the map with two random words and its seed, as in
`Stormy Frontier (7)`. The folder, the `.vmap` and the title in the game all carry that
name. The seed and the flags pick the words, so a rerun gives the same name and another
size of the same seed gets its own.

`generate` empties the map's folder before it writes, so a rerun leaves no file from an
earlier run. `run.json` records the seed, the size and every flag of the run.
`topology.json` records each level's planned topology under `levels`: the realised place adjacency,
the territory of each zone, the owner of each territory, and each door with its zones,
territories, owners and tiles. Each door also records its guard: the tile, the creature level
and the levels the rival cut raised it by. `rivals` lists the enemy pairs the cut left closer
than seven hero-days, with their days and the reason: sea, portal, no land door, a capped
door or a door at the top level. `--teams` decides who counts as an enemy.

`generate` reads its corpus statistics from `data/pp/` and never loads a corpus map. After a
change to `data/corpus/vmap/` or to a statistic's code, rebuild the files:

```bash
uv run python -m vcmi_mapgen.cli mine-stats
uv run python -m vcmi_mapgen.cli mine-stats --only markov tiler
```

A missing file stops `generate` with an error that names `mine-stats`.

Four corpus tools run through the same CLI:

```bash
uv run python -m vcmi_mapgen.cli audit
uv run python -m vcmi_mapgen.cli extract-vmap
uv run python -m vcmi_mapgen.cli corpus-match --seeds 1 2 3 --size 48
uv run python -m vcmi_mapgen.cli readings --seeds 1 2 3 4 5 6 7 8 9 10 --size 72
```

`audit` lists the corpus objects the generator cannot reproduce, and exits non-zero when there
is one. `--densities` prints the per-terrain gameplay densities instead. `extract-vmap` rebuilds
`data/corpus/vmap/` from `data/corpus/h3m/`. `corpus-match` compares where gameplay
objects sit in corpus zones and in generated zones. `readings` generates maps and prints
the map-math 8 readings beside the corpus median and quartiles. The corpus side holds the
maps of the generated side, or of every side when none shares it, with the generated
player count. When fewer than 5 maps share that count, the nearest player counts join
until they reach 5. The report names the player counts and the map count it reads, and
flags each generated median below or above the quartiles. Each seed's line puts its
resource mines and towns beside their corpus curves. It then counts the players whose way
out repeats a rare resource before meeting every one, and the share of rare mines with one
of their resource within 10 tiles. Last come the gold mines, those within 8 days of a home
and those no enemy reaches within 3 days of the first player. The line ends with the
share of repeated visitables with a copy of their kind within 10 tiles and within 6. The
same two shares appear as rows beside the corpus spread. Its territory rows
compare the zones per player and per neutral territory, the doors per territory pair
and the guard level at a door. They also compare the territory count, the loops the
doors close, and the door hops between two territories that come within a 24th of the
map side. Then come the share of those close pairs more than 2 doors apart or cut off,
and the share no door joins directly. Last, for each distance from 2 to 5 tiles between
two territories' nearest tiles, the share of the pairs that far apart a door joins.

`inspect` prints what the readers see on one map. The map is a `.vmap` from any folder
(`--vmap`), a corpus map by name (`--corpus`), or a seed generated in memory with the
`generate` flags (`--seed`), which writes no file.

```bash
# The terrain, objects, place and guard of one tile, and whether a hero may stand on it
uv run python -m vcmi_mapgen.cli inspect --corpus "All for One" tile 23,8

# Every object within 4 tiles, with its mask and its visit tiles
uv run python -m vcmi_mapgen.cli inspect --vmap "out/Twin Lakes/Twin Lakes.vmap" near 30,30 --radius 4

# The cheapest hero route from Red's home town to Blue's, its hero-days and every
# guard on the way; --verbose lists the tiles
uv run python -m vcmi_mapgen.cli inspect --seed 25 --size 72 route P0 P1 --verbose

# Each territory with its owner, zones and doors, the links, and an ASCII map
uv run python -m vcmi_mapgen.cli inspect --corpus "All for One" territories
```

A route end is a tile `x,y` or a player `P0`, `P1` and so on, which stands for that
player's home town. `--level 1` reads the underground.

`crop` cuts a rendered map PNG down to the tiles around one tile and outlines that tile.
It saves the piece beside the input as `<name>_crop_<x>_<y>_r<n>.png`, or at `--out`.

```bash
uv run python -m vcmi_mapgen.cli crop --at 5,138 --tiles-around 20 "out/Daring Throne (1029)/surface.png"
```

### Build a map pack

`pack` fills a numbered line-up of maps and writes them as one VCMI mod folder. It tries up to
`--attempts` seeds per slot and keeps the first map that passes the gate. The gate has two
judges. The reading judge adds each seat's town, hero and army accounts into its development.
It checks that the weakest seat's development stays at least a floor of the strongest seat's
on days 14, 28 and 40, and that every seat reaches wood and ore within 14 days. The floor
follows the seat count: 0.5 for 2 and 3 seats, 0.4 for 4 seats and 0.33 for more. `--fair`
sets one floor for every seat count instead. The line-up asks for no `islands` maps. The play
judge runs an AI-only game to day `--days` through the arena runner. A game that stops early
with every seat standing fails the map. A game that loses a seat is played a second time, and
the map fails when the same seat is beaten or without a town in both games.
A slot with no passing map stays empty and the summary names it. A rerun skips the slots it
kept and the slots that used all their seeds. A higher `--attempts` continues an empty slot
with new seeds. Each map's description holds the project link, the generator version and the
`generate` flags that rebuild it.

```bash
uv run python -m vcmi_mapgen.cli pack --sizes 36 --count 7 --jobs 4 --no-play --out out/map-pack-probe
```

`--arena` (or `VCMI_ARENA`) names the arena runner, which needs Docker. `--no-play` skips the
play judge and the mod record says so.

## Map

- `vcmi_mapgen/`: the Python package. It generates, renders and reads maps, and extracts the corpus.
- `vcmi-h3m-format-reference/`: verbatim VCMI C++ sources that document the `.h3m` format.
- `data/`: every map and data file the project keeps.
- `data/corpus/h3m/`: the `.h3m` corpus of 159 real maps, the source data.
- `data/corpus/vmap/`: one `.vmap` per corpus map, regenerable from `data/corpus/h3m/`.
- `data/catalog/`: the VCMI object tables, written by `cli regen-ontology`.
- `data/pp/`: corpus-derived priors and fitted statistics, written by `cli mine-stats`.
- `data/golden.json`: the golden map hashes.
- `docs/`: specs, architecture and the VCMI H3M format reference notes.

## Tests

```bash
uv run pytest
```

Covers the sprite renderer (all four H3 DEF formats, decode coverage, renderer
determinism), the point-process sampler (determinism, protected-web
legality), gameplay placement rules, and `.vmap` export contracts. Tests that
need the H3 data files skip when no VCMI install is present.

## License

The code and the maps it generates are under the MIT License. `LICENSE` holds
the text.

The maps under `data/corpus/` are the work of their authors. They are kept here
as source data and this license does not cover them. The files under
`vcmi-h3m-format-reference/` come from VCMI and keep VCMI's license, the GNU
General Public License, version 2 or any later version.
`vcmi-h3m-format-reference/LICENSE` holds that text.

Two parts of the code follow VCMI's work. `vcmi_mapgen/vcmi/formats/h3m.py` re-implements
VCMI's `.h3m` loader, and the tables under `data/catalog/` are drawn from VCMI's
configuration and from the game's data files. VCMI's license may apply to them.
