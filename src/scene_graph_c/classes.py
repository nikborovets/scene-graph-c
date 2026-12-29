"""Label taxonomy of the ScanNet++ annotation: anchors, structure, fixtures, junk, seats, small things.

One place for the tables that decide which annotated instance becomes what in the scene graph (D-2, D-5):

* anchor class (D-2): one of ``ANCHOR_SYNONYMS``; ``CONTAINER_CLASSES`` of them are containers for "in" (D-32);
* structure (wall, floor, door, ...), fixtures (sockets, sinks, ...), junk (annotation placeholders) and seats
  (movable furniture, not small things) are never things;
* a *small thing* is any other instance whose axis-aligned bounding box (AABB) has max side < 0.5 m.

Conventions: matching is exact on the normalised label (lower case, whitespace collapsed, spelling variants and plurals
merged through ``THING_MERGES``); every ``is_*`` / ``anchor_class`` function takes a *raw* ScanNet++ label.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

SMALL_MAX_SIDE_M = 0.5

# The frozen prompt vocabulary (D-2): thing classes with the raw ScanNet++ labels that count as each class.
VOCABULARY_JSON = Path(__file__).resolve().parents[2] / "configs" / "vocabulary.json"

# Anchor classes of the task (D-2) -> raw labels (lower case). Matching is exact on the lower-cased, stripped label.
ANCHOR_SYNONYMS: dict[str, tuple[str, ...]] = {
    "table": ("table", "tables", "office table", "joined tables", "dining table", "coffee table", "side table"),
    "desk": ("desk", "desks", "office desk", "computer desk", "writing desk"),
    "shelf": ("shelf", "shelves", "bookshelf", "bookshelves", "bookcase", "book shelf", "shelving unit"),
    "cabinet": (
        "cabinet",
        "storage cabinet",
        "kitchen cabinet",
        "kitchen cabinets",
        "bathroom cabinet",
        "wall cabinet",
        "file cabinet",
        "filing cabinet",
        "cupboard",
        "kitchen drawer",
        "kitchen drawers",
    ),
    "wardrobe": ("wardrobe", "fitted wardrobe", "closet"),
    "dresser": ("dresser", "chest of drawers", "drawer unit"),
    "bed": ("bed", "bunk bed"),
    "sofa": ("sofa", "couch", "folding sofa", "loveseat"),
    "kitchen_counter": ("kitchen counter", "counter", "countertop", "sink counter", "kitchen island"),
}
# Container anchor classes for the relation "in" (D-2, D-32).
CONTAINER_CLASSES = ("shelf", "cabinet", "wardrobe", "dresser")

# Labels that are never small movable objects.
STRUCTURE_LABELS = frozenset(
    [
        "wall", "floor", "ceiling", "door", "doorframe", "door frame", "window", "window frame", "windowframe",
        "windowsill", "window sill", "blinds", "curtain", "pillar", "fake ceiling", "ceiling beam", "blind rail",
        "curtain rail", "structure", "glass pane", "pipe", "sink pipe", "electrical duct", "cable tray", "panel",
        "cabinet door", "car door",
    ]
)  # fmt: skip
# Fixed installations: not movable, so not things for the scene-graph update. Plugs, cables and wires are attached to
# a socket or device (their support is ill-defined), so they are listed here too ("cables" normalises to "cable").
FIXTURE_LABELS = frozenset(
    [
        "power socket", "power sockets", "power socker", "outlet", "socket", "wall outlet", "light switch", "switch",
        "ceiling lamp", "celing lamp", "ceiling light", "tube lights", "tubelight", "smoke detector", "air vent",
        "exhaust fan", "wall hooks", "wall hook", "grab bar", "flush button", "shower valve", "vertical blind control",
        "cord cover", "wall cord cover", "electric box", "heater", "sink", "toilet", "bathtub", "shower",
        "shower curtain rod", "tap", "mirror", "towel warmer", "air conditioner", "whiteboard", "blackboard",
        "projector screen", "pinboard", "board", "billboard", "refrigerator", "fridge", "dishwasher", "stove",
        "washing machine", "microwave", "wall clock", "lan",
        "plug", "cable", "wire",
        "ceiling vent", "light", "light fixture", "ceiling speaker", "smoke alarm", "smok alarm",
    ]
)  # fmt: skip
# Annotation placeholders, not objects.
JUNK_LABELS = frozenset(["object", "objects", "split", "remove", "reflection"])
# Seats: movable but furniture-sized; a seat under 0.5 m is a partial annotation, not a small object.
FURNITURE_LABELS = frozenset(
    ["chair", "office chair", "rolling chair", "bench", "beanbag", "stool", "stools", "footstool", "rolling cart"]
)

# Merges of spelling variants / plurals for the small-object vocabulary statistics (D-2 input).
THING_MERGES: dict[str, str] = {
    "books": "book",
    "files": "file",
    "folder": "file",
    "folders": "file",
    "papers": "paper",
    "pens": "pen",
    "cables": "cable",
    "headphones": "headphone",
    "headset": "headphone",
    "trash bin": "trash can",
    "cardboard": "cardboard box",
    "carboard box": "cardboard box",
    "cardbox": "cardboard box",
    "phone": "telephone",
    "mouse pad": "mousepad",
    "powerstrip": "power strip",
    "multiplug": "power strip",
    "paper towels": "paper towel",
    "tooth paste": "toothpaste",
    "buket": "bucket",
    "plastic bottle": "bottle",
    "monitor": "monitor",
    "flat panel display": "monitor",
    "tv": "monitor",
}


def normalise_label(raw: str) -> str:
    """Lower-case, strip and collapse whitespace of a raw label, then merge spelling variants and plurals.

    Merges (``THING_MERGES``) only touch small-object vocabulary ("books" -> "book"); anchor and structure labels pass
    unchanged apart from case and whitespace, so ``"Kitchen  Cabinet"`` -> ``"kitchen cabinet"``.
    """
    label = " ".join(raw.lower().split())
    return THING_MERGES.get(label, label)


def anchor_class(raw: str) -> str | None:
    """D-2 anchor class (a key of ANCHOR_SYNONYMS) of a raw label, or None."""
    label = normalise_label(raw)
    for cls, names in ANCHOR_SYNONYMS.items():
        if label in names:
            return cls
    return None


def is_container(cls: str | None) -> bool:
    """True if the anchor class can contain things (relation "in", D-32). ``None`` is not a container."""
    return cls in CONTAINER_CLASSES


def is_structure(raw: str) -> bool:
    """Walls, floor, ceiling, doors, windows and similar building structure."""
    return normalise_label(raw) in STRUCTURE_LABELS


def is_fixture(raw: str) -> bool:
    """Fixed installations (sockets, sinks, ceiling lamps, built-in appliances): not movable, so never things."""
    return normalise_label(raw) in FIXTURE_LABELS


def is_junk(raw: str) -> bool:
    """Annotation placeholders ("object", "remove", ...), not real objects."""
    return normalise_label(raw) in JUNK_LABELS


def is_seat(raw: str) -> bool:
    """Movable furniture-sized items (chairs, stools, ...): never small things, even when the annotation is small."""
    return normalise_label(raw) in FURNITURE_LABELS


def is_excluded_from_small(raw: str) -> bool:
    """True for anchors, structure, fixtures, seats and junk (never a small thing)."""
    return anchor_class(raw) is not None or is_structure(raw) or is_fixture(raw) or is_junk(raw) or is_seat(raw)


def is_small_thing(raw: str, aabb_size) -> bool:
    """A small movable object: not excluded by label and max AABB side (``aabb_size``, m) < SMALL_MAX_SIDE_M."""
    return not is_excluded_from_small(raw) and float(np.max(aabb_size)) < SMALL_MAX_SIDE_M


def build_class_merges(vocabulary: dict) -> dict[str, str]:
    """``{source class: scored class}`` (normalised) from ``class_merges`` of a vocabulary dict (may be absent).

    Both sides must be class names of the vocabulary and the target must not itself be a source (no chains), so one
    application of the map is final. Raises ``ValueError`` otherwise.
    """
    names = {normalise_label(c["name"]) for c in vocabulary["classes"]}
    merges = {normalise_label(k): normalise_label(v) for k, v in vocabulary.get("class_merges", {}).items()}
    for src, dst in merges.items():
        if src not in names or dst not in names:
            raise ValueError(f"class merge {src!r} -> {dst!r}: both must be vocabulary classes")
        if dst in merges:
            raise ValueError(f"class merge {src!r} -> {dst!r}: the target is itself merged (chains are not allowed)")
    return merges


def load_class_merges(path: str | Path = VOCABULARY_JSON) -> dict[str, str]:
    """``class_merges`` of the frozen vocabulary file (see :func:`build_class_merges`); ``{mug: cup}`` in version 2."""
    return build_class_merges(json.loads(Path(path).read_text()))


def scored_class(label: str, merges: dict[str, str] | None) -> str:
    """Normalised label of a predicted detection, replaced by its scored class if ``merges`` has it (else unchanged)."""
    cls = normalise_label(label)
    return cls if not merges else merges.get(cls, cls)


def build_gt_class_map(vocabulary: dict) -> dict[str, str]:
    """``{normalise_label(raw GT label): normalised scored class}`` from the ``classes`` of a vocabulary dict.

    Each class lists its ``gt_labels`` (raw ScanNet++ labels). Both sides go through :func:`normalise_label`, so a class
    named like a ``THING_MERGES`` key ("headphones") is stored under its merged name ("headphone"), the name that
    predicted labels take after fusion. The class is then replaced by its ``class_merges`` target (mug -> cup), so the
    GT class of a mug thing is the one of a cup thing. Raises ``ValueError`` if one normalised label belongs to two
    classes (also when two raw labels collapse to one key through the merges) or if a class has no ``gt_labels``.
    """
    merges = build_class_merges(vocabulary)
    mapping: dict[str, str] = {}
    for cls in vocabulary["classes"]:
        name = normalise_label(cls["name"])
        if not cls.get("gt_labels"):
            raise ValueError(f"vocabulary class {cls['name']!r} has no gt_labels")
        for raw in cls["gt_labels"]:
            key = normalise_label(raw)
            if mapping.setdefault(key, name) != name:
                raise ValueError(
                    f"GT label {raw!r} (normalised {key!r}) belongs to two classes: {mapping[key]!r}, {name!r}"
                )
    return {key: merges.get(name, name) for key, name in mapping.items()}


def load_gt_class_map(path: str | Path = VOCABULARY_JSON) -> tuple[tuple[str, ...], dict[str, str]]:
    """``(class names, gt_class_map)`` of the frozen vocabulary file (see :func:`build_gt_class_map`).

    The class names are those of the file (``name``, file order, merged classes included); the map takes a normalised
    raw GT label to the normalised scored class name (``class_merges`` applied). A GT thing whose normalised label is
    not a key of the map is out of vocabulary.
    """
    doc = json.loads(Path(path).read_text())
    return tuple(c["name"] for c in doc["classes"]), build_gt_class_map(doc)


def gt_class(label: str, gt_class_map: dict[str, str] | None = None) -> str:
    """Normalised label of a GT node, replaced by its vocabulary class if ``gt_class_map`` has it (else unchanged)."""
    cls = normalise_label(label)
    return cls if gt_class_map is None else gt_class_map.get(cls, cls)
