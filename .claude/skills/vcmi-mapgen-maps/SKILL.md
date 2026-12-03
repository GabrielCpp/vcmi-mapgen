---
name: vcmi-mapgen-maps
description: "VCMI maps domain: h3m and vmap formats, object identity from VCMI config and the ontology, footprint masks, the corpus, terrain segmentation, and editor-quality sprite rendering. Load when changing vcmi_mapgen/ code."
metadata:
  name: vcmi-mapgen-maps
  tags: [python, backend, standards]
---

# VCMI maps: the domain

## Layers and variant tables

- `lint-imports` enforces the import layers in `pyproject.toml`, top to bottom: `cli`,
  `renderers`, `corpus`, `vcmi`, `core.steps`, `core.pipeline`, `core.planning`,
  `core.reading`, `core.placement`, `core.grid`, `core.catalog` with `core.priors`, and
  `core.model`. A module imports only from the layers below its own. `core/reading/`
  sits below `core/planning/` because `planning/content.py` counts hops with it.
- `cli/steps.py` holds the variant tables. `SAMPLERS` names the vegetation samplers,
  `SURFACE_FORMS` the surface forms per water mode, and `DEFAULT_VEGETATION` is `routes`.

## Formats and identifiers

- `.h3m` is a real map, a gzip binary. `h3m.parse_file` parses it into an `H3Map` with
  terrain tiles and objects. It handles RoE, AB and SoD only.
- `.vmap` is the editor format, a zip of relaxed JSON. `vcmi/formats/vmap/reader.py` and
  `vcmi/formats/vmap/writer.py` read and write it through a full `VmapDocument` model. The model
  covers header players, teams, victory, defeat, every object, and terrain as VCMI tile
  strings. Its `extra` catch-all lets an unmodelled key round-trip losslessly. `vcmi/export.py`
  puts the `allowedArtifacts` and `allowedSpells` lists in it, each with a `noneOf` list that
  forbids the artifacts and spells of flight the engine could roll.
- A VCMI tile string carries the terrain, then an optional road field and an optional
  river field, each a type prefix, a frame and a mirror. `vcmi.tiles.tile_string` writes
  it and `decode_tile_string` reads it back into a `Cell`. `MapState.roads` round-trips
  through it: `vcmi/export.py` writes each level's roads and `vcmi.load.load_map` reads
  them back. Rivers are not modelled.
- **The corpus** is `data/corpus/vmap/<name>.vmap`, loaded by `corpus.maps.load_corpus_map`
  as a `MapState`, the same type a generated map is.
  `python -m vcmi_mapgen.cli extract-vmap` regenerates it from `data/corpus/h3m/`.
- The internal mask charset tells `'X'` (blocked entrance) apart from `'A'` (walk-on).
  VCMI's own charset cannot, so `vcmi.load.load_map` never reads that distinction back from a
  `.vmap`. It re-derives the mask from `vcmi.catalog.objects.mask_of(animation)` instead.
  `vcmi.formats.vmap.terrain.vcmi_mask` has the details. The file's own mask is the fallback only
  when the ontology has no data for that animation, which is the case for heroes.
