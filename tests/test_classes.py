from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c import classes as c


def test_normalise_label_case_whitespace_and_merges() -> None:
    assert c.normalise_label("  Kitchen   Cabinet ") == "kitchen cabinet"
    assert c.normalise_label("Books") == "book"
    assert c.normalise_label("Folder") == "file"
    assert c.normalise_label("carboard box") == "cardboard box"
    assert c.normalise_label("wall") == "wall"


@pytest.mark.parametrize(
    ("raw", "cls"),
    [
        ("Office Desk", "desk"),
        ("bookshelf", "shelf"),
        ("Kitchen Cabinets", "cabinet"),
        ("closet", "wardrobe"),
        ("chest of drawers", "dresser"),
        ("couch", "sofa"),
        ("counter", "kitchen_counter"),
        ("cabinet door", None),
        ("book", None),
    ],
)
def test_anchor_class(raw: str, cls: str | None) -> None:
    assert c.anchor_class(raw) == cls


def test_containers_are_the_d2_list() -> None:
    assert {k for k in c.ANCHOR_SYNONYMS if c.is_container(k)} == {"shelf", "cabinet", "wardrobe", "dresser"}
    assert not c.is_container("desk")
    assert not c.is_container(None)


def test_label_groups() -> None:
    assert c.is_structure("Wall") and c.is_structure("cabinet door")
    assert c.is_fixture("Power Socket") and c.is_fixture("sink")
    assert c.is_junk("remove") and c.is_junk("Object")
    assert c.is_seat("Chair")
    assert not any(f("cup") for f in (c.is_structure, c.is_fixture, c.is_junk, c.is_seat))


@pytest.mark.parametrize("raw", ["plug", "Plug", "cable", "Cables", "wire", "ceiling vent", "Light", "smok alarm"])
def test_plugs_and_cables_are_fixture_attached_not_things(raw: str) -> None:
    assert c.is_fixture(raw) and not c.is_small_thing(raw, np.array([0.1, 0.1, 0.05]))


def test_groups_are_disjoint_and_anchor_synonyms_are_not_excluded_elsewhere() -> None:
    groups = [c.STRUCTURE_LABELS, c.FIXTURE_LABELS, c.JUNK_LABELS, c.FURNITURE_LABELS]
    for i, a in enumerate(groups):
        for b in groups[i + 1 :]:
            assert not a & b
    anchors = {n for names in c.ANCHOR_SYNONYMS.values() for n in names}
    assert not anchors & set().union(*groups)


@pytest.mark.parametrize(
    ("raw", "size", "small"),
    [
        ("cup", [0.1, 0.1, 0.1], True),
        ("Books", [0.3, 0.2, 0.1], True),
        ("cup", [0.5, 0.1, 0.1], False),  # max side must be < 0.5
        ("desk", [0.2, 0.2, 0.2], False),  # anchor
        ("power socket", [0.1, 0.1, 0.1], False),  # fixture
        ("chair", [0.3, 0.3, 0.3], False),  # seat
        ("remove", [0.1, 0.1, 0.1], False),  # junk
        ("wall", [0.1, 0.1, 0.1], False),  # structure
    ],
)
def test_is_small_thing(raw: str, size: list[float], small: bool) -> None:
    assert c.is_small_thing(raw, np.array(size)) is small


# ---------------------------------------------------------------- vocabulary -> GT class map


def test_build_gt_class_map_normalises_both_sides() -> None:
    vocab = {
        "classes": [
            {"name": "book", "gt_labels": ["book", "books", "notebook"]},
            {"name": "headphones", "gt_labels": ["headphone", "Headphones"]},
            {"name": "bottle", "gt_labels": ["bottle", "bottles", "plastic bottle"]},
        ]
    }
    m = c.build_gt_class_map(vocab)
    assert m["book"] == "book" and m["notebook"] == "book"  # "books" normalises to "book" itself
    assert m["bottles"] == "bottle" and m["bottle"] == "bottle"  # "plastic bottle" merges to "bottle"
    assert m["headphone"] == "headphone"  # the class name goes through THING_MERGES like the predicted label
    assert c.normalise_label("headphones") == m["headphone"]


