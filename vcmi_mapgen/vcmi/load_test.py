import os
from pathlib import Path

from vcmi_mapgen.core.model import (
    Dwelling,
    Footprint,
    Gift,
    Guard,
    JsonValue,
    Keeper,
    Pile,
    Reward,
    Role,
    Scroll,
)
from vcmi_mapgen.core.model.purpose import Purpose
from vcmi_mapgen.core.model.road import Road
from vcmi_mapgen.core.model.terrain import Terrain
from vcmi_mapgen.vcmi.catalog import objects as ON
from vcmi_mapgen.vcmi.footprint import footprint_of
from vcmi_mapgen.vcmi.formats.vmap.document import PlayerSlot, VmapDocument, VmapObject
from vcmi_mapgen.vcmi.formats.vmap.writer import write
from vcmi_mapgen.vcmi.load import load_map, map_owners
from vcmi_mapgen.vcmi.options import options_of, payload_of
from vcmi_mapgen.vcmi.tiles import TilerTables, tile_strings


def test_load_map_prefers_ontology_mask_over_file_mask(tmp_path: Path) -> None:
    """A known animation (a town) must get the ontology's canonical mask, not whatever
    happened to be written in the file -- this is the mask-correctness fix: a real .vmap's
    template.mask can't distinguish 'X' (blocked entrance) from 'A' (walk-on), so it is
    never trusted for an object the ontology has data for."""
    known_anim = "avctowx0"
    assert ON.has_animation(known_anim), "fixture assumes this animation is in the ontology"
    ontology_mask = ON.mask_of(known_anim)
    assert any("B" in row for row in ontology_mask), "fixture assumes a blocking footprint"

    doc = VmapDocument(
        name="fixture",
        width=5,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 5] * 5],
        objects=[
            VmapObject(
                instance_name="t_1",
                type="town",
                subtype="castle",
                level=0,
                x=3,
                y=3,
                animation=known_anim,
                mask=["A"],  # deliberately WRONG/lossy on-disk mask (as if X had collapsed to A)
            )
        ],
    )
    m = load_map(write(doc, os.path.join(tmp_path, "fixture.vmap")))
    assert m.objs[0].footprint == footprint_of(ontology_mask)
    assert m.objs[0].purpose == Purpose.TOWN


def test_load_map_falls_back_to_file_mask_when_ontology_is_silent(tmp_path: Path) -> None:
    """Heroes' per-portrait animations aren't in objects.txt's ontology catalog at all --
    ON.mask_of would default to a conservative all-blocking ['B'], silently misclassifying
    every corpus hero as blocking. The file's own (unambiguous, no 'B' cell) mask must be
    used instead whenever the ontology has no data for the animation."""
    unknown_anim = "not_a_real_ontology_animation_xyz"
    assert not ON.has_animation(unknown_anim)

    doc = VmapDocument(
        name="fixture",
        width=5,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 5] * 5],
        objects=[
            VmapObject(
                instance_name="h_1",
                type="hero",
                subtype="lordHaart",
                level=0,
                x=1,
                y=1,
                animation=unknown_anim,
                mask=["A"],
            )
        ],
    )
    m = load_map(write(doc, os.path.join(tmp_path, "fixture.vmap")))
    assert m.objs[0].footprint == Footprint.one(Role.VISIT)


def test_load_map_reads_back_each_road_and_its_type(tmp_path: Path) -> None:
    roads = {(1, 2): Road.DIRT, (2, 2): Road.GRAVEL, (3, 2): Road.COBBLESTONE}
    grid = [[Terrain.GRASS] * 5 for _ in range(5)]
    doc = VmapDocument(
        name="roads",
        width=5,
        height=5,
        two_level=False,
        terrain=[tile_strings(grid, TilerTables({}, {}, {}), roads)],
        objects=[],
    )
    m = load_map(write(doc, os.path.join(tmp_path, "roads.vmap")))
    assert m.roads[0] == roads
    assert m.terrain[0][2][2] == Terrain.GRASS


def test_map_owners_ranks_each_owner_in_the_game_s_colour_order(tmp_path: Path) -> None:
    """Defect caught: the owners rank by colour name, blue reads as seat 0, and a hut bound to
    seat 1 pays the wrong player."""

    def town(x: int, owner: str | None) -> VmapObject:
        return VmapObject(
            instance_name=f"t_{x}",
            type="town",
            subtype="castle",
            level=0,
            x=x,
            y=3,
            animation="avctowx0",
            mask=["A"],
            options={"owner": owner} if owner else None,
        )

    doc = VmapDocument(
        name="fixture",
        width=12,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 12] * 5],
        objects=[town(4, "red"), town(8, "blue"), town(11, None)],
        players=[PlayerSlot(id="blue"), PlayerSlot(id="red")],
    )
    path = write(doc, os.path.join(tmp_path, "fixture.vmap"))
    assert map_owners(path) == {(4, 3, 0): 0, (8, 3, 0): 1}


