# core/placement/

Where an object stands and which tiles it takes. A module here reads `Footprint` and
`PlacedObject` values and returns tiles or placed objects. It knows nothing about steps or the registry.

`stack.py` is where a guard gets its creature and count. Every guard site asks `Stacks.post` for
its stack, and probes the tile with `catalog.guard(level)`, which shares the stack's footprint.
