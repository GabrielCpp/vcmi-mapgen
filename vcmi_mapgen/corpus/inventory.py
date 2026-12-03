"""Save and load `data/pp/corpus_inventory.json`, the unfiltered corpus object inventory."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from vcmi_mapgen.vcmi.formats import json_value as jv

INVENTORY_FILE = "corpus_inventory.json"
INVENTORY_SOURCE = "vcmi_mapgen.corpus.mine.inventory.mine_inventory"


@dataclass(frozen=True, slots=True)
class TypeInventory:
    """One VCMI object type across the corpus: total placements, maps containing it, and
    per-animation counts."""

    obj_type: str
    count: int
    maps: int
    anims: dict[str, int]


def save_inventory(pp_dir: Path, inventory: Mapping[str, TypeInventory]) -> Path:
    """Write ``inventory`` to ``pp_dir / corpus_inventory.json``."""
    pp_dir.mkdir(parents=True, exist_ok=True)
    path = pp_dir / INVENTORY_FILE
    payload = {
        "_source": INVENTORY_SOURCE,
        "_version": 1,
        "types": {
            t: {"count": item.count, "maps": item.maps, "anims": dict(item.anims)}
            for t, item in sorted(inventory.items())
        },
    }
    _ = path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load_inventory(pp_dir: Path) -> dict[str, TypeInventory]:
    """Load ``pp_dir / corpus_inventory.json``."""
    raw = jv.as_object(jv.loads((pp_dir / INVENTORY_FILE).read_text(encoding="utf-8")))
    types = jv.as_object(raw.get("types"))
    out: dict[str, TypeInventory] = {}
    for obj_type, entry in types.items():
        row = jv.as_object(entry)
        raw_anims = jv.as_object(row.get("anims"))
        anims = {k: jv.as_int(v) for k, v in raw_anims.items()}
        out[obj_type] = TypeInventory(
            obj_type=obj_type,
            count=jv.as_int(row.get("count")),
            maps=jv.as_int(row.get("maps")),
            anims=anims,
        )
    return out
