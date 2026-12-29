"""Does iPhone depth lag the RGB/COLMAP frames? (V3 / O1, D-4 / H-1 floor)

For every COLMAP frame and every oracle mask (small GT thing, >= 4 px at depth resolution) the mask is lifted with
the iPhone depth frame ``frame + offset`` for each offset in {-2..+2} (D-19, cleaning of D-26) and the median
nearest-neighbour distance of the lifted points to the GT mesh *vertices of that instance* is recorded. The same is
done with depth rendered from the mesh at offset 0 (``mesh``): the floor of the error, which includes the sparse
vertex spacing of the 5 cm mesh. Writes ``<out>/<scene>_lag_masks.csv`` (one row per frame and mask) and
``<out>/<scene>_lag_frames.csv`` (per-frame median over masks) and prints, per scene and pooled:

* offset -> median / p90 of the per-mask medians, share of masks where the offset is the best one, over the masks
  that have a valid value for every offset;
* the same restricted to the fast-moving half of the masks (camera translation per frame above the median), where
  a lag matters most.

    just server-run 0 sh -c "python /repo/scripts/depth_lag.py --scenes cc5237fd77 acd95847c5 f9f95681fd"
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.cleaning import DEFAULT_PARAMS, clean_and_lift, clean_depth  # noqa: E402
from scene_graph_c.lifting import depth_to_metres  # noqa: E402
from scene_graph_c.oracle import oracle_masks, thing_ids_from_graph  # noqa: E402
from scene_graph_c.scannetpp import (  # noqa: E402
    DEPTH_SIZE,
    depth_frame_count,
    depth_intrinsics,
    frame_index,
    load_colmap,
    read_depth_frames,
    scene_paths,
)

OFFSETS = (-2, -1, 0, 1, 2)
MIN_MASK_PX = 4
COLUMNS = [f"off{o:+d}" for o in OFFSETS] + ["mesh"]
ZERO = OFFSETS.index(0)


def rotation_angle_deg(Ta: np.ndarray, Tb: np.ndarray) -> float:
    """Angle in degrees of the relative rotation between two poses."""
    c = (np.trace(Ta[:3, :3].T @ Tb[:3, :3]) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def camera_motion(poses: dict[int, np.ndarray], frame: int) -> tuple[float, float]:
    """(translation m/frame, rotation deg/frame) between the previous and next COLMAP frames (NaN at the ends).

    COLMAP frames are not consecutive video frames, so the neighbours are the nearest *available* frames and the
    motion is divided by their index gap.
    """
    keys = sorted(poses)
    i = keys.index(frame)
    if i == 0 or i == len(keys) - 1:
        return float("nan"), float("nan")
    f0, f1 = keys[i - 1], keys[i + 1]
    a, b = poses[f0], poses[f1]
    return float(np.linalg.norm(b[:3, 3] - a[:3, 3]) / (f1 - f0)), rotation_angle_deg(a, b) / (f1 - f0)


def median_distance(tree, points: np.ndarray | None) -> float:
    """Median nearest-neighbour distance of ``points`` to the KD-tree's points; NaN if there are no points."""
    return float("nan") if points is None else float(np.median(tree.query(points)[0]))


def summarise(values: np.ndarray, motion: np.ndarray | None = None) -> list[dict]:
    """Rows (one per column of ``values``, shape (masks, columns)) over masks valid in every column.

    Each row: column, n, median and p90 of the values, the paired median difference to offset 0 (``d_vs0``) and the
    share of masks where the column beats offset 0, share of masks where the column is the best among the
    *iPhone offsets only* (``mesh`` is a floor, not a competitor). With ``motion`` the masks above its median are used.
    """
    ok = np.isfinite(values).all(axis=1)
    if motion is not None:
        fast = np.isfinite(motion) & ok
        ok &= motion > np.median(motion[fast])
    v = values[ok]
    n_off = len(OFFSETS)
    best = np.bincount(v[:, :n_off].argmin(axis=1), minlength=n_off) / max(len(v), 1)
    rows = []
    for j, col in enumerate(COLUMNS):
        rows.append(
            {
                "column": col, "n": len(v),
                "median": float(np.median(v[:, j])) if len(v) else float("nan"),
                "p90": float(np.percentile(v[:, j], 90)) if len(v) else float("nan"),
                "best": float(best[j]) if j < n_off else float("nan"),
                "d_vs0": float(np.median(v[:, j] - v[:, ZERO]) if len(v) else np.nan),
                "better_than_0": float(np.mean(v[:, j] < v[:, ZERO])) if len(v) else float("nan"),
            }
        )  # fmt: skip
    return rows


def print_table(title: str, rows: list[dict]) -> None:
    print(f"\n{title} (n masks = {rows[0]['n']})")
    print(f"{'column':>8} {'median_m':>10} {'p90_m':>10} {'best_share':>11} {'d_vs_off0_m':>12} {'better_than_0':>14}")
    for r in rows:
        print(
            f"{r['column']:>8} {r['median']:10.4f} {r['p90']:10.4f} {r['best']:11.3f} "
            f"{r['d_vs0']:12.4f} {r['better_than_0']:14.3f}"
        )