- Object identity comes from VCMI's own config: `vcmi.config.VcmiConfig.resolve(obj_class,
  obj_subid)` returns `(type, subtype)`. Never guess a subtype. The C++ format sources
  are in `vcmi-h3m-format-reference/`.
- A visitable object's template needs `visitableFrom`, the 3x3 approach grid, or the
  editor warns "no visitable directions". `vcmi.formats.vmap.terrain.visitable_from` derives it
  from the mask, and `vcmi/export.py` sets it on every exported object. It reads the
  ontology's mask before sealing, so a lasting walk-on object keeps all its directions.
- Vanishing and lasting objects: `Catalog.is_vanish(kind)` is true for a type that leaves
  the map once a hero takes it. `vcmi.catalog.roles.VANISH_TYPES` lists them from VCMI's
  `removable` and `removeObject` configs: pickups, monsters, guards, boats, heroes and the
  scholar. Every other type lasts. `vcmi.catalog.objects.mask_of` seals a lasting
  object's walk-on `'A'` cells with `vcmi.footprint.sealed`, so its visit tile blocks and a
  hero visits it from the tile below. The corpus loads through the same `mask_of`, so
  placement, roads, routes and the corpus readings share one blocking view.
- Footprints: the core never sees a mask string. `core.model.Footprint` holds an object's
  cells as offsets from its bottom-right anchor, each with a `Role`: blocking, entrance,
  visit or overlay. `vcmi.footprint.footprint_of(rows)` decodes the `'B'`, `'X'`, `'A'`
  and `'V'` charset into one, and `mask_rows(fp)` encodes it back for export. Only
  `vcmi/` holds that charset. `core.placement.footprint.anchored_cells(fp, x, y)` expands a footprint
  at a position, and `core.model.footprint(obj)` gives each covered tile with its `Role`.

## Terrain

- `core.model.terrain.Terrain` is the terrain vocabulary the steps use. Compare against its
  members and its `is_water`, `is_barrier` and `is_land` properties, never against a bare
  code such as 8.
- `vcmi.terrain.TERRAINS` maps each `Terrain` to its Heroes III code, VCMI tile prefix and
  name. `name_of(code)` gives the name the catalog keys on. No other module holds a copy of
  those codes, prefixes or names.

## Purposes and resources

- `core.model.purpose.Purpose` names what an object is placed for. Steps compare against
  its members and filter by its groups `VISIT_PURPOSES` and `COUNTED`, never against a bare
  string such as `"GUARD"`.
- `vcmi.catalog.objects.purpose_of_type(type)` answers the purpose of a VCMI object type
  through its class id in `data/catalog/vcmi_types.json`. `regen-ontology` rewrites that
  table from VCMI's config.
- `core.model.resource.Resource` names the eight resources.

## Segmentation

- `TerrainStep` provides `Segmentation(zones, zone_label)` from `terrain_gen/result.py`,
  one zone per place of the `PlaceMap` the places model draws.
  `terrain_gen/levels.py` `segment_places` builds it through
  `core.grid.segment.zones_of_labels`.
- `zone_label` is a `ZoneLabel` grid read `[y][x]`. The entrance and gate geometry in
  `core/planning/entrances.py` reads it. `label_zones(zones)` rebuilds one from
  hand-built zones in tests.
- On the surface, the segmentation comes from the place map: each zone is one
  place grown on the land. Two adjacent places stay two zones even when they
  share a terrain.
- On the underground, `terrain_gen/place_map.py` `flood_places` makes the places, so
  the segmentation is a 4-connected flood fill by terrain type. Water and rock are
  barriers (`Terrain.is_barrier`), with `zone_label` set to -1.
  `core.grid.segment.segment_level(level)` is the same flood fill, which the corpus
  miners call.
- Each zone tile's canonical coordinates are `(depth, sweep)`. Depth comes from the BFS
  distance to the zone boundary, renormalised to the zone's own range. Sweep is the
  tile's angle around the zone centroid.

## Rendering

- `vcmi/formats/defs.py` decodes H3 DEF sprites. `_decode_frame` handles all four
  formats: 0 (raw), 1 (per-line RLE), 2 (per-line typed RLE) and 3 (one uint16 offset
  per 32px block, row-major). A format 3 mistake mangles every mountain, town and
  monster, so format 3 is the main thing `vcmi/formats/defs_test.py` guards. It checks
  that every DEF format decodes to its header size with content, and that known object
  sprites decode.
- `renderers/sprites.py` composites real 32px H3 sprites from the local LOD files.
  With mods enabled, `vcmi/content/sprites.py` `SpriteSource` reads a sprite the base
  game lacks from each mod's `sprites` folder.
  `renderers/sprites_test.py` checks that every terrain tile decodes, the decode
  coverage across corpus sprites, and that rendering is deterministic.
- Every map PNG keeps that 32px tile, so pixel `(32x, 32y)` is the corner of tile `x,y`.
  `cli/crop.py`, the `crop` subcommand, relies on it to cut a PNG to the tiles within
  `--tiles-around` of `--at x,y`. It outlines that tile and saves the piece beside the
  input as `<name>_crop_<x>_<y>_r<n>.png`.
- All of these tests skip when the H3 LOD files are absent.

## History that is not the current design

Until 2026-09-06 the repo held a zone-replay engine. It recorded each corpus zone's
object pattern and replayed it onto a target shape, and it came with `rebuild`,
`extract` and a bit-exact identity check. Commit `4e80daf` deleted it.
`docs/architecture.md` still describes that engine. Read it as history, not as a
description of the generator.

Load `vcmi-mapgen-pipeline` for how the steps are wired together.