def test_payload_of_reads_what_options_of_wrote() -> None:
    reward = Reward(500, 30, (("pikeman", 4),), Keeper("griffin", 9))
    scrolls = (Scroll("titanBolt", Keeper("angel", 3)), Scroll("titanBolt"))
    gift = Gift(Reward(experience=1500, primary=(0, 0, 1, 0)), 1)
    for payload in (Guard(7), Keeper("angel", 3), reward, Reward(gold=900), gift, *scrolls):
        loaded = payload_of(options_of(payload))
        assert loaded == payload


def test_payload_of_leaves_a_guard_with_no_count_and_an_empty_quest_alone() -> None:
    assert payload_of(options_of(Guard())) is None
    assert payload_of({"quest": {}, "rewardable": {}}) is None
    assert payload_of(None) is None


def test_load_map_reads_an_amount_as_a_pile_on_a_pile_and_a_guard_on_a_monster(
    tmp_path: Path,
) -> None:
    def put(x: int, kind: str, animation: str, amount: int) -> VmapObject:
        return VmapObject(
            instance_name=f"o_{x}",
            type=kind,
            subtype="gold" if kind == "resource" else "angel",
            level=0,
            x=x,
            y=3,
            animation=animation,
            mask=["A"],
            options=options_of(Pile(amount) if kind == "resource" else Guard(amount)),
        )

    doc = VmapDocument(
        name="fixture",
        width=12,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 12] * 5],
        objects=[put(4, "resource", "avtgold0", 12), put(8, "monster", "avwangl0", 12)],
        players=[PlayerSlot(id="red")],
    )
    state = load_map(write(doc, os.path.join(tmp_path, "fixture.vmap")))
    by_x = {o.x: o for o in state.objs}
    assert by_x[4].purpose == Purpose.RESOURCE_PILE and by_x[4].payload == Pile(12)
    assert by_x[8].payload == Guard(12)


def test_load_map_reads_a_generated_event_as_a_gift_and_a_corpus_event_as_it_did(
    tmp_path: Path,
) -> None:
    """Defect caught: a gift event loads as a box open to every seat, or a corpus event with no
    colour list loads as a gift."""
    gift = Gift(Reward(experience=1500), 2)
    plain = Reward(experience=900)
    opened = options_of(gift)
    assert opened is not None
    _ = opened.pop("availableFor")

    def put(x: int, options: dict[str, JsonValue] | None) -> VmapObject:
        return VmapObject(
            instance_name=f"e_{x}",
            type="event",
            subtype="",
            level=0,
            x=x,
            y=3,
            animation="avzevnt0",
            mask=["A"],
            options=options,
        )

    doc = VmapDocument(
        name="fixture",
        width=12,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 12] * 5],
        objects=[put(3, options_of(gift)), put(6, opened), put(9, options_of(plain))],
        players=[PlayerSlot(id="red")],
    )
    state = load_map(write(doc, os.path.join(tmp_path, "fixture.vmap")))
    by_x = {o.x: o.payload for o in state.objs}
    assert by_x[3] == gift
    assert by_x[6] == Reward(experience=1500) and by_x[9] == plain


def test_load_map_reads_the_town_a_dwelling_follows_as_that_town_s_tile(tmp_path: Path) -> None:
    """Defect caught: export names the town by its instance name, the load reads no town, and
    the seat of that town loses the dwelling's weekly creature from its army account."""

    def put(x: int, name: str, kind: str, options: dict[str, JsonValue] | None) -> VmapObject:
        return VmapObject(
            instance_name=name,
            type=kind,
            subtype=None,
            level=0,
            x=x,
            y=3,
            animation=f"fixture_{name}",
            mask=["A"],
            options=options,
        )

    doc = VmapDocument(
        name="fixture",
        width=12,
        height=5,
        two_level=False,
        terrain=[[["gr0_"] * 12] * 5],
        objects=[
            put(4, "randomTown_1", "randomTown", None),
            put(8, "dwelling_2", "randomDwelling", {"sameAsTown": "randomTown_1"}),
            put(10, "dwelling_3", "randomDwelling", {"sameAsTown": "randomTown_9"}),
        ],
        players=[PlayerSlot(id="red")],
    )
    state = load_map(write(doc, os.path.join(tmp_path, "fixture.vmap")))
    by_x = {o.x: o for o in state.objs}
    assert by_x[8].payload == Dwelling((4, 3, 0))
    assert by_x[10].payload is None
