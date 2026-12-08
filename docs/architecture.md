# Technical Direction & Architecture

This document is the spine: *what* the engine is, the *single idea* behind it, and the
*guarantee* it rests on. Read this first.

## 1. The problem, restated

We want to reproduce and adapt hand-made VCMI / Heroes 3 maps. Earlier directions tried to
*predict* object placement from terrain (probabilistic energy fields, DL heatmaps, archetype
scoring, a learned adjacency/lift graph). They all failed the honest test — "given the same
map, reproduce it" — because predicting the exact tile of every object from terrain alone is
information-theoretically impossible from 159 examples.

So the objective was sharpened into something **achievable**:

> Segment a map into same-terrain zones, **record** each zone's object pattern in a
> shape-relative frame, and **replay** it onto a target shape. If the target shape equals the
> shape it was recorded from, reproduce it **exactly**. A different shape gets a principled
> adaptation.

Identity is a *guarantee*, not a hope, because replay is integer-only — it falls out of the
recording when the shape is unchanged.

## 2. The machine: segment → record → replay

```
   real map (.h3m -> maps_json/<name>.json, faithful: terrain + exact-identity objects)
        │
        ▼   ① SEGMENT   core/grid/segment.py segment_level(level)
   same-terrain connected zones; water/rock are barriers (zone_label = -1);
   static feature channel 20 = interior depth (BFS distance-to-boundary)
        │
        ▼   ② RECORD    zone_engine.extract_template(name)
   per zone:  bbox / centroid / mask_rel(sorted) / shape_hash / label
   per object: { purpose, exact_identity, anchor_off=(x-minx, y-miny),
                 canon=(depth, sweep) }            barrier-anchored objects -> absolute bucket
        │
        ▼   ③ REPLAY    zone_engine.rebuild_map(template, target_terrain, identity=…)
   match each template zone to the target zone with the SAME (mask_rel, bbox)
   ├─ same shape  -> place at bbox_min + anchor_off, verbatim identity  ⇒ BIT-EXACT
   └─ larger shape -> the SAME objects at the same relative placement on a larger grid
        │
        ▼   ④ EMIT / INSPECT
   faithful.to_vmap -> editor-loadable .vmap ;  render_editor -> real 32px H3 sprites
```

## 3. The two guarantees

- **Same shape ⇒ bit-exact.** `rebuild --identity --verify` multiset-compares every object
  across both levels and prints `IDENTITY OK: N/N`. Verified 2027/2027 on *All for One*.
  Identity is **never re-rolled** (no subtype resampling), so relational portals and quest
  links survive intact.

- **Larger shape ⇒ same objects, larger grid.** VCMI objects are **fixed-size tile objects**
  — you cannot scale a sprite. So a stretch scales the *grid and object positions* by the
  bbox-affine; the sprites/footprints stay fixed and the empty space between objects grows.
  Constraints honored: rigid gameplay keeps one tile and never overlaps other gameplay;
  decoration keeps its relative spot and may overlap decoration but must not bury gameplay or
  land on a barrier; an untraversable (VCMI-invalid) result is rejected. Zone objects are
  gathered by **footprint overlap**, so a zone's edge rim of mountains and its edge mines come
  with it.

  Rejected alternatives (do not revisit): image-warp / pixel resize (violates fixed-size),
  wall-fill (adds foreign objects), coverage-stretch (does not look the same).

## 4. Rendering is part of the contract

Inspection uses **real editor sprites**, not dots — `render_editor.py` composites 32px H3
sprites from the local LOD files. `_decode_frame` (now in `vcmi/formats/defs.py`) handles all four H3 DEF formats; format
3 (one uint16 offset per 32-px block, row-major) is the subtle one — getting it wrong mangles
every mountain/town/monster. `vcmi_mapgen/render_editor_test.py` guards this: every format
decodes to its header dimensions with real content, all terrain tiles decode, a corpus-wide
sprite sweep passes, the renderer is deterministic, and a golden check confirms the rebuilt
map renders **pixel-identical** to the source (the identity guarantee at the pixel level).

## 5. Where the pieces live

| Stage | Module(s) |
|---|---|
| Faithful data pipeline | `vcmi/formats/h3m.py`, `vcmi_ids.py`, `h3m2vmap.py`, `extract_faithful.py` → `maps_json/` |
| Segment | `core/grid/segment.py` |
| Object catalog | `core/catalog.py` (the `Catalog` port), `vcmi/catalog/adapter.py` (`VcmiCatalog`) |
| Record / replay / stretch | `zone_engine.py` (the CLI), `obj_resolve.py`, `ontology.py` |
| Emit | `faithful.py`, `vmapwrite.py` |
| Render & inspect | `render_editor.py`, `render.py`, `render_editor_test.py` |
| Terrain generation | `core/steps/terrain_gen/` (`places.py`, the place-first model) |
| Corpus statistics | `mine_stats.py`, run as `cli mine-stats`, writes `data/pp/*.json`; `cli audit` checks them |

