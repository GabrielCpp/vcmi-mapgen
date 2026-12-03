"""The late prizes: the ones no seat may hold before day `LATE_DAY`. A relic artifact, a
scroll of a fifth-level spell and a place that upgrades an army win a game that is not yet
decided, so a guard holds each until then."""

from vcmi_mapgen.core.catalog import Catalog
from vcmi_mapgen.core.model import Identity, Payload, Scroll
from vcmi_mapgen.core.placement.stack import Stacks

LATE_DAY = 40
LATE_SPELL_LEVEL = 5


def is_late(catalog: Catalog, kind: str, payload: Payload | None) -> bool:
    """Whether an object of `kind` with `payload` is a late prize."""
    if catalog.artifact_tier(kind) == "relic" or catalog.can_roll_late(kind):
        return True
    if isinstance(payload, Scroll) and catalog.spell_level(payload.spell) == LATE_SPELL_LEVEL:
        return True
    return kind in {i.kind for i in catalog.upgraders()}


def late_guard(catalog: Catalog, stacks: Stacks, ident: Identity) -> int | None:
    """The guard level that holds a late `ident` until `LATE_DAY`, None for any other."""
    if not is_late(catalog, ident.kind, None):
        return None
    return stacks.ladder.holding(LATE_DAY)
