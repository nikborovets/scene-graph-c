"""Scene statistics for choosing the development and evaluation scenes (D-5).

For every COMPLETE downloaded ScanNet++ scene of a split (a scene is complete when ``<data>/.state/<scene>/`` holds
the 14 state records of the download), computed from ``scans/segments_anno.json``, ``scans/segments.json`` and
``scans/mesh_aligned_0.05.ply``:

* number of annotated instances;
* instances per anchor class (D-2), matched case-insensitively through ANCHOR_SYNONYMS;
* small objects: instances whose label is neither an anchor, nor structure / fixture / annotation junk, and whose
  axis-aligned bounding box (AABB) from its mesh vertices has max side < 0.5 m;
* the 15 most frequent small-object labels, the scene AABB extent, the floor area, the number of COLMAP frames.

Conventions: the aligned mesh frame has +z up (gravity), metres. Floor area is the number of occupied 0.25 m cells of
the vertices of instances labelled "floor" times the cell area (a proxy for room size, not a measurement of rooms).

Usage (in the container, see the justfile; the data root is /data, outputs go to /outputs):

    just server-run 0 python scripts/scene_stats.py compute \
        --out /outputs/scene_stats.csv --labels-out /outputs/scene_small_labels.csv
    python scripts/scene_stats.py rank docs/measurements/scene_stats_nvs_sem_val.csv \\
        docs/measurements/scene_small_labels_nvs_sem_val.csv

Only numpy is needed; the PLY is read directly.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.classes import (  # noqa: E402
    ANCHOR_SYNONYMS,
    CONTAINER_CLASSES,
    FIXTURE_LABELS,
    FURNITURE_LABELS,
    JUNK_LABELS,
    SMALL_MAX_SIDE_M,
    STRUCTURE_LABELS,
    THING_MERGES,
    anchor_class,
    is_excluded_from_small,
    normalise_label,
)

FLOOR_CELL_M = 0.25
EXPECTED_STATE_FILES = 14
MIN_FRAMES = 150

N_TOP_LABELS_PER_SCENE = 15


# ---- PLY ------------------------------------------------------------------------------------------------------------

_PLY_TYPES = {
    "char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4",
    "float": "f4", "double": "f8",
    "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2", "int32": "i4", "uint32": "u4",
    "float32": "f4", "float64": "f8",
}  # fmt: skip


def read_ply_vertices(path: Path) -> np.ndarray:
    """Vertex positions (N, 3) float64 of a binary little-endian PLY; faces are not read.

    The vertex element must come first in the file (true for ScanNet++ meshes); its properties may include colours.
    """
    with path.open("rb") as f:
        header: list[str] = []
        while True:
            line = f.readline().decode("ascii").strip()
            header.append(line)
            if line == "end_header":
                break
            if len(header) > 200:
                raise ValueError(f"{path}: no end_header")
        offset = f.tell()
    if "format binary_little_endian 1.0" not in header:
        raise ValueError(f"{path}: only binary_little_endian PLY is supported")
    n_vertices = 0
    fields: list[tuple[str, str]] = []
    in_vertex = False
    for line in header:
        parts = line.split()
        if parts[:1] == ["element"]:
            in_vertex = parts[1] == "vertex"
            if in_vertex:
                n_vertices = int(parts[2])
            elif not fields:
                raise ValueError(f"{path}: vertex element must come first")
        elif parts[:1] == ["property"] and in_vertex:
            if parts[1] == "list":
                raise ValueError(f"{path}: list property in vertex element")
            fields.append((parts[2], "<" + _PLY_TYPES[parts[1]]))
    data = np.fromfile(path, dtype=np.dtype(fields), count=n_vertices, offset=offset)
    return np.stack([data["x"], data["y"], data["z"]], axis=1).astype(np.float64)


# ---- Per-scene statistics -------------------------------------------------------------------------------------------


@dataclass
class Instance:
    """One annotated instance with its mesh AABB (min / max corners, metres); None if it owns no vertices."""

    label: str
    aabb_min: np.ndarray | None
    aabb_max: np.ndarray | None

    @property
    def max_side(self) -> float:
        """Longest AABB side in metres (inf without geometry)."""
        if self.aabb_min is None or self.aabb_max is None:
            return float("inf")
        return float(np.max(self.aabb_max - self.aabb_min))


def instance_aabbs(vertices: np.ndarray, seg_indices: np.ndarray, groups: list[dict]) -> list[Instance]:
    """AABB of the vertices whose segment index belongs to the instance's ``segments`` list."""
    out = []
    for g in groups:
        pts = vertices[np.isin(seg_indices, np.asarray(g["segments"], dtype=seg_indices.dtype))]
        if len(pts):
            out.append(Instance(g["label"], pts.min(axis=0), pts.max(axis=0)))
        else:
            out.append(Instance(g["label"], None, None))
    return out


