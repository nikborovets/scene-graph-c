"""Per-scene visibility of GT instances (D-5 guard rails, R-1 by-product) and the recall bounds they imply.

``compute`` renders the per-pixel GT instance id of every COLMAP frame at full RGB resolution (1920x1440) and at depth
resolution (256x192, K rescaled per D-20), counts pixels per instance and writes ``<out>/<scene>_visibility.csv``
(one row per GT instance, columns in ``scene_graph_c.visibility.CSV_COLUMNS``). With ``--save-ids`` it also writes the
depth-resolution id maps of all frames to ``<out>/<scene>_ids_depthres.npz`` (arrays ``frames`` (F,) and
``ids`` (F, 192, 256) int32, -1 = no annotated hit), for the oracle-mask run.

``summary`` joins those CSVs with the small-object rule of scene_graph_c.classes (not an anchor / structure / fixture /
seat / junk label, mesh AABB max side < 0.5 m) and prints per scene: small things, those visible in >= 1 frame (full
res), with median depth-res area >= 1, >= 4, >= 16 px, visible in >= 3 frames (full res), and the top labels among the
well-visible ones (median depth-res area >= 4 px and >= 3 frames visible).

    just server-run 0 python scripts/visibility_stats.py compute --scenes acd95847c5 cc5237fd77 --procs 6
    just server-run 0 python scripts/visibility_stats.py summary --scenes acd95847c5 cc5237fd77
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import scene_stats  # noqa: E402  (PLY reader and AABBs only; the label rule comes from classes)

from scene_graph_c import classes  # noqa: E402
from scene_graph_c import visibility as vis
from scene_graph_c.scannetpp import frame_index, load_colmap, scene_paths  # noqa: E402

MAX_PROCS = 8
AREA_THRESHOLDS = (1, 4, 16)
WELL_VISIBLE_AREA_PX = 4
WELL_VISIBLE_FRAMES = 3
MIN_FRAMES_VISIBLE = 3


def load_labels(segments_anno: Path) -> tuple[list[int], dict[int, str]]:
    """Instance ids (file order) and {objectId: raw label} of ``segments_anno.json``."""
    groups = json.loads(segments_anno.read_text())["segGroups"]
    return [int(g["objectId"]) for g in groups], {int(g["objectId"]): str(g["label"]) for g in groups}


def thing_label(raw: str) -> str:
    """Normalised label with spelling variants merged (``classes.THING_MERGES``)."""
    label = classes.normalise_label(raw)
    return classes.THING_MERGES.get(label, label)


def small_things(data: Path, scene: str) -> dict[int, str]:
    """{objectId: merged thing label} of the small objects of a scene (rule of classes.py, D-2 / D-5)."""
    root = data / "data" / scene
    anno = json.loads((root / "scans" / "segments_anno.json").read_text())
    seg = np.asarray(json.loads((root / "scans" / "segments.json").read_text())["segIndices"], dtype=np.int64)
    vertices = scene_stats.read_ply_vertices(root / "scans" / "mesh_aligned_0.05.ply")
    groups = anno["segGroups"]
    instances = scene_stats.instance_aabbs(vertices, seg, groups)
    return {
        int(g["objectId"]): thing_label(inst.label)
        for g, inst in zip(groups, instances, strict=True)
        if inst.aabb_min is not None and classes.is_small_thing(inst.label, inst.aabb_max - inst.aabb_min)
    }


def compute_scene(data: Path, scene: str, out: Path, procs: int, save_ids: bool) -> None:
    """Render all COLMAP frames of one scene, write the visibility CSV (and optionally the id maps)."""
    paths = scene_paths(data / "data", scene)
    object_ids, labels = load_labels(paths.segments_anno)
    _, poses_by_name = load_colmap(paths.colmap)
    poses = {frame_index(name): T for name, T in poses_by_name.items()}
    t0 = time.perf_counter()
    frames, c_full, c_depth, ids, secs = vis.render_counts(paths.root, poses, procs, save_ids)
    wall = time.perf_counter() - t0
    rows = vis.summarise(
        object_ids, labels, frames, vis.area_matrix(c_full, object_ids), vis.area_matrix(c_depth, object_ids)
    )
    out.mkdir(parents=True, exist_ok=True)
    vis.write_csv(out / f"{scene}_visibility.csv", rows)
    if ids is not None:
        np.savez_compressed(out / f"{scene}_ids_depthres.npz", frames=np.asarray(frames), ids=ids)
    print(
        f"{scene}: {len(frames)} frames, {len(object_ids)} instances, wall {wall:.0f} s with {procs} procs, "
        f"{np.mean(secs):.2f} s/frame (median {np.median(secs):.2f}, per process, both resolutions)",
        flush=True,
    )


def scene_summary(data: Path, scene: str, out: Path) -> tuple[dict[str, int], Counter]:
    """Bounds on recall of one scene and the label counts of its well-visible small things."""
    rows = {r.object_id: r for r in vis.read_csv(out / f"{scene}_visibility.csv")}
    small = small_things(data, scene)
    sr = [rows[o] for o in small]
    stats = {
        "small": len(sr),
        "vis>=1": sum(r.n_frames >= 1 for r in sr),
        **{f"med_depth>={t}px": sum(r.median_area_depth >= t for r in sr) for t in AREA_THRESHOLDS},
        f"vis>={MIN_FRAMES_VISIBLE}fr": sum(r.n_frames >= MIN_FRAMES_VISIBLE for r in sr),
    }
    good = Counter(
        small[r.object_id]
        for r in sr
        if r.median_area_depth >= WELL_VISIBLE_AREA_PX and r.n_frames >= WELL_VISIBLE_FRAMES
    )
    return stats, good


def cmd_compute(args: argparse.Namespace) -> None:
    procs = min(max(args.procs, 1), MAX_PROCS)
    for scene in args.scenes:
        compute_scene(Path(args.data), scene, Path(args.out), procs, args.save_ids)


def cmd_summary(args: argparse.Namespace) -> None:
    for scene in args.scenes:
        stats, good = scene_summary(Path(args.data), scene, Path(args.out))
        print(f"{scene}: " + ", ".join(f"{k}={v}" for k, v in stats.items()))
        print(f"  top labels (median depth area >= {WELL_VISIBLE_AREA_PX} px, >= {WELL_VISIBLE_FRAMES} frames): "
              + ", ".join(f"{k}:{v}" for k, v in good.most_common(12)))  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, func in (("compute", cmd_compute), ("summary", cmd_summary)):
        s = sub.add_parser(name)
        s.add_argument("--data", default="/data", help="ScanNet++ root (holds data/<scene>)")
        s.add_argument("--out", default="/outputs/visibility")
        s.add_argument("--scenes", nargs="+", required=True)
        if name == "compute":
            s.add_argument("--procs", type=int, default=4, help=f"render processes (at most {MAX_PROCS})")
            s.add_argument("--save-ids", action="store_true", help="also save depth-res id maps as npz")
        s.set_defaults(func=func)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