def run_scene(data: Path, scene: str, out: Path, gt_dir: Path, ids_dir: Path) -> tuple[np.ndarray, np.ndarray]:
    """Run one scene; returns (values (masks, 6), translation motion (masks,)) and writes the two CSVs."""
    from scipy.spatial import cKDTree

    from scene_graph_c.detections import render_mesh_depth
    from scene_graph_c.render import build_render_scene, face_instance_ids, load_scene_mesh

    paths = scene_paths(data / "data", scene)
    cam, poses_by_name = load_colmap(paths.colmap)
    poses = {frame_index(n): T for n, T in poses_by_name.items()}
    K = depth_intrinsics(cam.K, (cam.width, cam.height), DEPTH_SIZE)
    thing_ids = thing_ids_from_graph(json.loads((gt_dir / f"{scene}.json").read_text()))
    with np.load(ids_dir / f"{scene}_ids_depthres.npz") as z:
        frames, ids = z["frames"], z["ids"]
    vertices, faces, vertex_ids, _ = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
    scene_mesh = build_render_scene(vertices, faces, face_instance_ids(faces, vertex_ids))
    trees = {o: cKDTree(vertices[vertex_ids == o]) for o in thing_ids if (vertex_ids == o).any()}

    n_depth = depth_frame_count(paths.depth)
    wanted = {int(f) + o for f in frames for o in OFFSETS if 0 <= int(f) + o < n_depth}
    raw = read_depth_frames(paths.depth, wanted)

    mask_rows: list[list] = []
    frame_rows: list[list] = []
    for f, id_map in zip(frames, ids, strict=True):
        f = int(f)
        masks = [m for m in oracle_masks(id_map, thing_ids) if m[0] in trees and m[2].sum() >= MIN_MASK_PX]
        if not masks or f not in poses:
            continue
        depth_by_col = {
            col: clean_depth(depth_to_metres(raw[f + o]).astype(np.float32), DEFAULT_PARAMS)
            for col, o in zip(COLUMNS, OFFSETS, strict=False)
            if f + o in raw
        }
        depth_by_col["mesh"] = clean_depth(render_mesh_depth(scene_mesh, K, poses[f]), DEFAULT_PARAMS)
        motion = camera_motion(poses, f)
        frame_vals = []
        for obj, label, mask in masks:
            vals, npts = [], []
            for col in COLUMNS:
                pts = clean_and_lift(mask, depth_by_col[col], K, poses[f]) if col in depth_by_col else None
                vals.append(median_distance(trees[obj], pts))
                npts.append(0 if pts is None else len(pts))
            frame_vals.append(vals)
            mask_rows.append([f, obj, label, int(mask.sum()), *motion, *npts, *vals])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # a frame whose masks all lack points gives NaN
            frame_rows.append([f, len(masks), *np.nanmedian(np.array(frame_vals), axis=0)])

    out.mkdir(parents=True, exist_ok=True)
    write_csv(
        out / f"{scene}_lag_masks.csv",
        ["frame", "object_id", "label", "n_px", "cam_t_m", "cam_r_deg"]
        + [f"npts_{c}" for c in COLUMNS] + [f"med_{c}" for c in COLUMNS],
        mask_rows,
    )  # fmt: skip
    write_csv(out / f"{scene}_lag_frames.csv", ["frame", "n_masks"] + [f"med_{c}" for c in COLUMNS], frame_rows)
    cols = len(COLUMNS)
    arr = np.array([r[-cols:] for r in mask_rows], dtype=float).reshape(-1, cols)
    speed = np.array([r[4] for r in mask_rows], dtype=float)
    return arr, speed


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", default="/data", help="ScanNet++ root (holds data/<scene>)")
    p.add_argument("--out", default="/outputs/depth_lag")
    p.add_argument("--gt-graphs", default="/outputs/gt_graphs")
    p.add_argument("--ids", default="/outputs/visibility", help="directory with <scene>_ids_depthres.npz")
    p.add_argument("--scenes", nargs="+", required=True)
    args = p.parse_args(argv)
    all_vals, all_speed = [], []
    for scene in args.scenes:
        vals, speed = run_scene(Path(args.data), scene, Path(args.out), Path(args.gt_graphs), Path(args.ids))
        print_table(f"{scene}: median distance to GT instance vertices, all masks", summarise(vals))
        print_table(f"{scene}: fast half (camera translation per frame above median)", summarise(vals, speed))
        all_vals.append(vals)
        all_speed.append(speed)
    if len(args.scenes) > 1:
        vals, speed = np.concatenate(all_vals), np.concatenate(all_speed)
        print_table("POOLED: all masks", summarise(vals))
        print_table("POOLED: fast half", summarise(vals, speed))


if __name__ == "__main__":
    sys.exit(main())