def floor_area_m2(
    vertices: np.ndarray, seg_indices: np.ndarray, groups: list[dict], cell: float = FLOOR_CELL_M
) -> float:
    """Area of the occupied xy cells of all vertices of instances labelled "floor" (0.0 if there are none)."""
    segs = [s for g in groups if normalise_label(g["label"]) == "floor" for s in g["segments"]]
    if not segs:
        return 0.0
    pts = vertices[np.isin(seg_indices, np.asarray(segs, dtype=seg_indices.dtype))]
    if not len(pts):
        return 0.0
    cells = np.unique(np.floor(pts[:, :2] / cell).astype(np.int64), axis=0)
    return float(len(cells) * cell * cell)


def count_colmap_images(images_txt: Path) -> int:
    """Number of registered images in a COLMAP images.txt (image lines end in a file name; POINTS2D lines never do)."""
    n = 0
    for line in images_txt.read_text().splitlines():
        parts = line.split()
        if line.startswith("#") or len(parts) < 10:
            continue
        if re.search(r"\.(jpg|jpeg|png)$", parts[-1], re.IGNORECASE):
            n += 1
    return n


@dataclass
class SceneStats:
    scene: str
    n_instances: int
    anchors: dict[str, int]
    n_small: int
    n_no_geometry: int
    small_labels: Counter = field(default_factory=Counter)
    extent_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    floor_area_m2: float = 0.0
    n_doors: int = 0
    n_colmap_frames: int = 0


def summarise(scene: str, instances: list[Instance], extent, floor_area: float, n_frames: int) -> SceneStats:
    """Aggregate the instance list of one scene into the CSV row."""
    anchors = dict.fromkeys(ANCHOR_SYNONYMS, 0)
    small: Counter = Counter()
    n_no_geometry = 0
    n_doors = 0
    for inst in instances:
        cls = anchor_class(inst.label)
        if cls is not None:
            anchors[cls] += 1
        if normalise_label(inst.label) in ("door",):
            n_doors += 1
        if inst.aabb_min is None:
            n_no_geometry += 1
        elif not is_excluded_from_small(inst.label) and inst.max_side < SMALL_MAX_SIDE_M:
            small[normalise_label(inst.label)] += 1
    return SceneStats(
        scene, len(instances), anchors, sum(small.values()), n_no_geometry, small,
        tuple(float(x) for x in extent), floor_area, n_doors, n_frames,
    )  # fmt: skip


def scene_stats(data: Path, scene: str) -> SceneStats:
    """Statistics of one scene under ``data/data/<scene>``."""
    root = data / "data" / scene
    anno = json.loads((root / "scans" / "segments_anno.json").read_text())
    seg = np.asarray(json.loads((root / "scans" / "segments.json").read_text())["segIndices"], dtype=np.int64)
    vertices = read_ply_vertices(root / "scans" / "mesh_aligned_0.05.ply")
    if len(vertices) != len(seg):
        raise ValueError(f"{scene}: {len(vertices)} vertices but {len(seg)} segIndices")
    groups = anno["segGroups"]
    instances = instance_aabbs(vertices, seg, groups)
    n_frames = count_colmap_images(root / "iphone" / "colmap" / "images.txt")
    return summarise(
        scene, instances, vertices.max(axis=0) - vertices.min(axis=0), floor_area_m2(vertices, seg, groups), n_frames
    )


