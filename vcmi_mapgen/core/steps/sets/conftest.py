from vcmi_mapgen.core.model import Footprint, Identity, Role
from vcmi_mapgen.core.placement.prizes import HeldPrize
from vcmi_mapgen.core.steps.sets.slots import Slot

ART = Identity("fakePrize", "x", "fake_prize", Footprint.one(Role.VISIT))


def slot_at(x: int, band: int, effort: int, home: int) -> Slot:
    return Slot(HeldPrize(0, (x, 0), "grass", ART), band, effort, home)
