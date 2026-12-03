"""Mine the complete corpus object inventory from `data/corpus/vmap/*.vmap` without
pre-filtering any purpose or placement context."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from vcmi_mapgen.corpus.inventory import TypeInventory
from vcmi_mapgen.vcmi.formats.vmap import reader as vmap_reader


def mine_inventory(maps_dir: Path) -> dict[str, TypeInventory]:
    """Read every object from every `.vmap` file in ``maps_dir`` and return counts by VCMI
    object type and lowercase animation name."""
    counts: Counter[str] = Counter()
    map_sets: dict[str, set[str]] = {}
    anims: dict[str, Counter[str]] = {}
    for path in sorted(maps_dir.glob("*.vmap")):
        doc = vmap_reader.read(str(path))
        stem = path.stem
        for obj in doc.objects:
            obj_type = obj.type or "<NONE>"
            anim = (obj.animation or "").lower().removesuffix(".def")
            counts[obj_type] += 1
            map_sets.setdefault(obj_type, set()).add(stem)
            anims.setdefault(obj_type, Counter())[anim] += 1
    return {
        t: TypeInventory(
            obj_type=t,
            count=counts[t],
            maps=len(map_sets[t]),
            anims=dict(anims[t].most_common()),
        )
        for t in sorted(counts)
    }
