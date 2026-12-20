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
(`vcmi-mapgen generate --seed 7 --size 72 --water-mode islands --players 2`)
and rendered with the real H3 sprites, exactly as the VCMI editor shows it.*

The colored discs are the editor's **random-object** sprites: random towns, dwellings,
artifacts, resources and some monsters. VCMI rolls them when the game starts, so two games
on one map differ. Most guards are a fixed creature, and they stay the same.

![Detail: a generated coastline with a random town, roads and a dwelling](https://raw.githubusercontent.com/GabrielCpp/vcmi-mapgen/main/docs/img/vcmi-random-map-detail.png)

## Requirements

- Python 3.12 or later.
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

## Install

Install the package from PyPI:

```bash
pip install vcmi-mapgen
```

For an isolated CLI install, run `uv tool install vcmi-mapgen` or `pipx install vcmi-mapgen`.

## Generate a map

Run `vcmi-mapgen generate`. It writes maps under `out/` in your current working directory:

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

## Development

Clone the [GitHub repository](https://github.com/GabrielCpp/vcmi-mapgen) for source checkouts, `uv` setup, the test suite, and the 159-map corpus data.

## License

The code and the maps it generates are under the MIT License.
[`LICENSE`](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/LICENSE) holds the text.

Two parts of the packaged code follow VCMI's work: the
[`.h3m` loader](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/vcmi_mapgen/vcmi/formats/h3m.py)
re-implements VCMI's loader, and the bundled
[catalog tables](https://github.com/GabrielCpp/vcmi-mapgen/tree/main/data/catalog)
come from VCMI's configuration and the game's data files. VCMI's license may apply to them.

The source repository also holds third-party maps under `data/corpus/` and VCMI reference
sources under `vcmi-h3m-format-reference/` (GPLv2+, see
[`vcmi-h3m-format-reference/LICENSE`](https://github.com/GabrielCpp/vcmi-mapgen/blob/main/vcmi-h3m-format-reference/LICENSE)).
Both directories are excluded from the PyPI package and keep their own licenses on GitHub.