def complete_scenes(data: Path, split: str) -> list[str]:
    """Scenes of the split whose download state holds all 14 records (the rest is still downloading)."""
    scenes = (data / "splits" / f"{split}.txt").read_text().split()
    return [s for s in scenes if len(list((data / ".state" / s).glob("*.json"))) == EXPECTED_STATE_FILES]


# ---- CSV and ranking ------------------------------------------------------------------------------------------------


def csv_header() -> list[str]:
    return (
        ["scene", "n_instances"]
        + [f"n_{c}" for c in ANCHOR_SYNONYMS]
        + [
            "n_anchor_total", "n_anchor_classes", "n_container", "n_small", "n_small_labels", "n_no_geometry",
            "extent_x_m", "extent_y_m", "extent_z_m", "floor_area_m2", "n_doors", "n_colmap_frames", "top_small_labels",
        ]
    )  # fmt: skip


def csv_row(s: SceneStats) -> list:
    top = ";".join(f"{k}:{v}" for k, v in s.small_labels.most_common(N_TOP_LABELS_PER_SCENE))
    return (
        [s.scene, s.n_instances]
        + [s.anchors[c] for c in ANCHOR_SYNONYMS]
        + [
            sum(s.anchors.values()), sum(v > 0 for v in s.anchors.values()),
            sum(s.anchors[c] for c in CONTAINER_CLASSES), s.n_small, len(s.small_labels), s.n_no_geometry,
            *(f"{x:.2f}" for x in s.extent_m), f"{s.floor_area_m2:.1f}", s.n_doors, s.n_colmap_frames, top,
        ]
    )  # fmt: skip


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def parse_top(cell: str) -> Counter:
    """Inverse of the top_small_labels column."""
    c: Counter = Counter()
    for item in filter(None, cell.split(";")):
        label, n = item.rsplit(":", 1)
        c[label] = int(n)
    return c


def read_label_counts(path: Path) -> dict[str, Counter]:
    """Long-format labels CSV (scene, label, count) -> {scene: Counter(label -> count)}."""
    out: dict[str, Counter] = {}
    for r in read_csv(path):
        out.setdefault(r["scene"], Counter())[r["label"]] = int(r["count"])
    return out


def global_small_labels(per_scene: dict[str, Counter], n: int = 25) -> list[tuple[str, int, int]]:
    """The n most frequent small-object labels over all scenes as (label, instances, scenes with the label)."""
    total: Counter = Counter()
    scenes: Counter = Counter()
    for c in per_scene.values():
        total.update(c)
        scenes.update(c.keys())
    return [(lab, cnt, scenes[lab]) for lab, cnt in total.most_common(n)]


def broad_vocabulary(per_scene: dict[str, Counter], n: int = 25) -> set[str]:
    """The n labels present in most scenes (ties: more instances); not dominated by one cluttered scene."""
    ranked = sorted(global_small_labels(per_scene, 10_000), key=lambda t: (-t[2], -t[1], t[0]))
    return {lab for lab, _, _ in ranked[:n]}


def rank_scenes(
    rows: list[dict[str, str]],
    per_scene: dict[str, Counter],
    vocabulary: set[str],
    max_floor_area: float = 60.0,
    cap: int = 10,
) -> list[tuple[float, dict]]:
    """Candidates for dev / eval: >= MIN_FRAMES frames, >= 1 container anchor, >= 3 anchor classes, one room (floor area
    <= max_floor_area and <= 2 doors). Score = small objects of the broad vocabulary (at most ``cap`` per label, so one
    label such as "book" cannot dominate) + 10 per anchor class + 5 per container instance (at most 6)."""
    scored = []
    for r in rows:
        if int(r["n_colmap_frames"]) < MIN_FRAMES or int(r["n_container"]) < 1 or int(r["n_anchor_classes"]) < 3:
            continue
        if not 0 < float(r["floor_area_m2"]) <= max_floor_area or int(r["n_doors"]) > 2:
            continue
        in_vocab = sum(min(n, cap) for lab, n in per_scene.get(r["scene"], Counter()).items() if lab in vocabulary)
        scored.append((in_vocab + 10 * int(r["n_anchor_classes"]) + 5 * min(int(r["n_container"]), 6), r))
    return sorted(scored, key=lambda x: -x[0])


