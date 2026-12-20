# Commands beyond `generate`

The [README](../README.md) shows how to generate a map. This page covers the files a run
writes and the tools for inspecting maps, reading the corpus and building a map pack.
`uv run python -m vcmi_mapgen.cli --help` lists every command.

## Files of a run

`generate` writes these files to the map's folder under `out/`:

- `<name>.vmap`: the playable map.
- `surface.png`, `territories.png` and `overlays.png`: pictures of the surface.
- `underground.png` and `territories_underground.png`: the same for a `--subterrain` map.
- `run.json`, `topology.json` and `decisions.jsonl`: the flags, the planned layout, and what
  the loot, treasure, quest, pocket and gameplay steps chose.

`generate` empties the map's folder before it writes, so a rerun leaves no file from an
earlier run. `run.json` records the seed, the size and every flag of the run.
To rebuild one or more maps in `out/` directly from their `run.json`:

```bash
uv run python -m vcmi_mapgen.cli regenerate "out/Stormy Frontier (7)"
uv run python -m vcmi_mapgen.cli regenerate --all --jobs 4
```

`topology.json` records each level's planned topology under `levels`: the realised place adjacency,
the territory of each zone, the owner of each territory, and each door with its zones,
territories, owners and tiles. Each door also records its guard: the tile, the creature level
and the levels the rival cut raised it by. `rivals` lists the enemy pairs the cut left closer
than seven hero-days, with their days and the reason: sea, portal, no land door, a capped
door or a door at the top level. `--teams` decides who counts as an enemy.

## Inspect a map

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

## Build a map pack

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

## Corpus statistics and reports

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
