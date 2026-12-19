# core/placement/

Where an object stands and which tiles it takes. A module here reads `Footprint` and
`PlacedObject` values and returns tiles or placed objects. It knows nothing about steps or the registry.

`stack.py` is where a guard gets its creature and count. Every guard site asks `Stacks.post` for
its stack, and probes the tile with `catalog.guard(level)`, which shares the stack's footprint.

`power.py` prices a prize in army strength: an artifact by its class, a box by its gold, experience
and creatures. An artifact lying on the map draws its guard level from `Stacks.artifact_level`,
which samples the corpus spread of its class capped at `MAX_GUARD_LEVEL`. `keeper.py` reads that
strength against the front guard and gives the artifact a `Keeper` only when the front falls
short. A late prize still keeps `holding(LATE_DAY)` whatever stands in front. For any other
prize `keeper.py` reads the price against the front guard and gives the prize a `Keeper` when
the front falls short. A big prize keeps at least `SPLIT` of its power in its own guard. The front
is a strength, the one `Stacks.ahead` gives for the guard a walking hero meets first, and 0 when
no guard stands there.
