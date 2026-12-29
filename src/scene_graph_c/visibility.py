"""How many frames, and how many pixels, each GT instance occupies (D-5 guard rails, R-1 by-product).

Conventions
-----------
* Input per frame is a GT instance-id map from ``render.render_depth_and_ids``: int32 ``objectId`` per pixel,
  ``render.NO_ID`` (-1) where nothing annotated is hit. Ids < 0 are never counted.
* Two resolutions: full RGB (1920x1440, COLMAP ``K``) and depth (256x192, ``K`` rescaled per D-20).
* An instance is *visible* in a frame at a resolution when it covers >= 1 pixel there. Pixel area is the plain
  pixel count (occlusion by other instances is already in the rendered ids; no clipping to the image beyond it).
* Frames are identified by their video index (``scannetpp.frame_index``) and kept in the order given.
* Statistics over *visible* frames only (median, max); an instance never visible gets 0 for every number and
  ``best_frame`` = -1. "Largest area" refers to the full-resolution area; ties go to the earliest frame.
* Heavy packages (open3d) are imported inside the functions that need them.
"""

from __future__ import annotations

import csv
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

NO_ID = -1
CSV_COLUMNS = (
    "objectId",
    "label",
    "n_frames_visible",
    "n_frames_visible_depth",
    "median_area_px",
    "max_area_px",
    "median_area_depth_px",
    "max_area_depth_px",
    "best_frame",
)


def count_pixels(ids: np.ndarray) -> dict[int, int]:
    """Pixels per instance id of one id map, ``{objectId: n_pixels}``; ids < 0 (no hit) are left out."""
    values, counts = np.unique(ids[ids >= 0], return_counts=True)
    return {int(v): int(c) for v, c in zip(values, counts, strict=True)}


def area_matrix(per_frame_counts: Sequence[dict[int, int]], object_ids: Sequence[int]) -> np.ndarray:
    """(n_frames, n_instances) int64 pixel areas; column j is ``object_ids[j]``, absent instances count 0.

    Raises ValueError for an id that is not in ``object_ids`` (a render and an annotation that disagree).
    """
    column = {int(o): j for j, o in enumerate(object_ids)}
    areas = np.zeros((len(per_frame_counts), len(object_ids)), dtype=np.int64)
    for i, counts in enumerate(per_frame_counts):
        for obj, n in counts.items():
            if obj not in column:
                raise ValueError(f"frame {i}: instance id {obj} is not in the annotation")
            areas[i, column[obj]] = n
    return areas


def n_visible(areas: np.ndarray) -> np.ndarray:
    """Number of frames with >= 1 pixel, per instance (column)."""
    return (areas >= 1).sum(axis=0)


def median_visible(areas: np.ndarray) -> np.ndarray:
    """Median area over the frames where the instance is visible, per column; 0.0 if never visible."""
    masked = np.where(areas >= 1, areas, np.nan).astype(np.float64)
    out = np.zeros(areas.shape[1])
    seen = (areas >= 1).any(axis=0)
    out[seen] = np.nanmedian(masked[:, seen], axis=0)
    return out


@dataclass(frozen=True)
class InstanceVisibility:
    """Visibility numbers of one GT instance (see the module docstring for the conventions)."""

    object_id: int
    label: str
    n_frames: int
    n_frames_depth: int
    median_area: float
    max_area: int
    median_area_depth: float
    max_area_depth: int
    best_frame: int  # frame index with the largest full-resolution area, -1 if never visible


def summarise(
    object_ids: Sequence[int],
    labels: dict[int, str],
    frames: Sequence[int],
    areas_full: np.ndarray,
    areas_depth: np.ndarray,
) -> list[InstanceVisibility]:
    """One ``InstanceVisibility`` per instance, in the order of ``object_ids``.

    ``areas_*`` are ``area_matrix`` results of the same frames (rows, ``frames[i]`` = frame index of row i).
    """
    if areas_full.shape != areas_depth.shape or areas_full.shape[0] != len(frames):
        raise ValueError("area matrices and frame list disagree in shape")
    nv_full, nv_depth = n_visible(areas_full), n_visible(areas_depth)
    med_full, med_depth = median_visible(areas_full), median_visible(areas_depth)
    max_full = areas_full.max(axis=0) if len(frames) else np.zeros(len(object_ids), dtype=np.int64)
    max_depth = areas_depth.max(axis=0) if len(frames) else np.zeros(len(object_ids), dtype=np.int64)
    best_row = areas_full.argmax(axis=0) if len(frames) else np.zeros(len(object_ids), dtype=np.int64)
    out = []
    for j, obj in enumerate(object_ids):
        best = int(frames[int(best_row[j])]) if nv_full[j] else -1
        out.append(
            InstanceVisibility(
                int(obj), labels.get(int(obj), ""), int(nv_full[j]), int(nv_depth[j]),
                float(med_full[j]), int(max_full[j]), float(med_depth[j]), int(max_depth[j]), best,
            )
        )  # fmt: skip
    return out


