# Feature request for vcmi/vcmi: a hook for another random map generator

Status: draft, not posted. VCMI's CONTRIBUTING file asks that a non-trivial feature be raised
on their Discord or in an issue before any code. GitHub Discussions is not enabled on
vcmi/vcmi, so the post below is shaped as an issue with their feature request template
(label `enhancement`). The same text works as a Discord message.

Before posting: push `main`, so the linked repository shows the MIT license and the code the
post describes. The map pack the post names is built locally and is not published. Its
numbers below are those of 2026-12-02.

## Title

Let another generator supply the map of a random game

## Body

**Describe your proposal**

I wrote a random map generator for VCMI that lives outside the engine. I would like to know
whether you would accept a small hook that lets a generator other than the built-in one
supply the map of a new random game. I am asking before I write any engine code.

The generator is called vcmi-mapgen. It is written in Python. It learns its statistics from
159 of the original game's maps: how many objects of each kind a land holds, how strong the
guards are, how far a mine stands from a town, what shapes the land takes. It writes a
playable `.vmap` with terrain, towns, mines, dwellings, guarded treasure, roads and
vegetation. It uses no template. The same seed always gives the same map. It reads object
identity from the installed VCMI configuration, so enabled mods can be part of a map.

The proposal has two steps.

1. A place to choose the generator. Today a new random game builds its map in one place:
   `CGameState::initNewGame` constructs `CMapGenerator` and calls `generate()`. I propose
   that this place asks the chosen generator for the map. The built-in generator stays the
   default, and nothing changes for a player who chooses nothing.
2. A first generator behind that hook, as a bridge. The engine runs an external program
   with the game's options (size, players, water, underground, seed) and loads the map file
   the program writes. As far as I can tell the host builds the map once and the clients
   receive the finished state, so only the host needs the program.

The bridge has clear limits. It needs a Python runtime, so it is desktop only. Android and
iOS would need a C++ port of the generator. A port is months of work, and I would only start
it against an interface you want.

My questions:

- Would you take such a hook at all?
- What shape should it have: a generator a mod declares, a launcher setting, or something
  else?
- Is an external process acceptable, or only a generator compiled into the engine?
- The random map screen is built around templates. Where should a generator that uses no
  template fit in it?

**Additional context**

- Repository: https://github.com/GabrielCpp/vcmi-mapgen. The code and the generated maps are
  under the MIT license. Two parts follow VCMI's own work, the `.h3m` reader and the object
  tables, and the README says VCMI's license may apply to them.
- Renders of generated maps are in the repository under `docs/img/`.
- I am preparing a map pack as a map mod, so you can judge the maps in the game without
  running any Python. Each map carries its seed and the generator version in its
  description, so a bug report can be replayed. I will propose it to `vcmi-mods-repository`
  as a separate step.
- Every map in the pack passes three checks. The weakest player's towns, heroes and army
  together must reach a set share of the strongest player's on days 14, 28 and 40. Every
  player must reach a sawmill and an ore pit within 14 days. An AI-only game must run to
  day 28 without a crash. When that game beats a player, a second game is played, and the
  map is dropped when the same player is beaten in both.
- Each slot of the pack gets one seed. A map that fails a check is dropped and never drawn
  again. Today 134 of 200 slots pass: 29 of 50 at S, 37 at M, 40 at L and 28 at XL, with 2
  to 8 players, with and without water and an underground level.
- Known gaps: the pack holds base game content only. At H, XH and G the first map of each
  size passed the checks, and the pack holds none of them yet, because a large map with a
  sea takes hours to generate. On a small map with many players, the AI-only game often
  beats one player within the first month, and I am still working on that.