The `.h3m` corpus is in `data/corpus/h3m/`; the format reference is in `vcmi-h3m-format-reference/`
(notes: [vcmi-h3m-format-reference.md](vcmi-h3m-format-reference.md)); transient outputs go to
the gitignored `out/`.

## 6. The frontier

The foundation (segment, record, bit-exact replay, editor-quality rendering) is done and
verified. Open levers: warping to an arbitrary outline (not just a rectangular stretch — an
oriented-bbox / depth-sweep shape coordinate); running across every zone of every corpus map;
and bridging the recorded zones onto genuinely new generated terrain.

## Guard stacks

Every guard the generator posts is a fixed stack of one named creature. `core/placement/stack.py`
chooses the creature and the starting count from the guard level, the toll in hero-days and
the army curve in `core/priors/army.py`.

A prize carries a price in army strength (`core/placement/power.py`). When its front guard stands
under that price, `core/placement/keeper.py` gives the prize its own `Keeper` guard. A late prize
(`core/placement/late.py`: a relic, a fifth-level scroll, a place that upgrades an army) keeps a guard
that holds it until day 40. The `.vmap` writes
it as the prize's guards, `vcmi.options.payload_of` reads it back, and `claims_of` in
`core/reading/claimed.py` adds the keeper to the toll of each door.
`DoorsStep` weakens the door from a seat's short land to neutral land by up to two levels, and `DoorGuards` carries the levels it dropped.

## Seat accounts

`core/reading/accounts.py` gives each seat a town account, the gold it can have by days 14, 28 and
40 with resources counted as gold and a neutral town as a town hall's pay. `core/planning/seat_plan.py` makes one `SeatPlan`, which the loot step
provides once its guards stand. It forecasts the seat first to each tile within 40 days and sets a factor per seat, from 0.75
to 3, that `core/placement/pile.py` applies to the amount of each resource pile on that land. The
amount travels as a `Pile` payload, which `vcmi.options` writes and `vcmi.load` reads back. `core/reading/hero.py` gives each seat a hero account the same way: the experience, primary
skill points, artifacts and spells of the huts, boxes and places it reaches first, priced in army
strength by `hero_power`. The plan holds it in `SeatPlan.hero` and sets `SeatPlan.owed`, what a seat
under the mean account is owed. `place_seat_huts` in the loot step puts one seer hut of that seat's
colour on its own land, with a treasure artifact it asks for and a `Reward` from `hut_pay`. The plan counts the held prize slots at their fallback artifact (`Forecast.held`, `held_incomes`). A seat that found no room for its hut gets a `Gift` instead: the roads step stands one map event, unseen and open to that seat alone, on the first road tile out of its home that it owns, paying `teach_pay` (skill points and experience, no artifact) of what the seat is owed. `Catalog.seat_gift` names the marker and `vcmi.options` writes its colour list. `core/reading/army.py` gives each seat an army account in army strength: the creature boxes, the joining stacks, the creature banks (`Catalog.bank_army`), the prison armies and the dwellings it reaches first, a dwelling counted at its week of creatures (`Catalog.dwelling_week`, `dwelling_one`, from the `growth` of each creature in `data/catalog/creature_stats.json`). The plan holds it in `SeatPlan.army` and sets `SeatPlan.army_owed`, the gap of a seat to the mean account, from 1000 up to 24000, which `seat_gap` computes for the hero account too. `place_seat_army` in the loot step stands that pay on the seat's own land: pieces whose carrier `army_pay` draws by corpus share, a creature bank from `Catalog.army_banks` paying its expected reward or a box of one creature, each with the own guard `Keepers` gives it, and one `Joiner` stack, a monster that joins any hero for free and does not grow, at most a quarter of what is owed. The dwelling guard of the gameplay step stands at least at the price of the dwelling's week. The
`accounts` subcommand prints the accounts before and after the plan, the army rows and the sum of the three accounts.

The loot step then pays each seat's home town what it still lacks. `core/planning/town_pay.py` reads the town, hero and army rows by days 14, 28 and 40, the town row being what stands on the map plus `scatter_forecast`, the piles the scatter step is still to add counted at the least fill seen. It owes a seat the gap of its town row and army row to half the floor times the best seat's, and of its sum to the floor times the best sum, where the floor is 0.5 for two or three seats, 0.4 for four and 0.33 above. `pay_home_towns` in `core/steps/loot/home.py` turns that into five `TownPay` values on the `Town` payload, on days 8, 15, 22, 29 and 36: resources of the mines the seat lacks, or gold, and creatures of levels 1 to 3 with the dwellings raised. `vcmi.options` writes each pay as a timed town event and `vcmi.export` names the paid seats in the map description. The readers count a pay as `from-pay`, and the `accounts` report shows it beside the floor.