def write_csv(path: str | Path, rows: Sequence[InstanceVisibility]) -> None:
    """Write the per-instance CSV with the columns of ``CSV_COLUMNS``."""
    with Path(path).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow(
                [r.object_id, r.label, r.n_frames, r.n_frames_depth, f"{r.median_area:.1f}", r.max_area,
                 f"{r.median_area_depth:.1f}", r.max_area_depth, r.best_frame]
            )  # fmt: skip


def read_csv(path: str | Path) -> list[InstanceVisibility]:
    """Inverse of ``write_csv``."""
    with Path(path).open(newline="") as f:
        return [
            InstanceVisibility(
                int(r["objectId"]), r["label"], int(r["n_frames_visible"]), int(r["n_frames_visible_depth"]),
                float(r["median_area_px"]), int(r["max_area_px"]), float(r["median_area_depth_px"]),
                int(r["max_area_depth_px"]), int(r["best_frame"]),
            )
            for r in csv.DictReader(f)
        ]  # fmt: skip


# ---- Rendering (needs open3d) ---------------------------------------------------------------------------------------

_WORKER: dict = {}


def _init_worker(scene_dir: str) -> None:
    """Pool initialiser: every process builds its own ray-casting scene (it cannot be pickled)."""
    from scene_graph_c.render import build_render_scene, face_instance_ids, load_scene_mesh
    from scene_graph_c.scannetpp import DEPTH_SIZE, depth_intrinsics, load_colmap, scene_paths

    paths = scene_paths(Path(scene_dir).parent, Path(scene_dir).name)
    vertices, faces, vertex_ids, _ = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
    camera, _ = load_colmap(paths.colmap)
    _WORKER["scene"] = build_render_scene(vertices, faces, face_instance_ids(faces, vertex_ids))
    _WORKER["K_full"] = camera.K
    _WORKER["size_full"] = (camera.width, camera.height)
    _WORKER["K_depth"] = depth_intrinsics(camera.K, (camera.width, camera.height))
    _WORKER["size_depth"] = DEPTH_SIZE


def _render_one(task: tuple[int, np.ndarray, bool]) -> tuple:
    """Render one frame at both resolutions -> (frame, counts full, counts depth, depth ids or None, seconds)."""
    from scene_graph_c.render import render_depth_and_ids

    frame, T, keep = task
    t0 = time.perf_counter()
    w, h = _WORKER["size_full"]
    _, ids_full = render_depth_and_ids(_WORKER["scene"], _WORKER["K_full"], T, w, h)
    wd, hd = _WORKER["size_depth"]
    _, ids_depth = render_depth_and_ids(_WORKER["scene"], _WORKER["K_depth"], T, wd, hd)
    seconds = time.perf_counter() - t0
    return frame, count_pixels(ids_full), count_pixels(ids_depth), (ids_depth if keep else None), seconds


def render_counts(
    scene_dir: str | Path, poses: dict[int, np.ndarray], n_proc: int = 4, keep_depth_ids: bool = False
) -> tuple[list[int], list[dict[int, int]], list[dict[int, int]], np.ndarray | None, list[float]]:
    """Render every frame of ``poses`` ({frame index: T_cam2world}) and count pixels per instance.

    ``scene_dir`` is ``<data>/data/<scene>``. Returns (frames sorted, counts full res, counts depth res,
    depth-res id maps (n_frames, 192, 256) int32 or None, seconds per frame). Uses ``n_proc`` processes
    (1 = in this process); frames are processed in order, results are returned in frame order.
    """
    frames = sorted(poses)
    tasks = [(f, poses[f], keep_depth_ids) for f in frames]
    if n_proc <= 1:
        _init_worker(str(scene_dir))
        results = [_render_one(t) for t in tasks]
    else:
        import multiprocessing as mp

        with mp.get_context("fork").Pool(n_proc, _init_worker, (str(scene_dir),)) as pool:
            results = pool.map(_render_one, tasks, chunksize=4)
    ids = np.stack([r[3] for r in results]) if keep_depth_ids else None
    return frames, [r[1] for r in results], [r[2] for r in results], ids, [r[4] for r in results]