def print_synonym_tables() -> None:
    print("Anchor synonym table (case-insensitive exact match):")
    for cls, names in ANCHOR_SYNONYMS.items():
        print(f"  {cls}{' [container]' if cls in CONTAINER_CLASSES else ''}: {', '.join(names)}")
    print("Structure labels:", ", ".join(sorted(STRUCTURE_LABELS)))
    print("Fixture labels:", ", ".join(sorted(FIXTURE_LABELS)))
    print("Junk labels:", ", ".join(sorted(JUNK_LABELS)))
    print("Furniture (seat) labels:", ", ".join(sorted(FURNITURE_LABELS)))
    print("Thing label merges:", ", ".join(f"{a}->{b}" for a, b in THING_MERGES.items() if a != b))


def cmd_compute(args: argparse.Namespace) -> None:
    data = Path(args.data)
    scenes = complete_scenes(data, args.split)
    print_synonym_tables()
    print(f"{len(scenes)} complete scenes of {args.split}: {' '.join(scenes)}")
    out = Path(args.out)
    labels_out = Path(args.labels_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f, labels_out.open("w", newline="") as fl:
        w = csv.writer(f)
        w.writerow(csv_header())
        wl = csv.writer(fl)
        wl.writerow(["scene", "label", "count"])
        for scene in scenes:
            s = scene_stats(data, scene)
            w.writerow(csv_row(s))
            wl.writerows([scene, lab, n] for lab, n in s.small_labels.most_common())
            print(f"{scene}: {s.n_instances} instances, {s.n_small} small, {sum(s.anchors.values())} anchors, "
                  f"{s.n_colmap_frames} frames", flush=True)  # fmt: skip
    print(f"wrote {out} and {labels_out}")


def cmd_rank(args: argparse.Namespace) -> None:
    rows = read_csv(Path(args.csv))
    per_scene = read_label_counts(Path(args.labels))
    top25 = global_small_labels(per_scene, 25)
    print(f"Global top-25 small-object labels over {len(rows)} scenes (label, instances, scenes with the label):")
    for lab, cnt, n_scenes in top25:
        print(f"  {lab}: {cnt} ({n_scenes})")
    print(f"\nTop {args.top} single-room candidates (frames >= {MIN_FRAMES}, container anchor, >= 3 anchor classes):")
    for score, r in rank_scenes(rows, per_scene, broad_vocabulary(per_scene))[: args.top]:
        anchors = ", ".join(f"{k[2:]}={v}" for k, v in r.items() if k in {f"n_{c}" for c in ANCHOR_SYNONYMS} and int(v))
        extent = f"{r['extent_x_m']}x{r['extent_y_m']}x{r['extent_z_m']}"
        print(
            f"  {r['scene']} score={score:.0f}: {r['n_small']} small ({r['n_small_labels']} labels), "
            f"anchors [{anchors}], containers={r['n_container']}, floor {r['floor_area_m2']} m2, "
            f"extent {extent} m, doors={r['n_doors']}, frames={r['n_colmap_frames']}"
        )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute", help="compute the per-scene CSV from the data")
    c.add_argument("--data", default="/data", help="ScanNet++ root holding data/, splits/ and .state/")
    c.add_argument("--split", default="nvs_sem_val")
    c.add_argument("--out", required=True, help="per-scene CSV")
    c.add_argument("--labels-out", required=True, help="long-format CSV (scene, label, count) of all small labels")
    c.set_defaults(func=cmd_compute)
    r = sub.add_parser("rank", help="print the global top-25 labels and the top scene candidates from a CSV")
    r.add_argument("csv", help="per-scene CSV")
    r.add_argument("labels", help="long-format labels CSV")
    r.add_argument("--top", type=int, default=8)
    r.set_defaults(func=cmd_rank)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
