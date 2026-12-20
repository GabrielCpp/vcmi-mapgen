# vcmi-mapgen: a random map generator (RMG) for VCMI and Heroes 3

vcmi-mapgen is a procedural random map generator (RMG) for [VCMI](https://vcmi.eu), the
open-source engine for Heroes of Might and Magic III (HoMM3 / Heroes 3). It runs from the
command line, apart from the random map generator built into VCMI. It writes `.vmap` files
that you can play in VCMI or open in the VCMI map editor.

- **Full maps:** terrain, towns, mines, creature dwellings, guarded treasure, roads and vegetation.
- **Your choice of map:** size, number of players, teams, water or islands, and an underground level.
- **Learned from real maps:** object counts, spacing and terrain follow 159 hand-made Heroes III maps.
- **Repeatable:** the same seed, flags and generator version give the same map.

![Generated 72×72 island map](https://raw.githubusercontent.com/GabrielCpp/vcmi-mapgen/main/docs/img/vcmi-random-map-islands.png)

*A 72×72 two-player island map generated from a single seed
(`generate --seed 7 --size 72 --water-mode islands --players 2`)
and rendered with the real H3 sprites, exactly as the VCMI editor shows it.*

The colored discs are the editor's **random-object** sprites: random towns, dwellings,
artifacts, resources and some monsters. VCMI rolls them when the game starts, so two games
on one map differ. Most guards are a fixed creature, and they stay the same.

![Detail: a generated coastline with a random town, roads and a dwelling](https://raw.githubusercontent.com/GabrielCpp/vcmi-mapgen/main/docs/img/vcmi-random-map-detail.png)

## Requirements

- Python 3.12 or later.
- [`uv`](https://docs.astral.sh/uv/) if you run from a source checkout. `uv run` installs the Python dependencies.
- A local **VCMI install with the Heroes III data files**. The generator
  reads VCMI's configuration files, the game's sprites, and the mods you enable from it.
  It auto-detects the standard per-OS locations:
  Linux flatpak `~/.var/app/eu.vcmi.VCMI/data/vcmi`,
  Linux `$XDG_DATA_HOME/vcmi` (defaulting to `~/.local/share/vcmi`),
  macOS `~/Library/Application Support/vcmi`,
  Windows `Documents/My Games/vcmi`, and
  WSL `/mnt/c/Users/<user>/Documents/My Games/vcmi`.
  Point the `VCMI_HOME` environment variable at the `vcmi` data directory if yours lives elsewhere.
  A command that needs the install and finds none stops with a message
  naming `VCMI_HOME`.

## Generate a map

Install the package from PyPI:

```bash
pip install vcmi-mapgen
```

Or run from a source checkout:

```bash
git clone https://github.com/GabrielCpp/vcmi-mapgen.git
cd vcmi-mapgen
```

After installing from PyPI, run `vcmi-mapgen generate`. It writes maps under `out/` in your current working directory. From a source checkout, run `uv run python -m vcmi_mapgen.cli generate`. It writes maps under `out/` in the repository root.

```bash
# A 72x72 two-player island map, written to out/Stormy Frontier (7)/
vcmi-mapgen generate \
    --seed 7 --size 72 --water-mode islands --players 2

# Two levels: surface and underground, linked by subterranean gates
vcmi-mapgen generate \
    --seed 3 --size 72 --subterrain

# 4 players in two teams
vcmi-mapgen generate \
    --seed 5 --size 108 --players 4 --teams 2v2

# Named "Twin Lakes", written to out/Twin Lakes/ and copied into the VCMI
# install's Maps/pp-gen/ folder, so it shows in the game's map list
vcmi-mapgen generate \
    --seed 9 --size 72 --name "Twin Lakes" --install
```

The map's folder holds the playable `.vmap`, pictures of the map, and records of the run.
Each player slot is wired to its own starting town, and a player wins by defeating every
enemy. Add `--install` to any of these commands to find the map in VCMI's map list.

Without `--name`, `generate` names the map with two random words and its seed, as in
`Stormy Frontier (7)`. The folder, the `.vmap` and the title in the game all carry that
name. The seed and the flags pick the words, so a rerun gives the same name and another
size of the same seed gets its own.

Useful flags: `--size` takes the map's side in tiles (36 is S, 72 is M, 108 is L, 144 is XL),
`--no-water` makes a land-only map, `--mods` adds objects from installed VCMI mods, and
`--ban` keeps objects, creatures, artifacts or spells off the map. `vcmi-mapgen generate --help` lists
the rest.

## More documentation

- [How it works](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/docs/how-it-works.md): how the generator builds places, terrain, vegetation, guards and loot.
- [Commands](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/docs/commands.md): inspect a map, build a map pack, and compare maps with the corpus.

## Repository layout

- `vcmi_mapgen/`: the Python package. It generates, renders and reads maps, and extracts the corpus.
- `vcmi-h3m-format-reference/`: verbatim VCMI C++ sources that document the `.h3m` format.
- `data/`: every map and data file the project keeps.
- `data/corpus/h3m/`: the `.h3m` corpus of 159 real maps, the source data.
- `data/corpus/vmap/`: one `.vmap` per corpus map, regenerable from `data/corpus/h3m/`.
- `data/catalog/`: the VCMI object, creature, artifact and spell tables. `regen-ontology` rebuilds the object and creature ones.
- `data/pp/`: corpus-derived priors and fitted statistics, written by `mine-stats`.
- `data/pockets.txt`: pocket templates bundled with the package.
- `data/golden.json`: the golden map hashes.
- `docs/`: specs, architecture and the VCMI H3M format reference notes.

## Tests

```bash
uv run pytest
```

Covers the sprite renderer (all four H3 DEF formats, decode coverage, renderer
determinism), the point-process sampler (determinism, protected-web
legality), gameplay placement rules, and `.vmap` export contracts. It skips the `slow`
and `golden` markers by default. Tests that need the H3 data files or VCMI config skip
when no VCMI install is present.

## License

The code and the maps it generates are under the MIT License.
[`LICENSE`](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/LICENSE) holds the text.

The maps under `data/corpus/` are the work of their authors. They live in the GitHub
repository as source data, are excluded from the PyPI package, and this license does not
cover them. The files under `vcmi-h3m-format-reference/` come from VCMI, live in the GitHub
repository, and are excluded from the PyPI package. They keep VCMI's license, the GNU
General Public License, version 2 or any later version.
[`vcmi-h3m-format-reference/LICENSE`](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/vcmi-h3m-format-reference/LICENSE)
holds that text.

Two parts of the code follow VCMI's work. `vcmi_mapgen/vcmi/formats/h3m.py` re-implements
VCMI's `.h3m` loader, and the tables under `data/catalog/` are drawn from VCMI's
configuration and from the game's data files. VCMI's license may apply to them.