def test_build_gt_class_map_rejects_a_label_in_two_classes() -> None:
    with pytest.raises(ValueError, match="two classes"):
        c.build_gt_class_map(
            {"classes": [{"name": "cup", "gt_labels": ["cup", "mug"]}, {"name": "mug", "gt_labels": ["mug"]}]}
        )
    with pytest.raises(ValueError, match="two classes"):  # two raw labels that collapse to one key
        c.build_gt_class_map({"classes": [{"name": "a", "gt_labels": ["books"]}, {"name": "b", "gt_labels": ["book"]}]})
    with pytest.raises(ValueError, match="no gt_labels"):
        c.build_gt_class_map({"classes": [{"name": "a", "gt_labels": []}]})


def test_gt_class_maps_known_labels_and_leaves_the_rest() -> None:
    m = {"book": "book", "bottle": "bottle"}
    assert c.gt_class("Books", m) == "book"
    assert c.gt_class("vase", m) == "vase"
    assert c.gt_class("Books", None) == "book"


def test_frozen_vocabulary_file_is_consistent() -> None:
    names, m = c.load_gt_class_map()
    assert len(names) == 24 and len(set(names)) == 24
    assert set(m.values()) == {c.normalise_label(n) for n in names} - {"mug"}  # mug is scored as cup
    for raw, cls in (("books", "book"), ("bottles", "bottle"), ("Soap Bottle", "bottle"), ("phone", "telephone")):
        assert m[c.normalise_label(raw)] == cls
    for name in names:  # every class name is a key of its own scored class (the prompt is a GT label too)
        assert m[c.normalise_label(name)] == c.scored_class(name, c.load_class_merges())
    assert "vase" not in m


CUP_MUG_VOCAB = {
    "class_merges": {"mug": "cup"},
    "classes": [
        {"name": "cup", "gt_labels": ["cup"]},
        {"name": "mug", "gt_labels": ["mug", "Coffee Mug"]},
        {"name": "book", "gt_labels": ["book"]},
    ],
}


def test_class_merges_are_data_in_the_vocabulary_file() -> None:
    assert c.load_class_merges() == {"mug": "cup"}
    names, m = c.load_gt_class_map()
    assert "mug" in names and "cup" in names  # both stay prompts / classes of the file
    assert m["mug"] == "cup" and m["cup"] == "cup"
    assert c.scored_class("Mug", c.load_class_merges()) == "cup"
    assert c.scored_class("book", c.load_class_merges()) == "book"
    assert c.scored_class("Mug", None) == "mug"


def test_gt_class_map_applies_the_merge_to_every_label_of_the_merged_class_only() -> None:
    m = c.build_gt_class_map(CUP_MUG_VOCAB)
    assert (m["cup"], m["mug"], m["coffee mug"], m["book"]) == ("cup", "cup", "cup", "book")
    unmerged = c.build_gt_class_map({"classes": CUP_MUG_VOCAB["classes"]})
    assert unmerged["mug"] == "mug" and unmerged["coffee mug"] == "mug"
    assert {k: v for k, v in m.items() if v == "book"} == {k: v for k, v in unmerged.items() if v == "book"}
    assert set(m) == set(unmerged) and set(m.values()) == {"cup", "book"}


def test_class_merges_are_validated() -> None:
    classes = CUP_MUG_VOCAB["classes"]
    with pytest.raises(ValueError, match="vocabulary classes"):
        c.build_class_merges({"class_merges": {"mug": "vase"}, "classes": classes})
    with pytest.raises(ValueError, match="chains"):
        c.build_class_merges({"class_merges": {"mug": "cup", "cup": "book"}, "classes": classes})
    assert c.build_class_merges({"classes": classes}) == {}
