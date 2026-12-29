"""Per-frame detections in 3D: the interface between the 2D stages and the 3D stages (pipeline stages [2]-[3]).

Conventions
-----------
* A :class:`Detection` is one cleaned mask lifted to the world frame: ``points`` (N, 3) float32 metres,
  ``n_pixels`` the mask size at depth resolution *before* cleaning, ``instance_id`` the GT objectId (oracle masks)
  or -1, ``box_xyxy`` (x0, y0, x1, y1) in RGB pixels (approximate for oracle masks).
* Masks are given at depth resolution (``resize_nearest`` an RGB-resolution mask first, D-20), with the depth ``K``
  from ``scannetpp.depth_intrinsics``.
* Depth source: ``"iphone"`` is ``depth.bin`` frame ``frame + depth_offset`` (same index as the COLMAP frame at
  offset 0, D-19; the offset serves the lag test), ``"mesh"`` is the mesh rendered at depth resolution (D-4).
* Files: :func:`save_detections` writes one compressed npz (concatenated points + offsets).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scene_graph_c.cleaning import DEFAULT_PARAMS, CleaningParams, clean_and_lift
from scene_graph_c.lifting import depth_to_metres
from scene_graph_c.scannetpp import DEPTH_SIZE, depth_frame_count, read_depth_frames

DEPTH_SOURCES = ("iphone", "mesh")


@dataclass(frozen=True)
class Detection:
    """One object seen in one frame, as world-frame points (see the module docstring)."""

    frame: int
    label: str
    score: float
    points: np.ndarray
    n_pixels: int
    instance_id: int
    box_xyxy: np.ndarray
    # index of the detection in its stored segmentation frame file (real segmenters), -1 otherwise; it keys the CLIP
    # crop embedding of the detection (scripts/embed_crops.py). Not written to detections.npz.
    source_index: int = -1


@dataclass(frozen=True)
class RawMask:
    """A 2D detection before lifting: ``mask`` at depth resolution; ``box_xyxy`` in RGB pixels."""

    label: str
    score: float
    mask: np.ndarray
    instance_id: int
    box_xyxy: np.ndarray
    source_index: int = -1  # see Detection.source_index


def lift_masks(
    frame: int,
    masks: list[RawMask],
    depth_clean: np.ndarray,
    K_depth: np.ndarray,
    T_cam2world: np.ndarray,
    params: CleaningParams = DEFAULT_PARAMS,
) -> list[Detection]:
    """Lift masks with an already cleaned depth map (``cleaning.clean_depth``); drop those with too few points."""
    out: list[Detection] = []
    for m in masks:
        pts = clean_and_lift(m.mask, depth_clean, K_depth, T_cam2world, params)
        if pts is not None:
            out.append(
                Detection(
                    frame, m.label, float(m.score), pts, int(m.mask.sum()), int(m.instance_id),
                    np.asarray(m.box_xyxy, dtype=np.float32), int(m.source_index),
                )
            )  # fmt: skip
    return out


def iphone_depth_frames(depth_bin: str | Path, frames: list[int], depth_offset: int = 0) -> dict[int, np.ndarray]:
    """{frame: depth in metres (192, 256) float32} from ``depth.bin`` frame ``frame + depth_offset``.

    Frames whose shifted index is outside the file are left out of the result.
    """
    n = depth_frame_count(depth_bin)
    shifted = {f: f + depth_offset for f in frames if 0 <= f + depth_offset < n}
    raw = read_depth_frames(depth_bin, set(shifted.values()))
    return {f: depth_to_metres(raw[i]).astype(np.float32) for f, i in shifted.items()}


def render_mesh_depth(render_scene, K_depth: np.ndarray, T_cam2world: np.ndarray) -> np.ndarray:
    """Mesh z-depth (metres, float32, 0 = no hit) at depth resolution; needs open3d (``render.build_render_scene``)."""
    from scene_graph_c.render import render_depth_and_ids

    return render_depth_and_ids(render_scene, K_depth, T_cam2world, DEPTH_SIZE[0], DEPTH_SIZE[1])[0]


def save_detections(path: str | Path, detections: list[Detection]) -> None:
    """Write detections to one compressed npz (points concatenated, ``offsets`` of length n + 1)."""
    n = len(detections)
    sizes = [len(d.points) for d in detections]
    points = np.concatenate([d.points for d in detections]) if n else np.zeros((0, 3), np.float32)
    with Path(path).open("wb") as f:  # a file object: numpy would append ".npz" to a bare path
        _write_npz(f, detections, points, sizes)


def _write_npz(f, detections: list[Detection], points: np.ndarray, sizes: list[int]) -> None:
    n = len(detections)
    np.savez_compressed(
        f,
        frame=np.array([d.frame for d in detections], dtype=np.int64),
        label=np.array([d.label for d in detections], dtype=str),
        score=np.array([d.score for d in detections], dtype=np.float64),
        n_pixels=np.array([d.n_pixels for d in detections], dtype=np.int64),
        instance_id=np.array([d.instance_id for d in detections], dtype=np.int64),
        box_xyxy=np.array([d.box_xyxy for d in detections], dtype=np.float32).reshape(n, 4),
        points=points.astype(np.float32),
        offsets=np.concatenate([[0], np.cumsum(sizes)]).astype(np.int64),
    )


def load_detections(path: str | Path) -> list[Detection]:
    """Inverse of :func:`save_detections`.

    Every array of the npz is decompressed once (indexing an ``NpzFile`` decompresses the member on each access).
    """
    with np.load(path) as z:
        arrays = {name: z[name] for name in z.files}
    off, points = arrays["offsets"], arrays["points"]
    frame, label, score = arrays["frame"], arrays["label"], arrays["score"]
    n_pixels, instance_id, box = arrays["n_pixels"], arrays["instance_id"], arrays["box_xyxy"]
    return [
        Detection(
            frame=int(frame[i]),
            label=str(label[i]),
            score=float(score[i]),
            points=points[off[i] : off[i + 1]].copy(),
            n_pixels=int(n_pixels[i]),
            instance_id=int(instance_id[i]),
            box_xyxy=box[i].copy(),
        )
        for i in range(len(off) - 1)
    ]
