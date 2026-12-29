"""Support ratio of a fused object: detected frames / frames in which the object should have been visible (D-9, v3).

A real object is detected in most of the frames that can see it. A fragment (a piece of a wall, a half-object, a
duplicate) is detected in a few frames and "expected" in many, so its ratio is low. The ratio does not depend on the
scene length, unlike the absolute frame count ``k``.

Inference-legal: only the COLMAP poses, the depth intrinsics and the (iPhone) depth maps are used. The mesh, GT and
annotations never enter.

Conventions
    * ``poses[f]`` is ``T_cam2world`` (4x4, ``p_world = T @ p_cam``), as in ``lifting``; the camera frame
      is OpenCV (x right, y down, z forward), pixels ``(u, v)`` with integer coordinates at pixel centres, depth is
      z-depth. ``K_depth`` belongs to the depth resolution (192 x 256 for ScanNet++ iPhone depth).
    * ``depth_maps[f]`` is float metres at depth resolution (``pipeline._depth_maps`` / ``iphone_depth_frames`` give
      float32 (192, 256)); 0, NaN or inf mean "no measurement" (unknown, counted as NOT occluded).
    * An object is expected visible in a frame if at least ``min_visible_fraction`` of up to ``sample_points`` points
      (an evenly spaced, deterministic subsample of the fused points, in their stored order) are visible: the point
      lies in front of the camera with ``0 < z <= max_range``, projects to a pixel inside the depth image minus
      ``border_px`` on every side, and the depth value there is not smaller than ``z - occlusion_margin`` (something
      much nearer in the same pixel occludes it). Frames without a pose or without a depth map are never expected
      (nothing can be projected or judged), unless the object was detected in them (see below).
    * Detected frames are ``FusedObject.frames``: the frames whose view survived the view rejection of the fusion. A
      frame whose view was rejected is not counted as detected, but it still counts as expected if the object passes the
      visibility test there, so rejected views can lower the ratio. The ``k_min`` filter uses the same kept frames.
    * Frames where the object was detected count as expected (union), so ``ratio <= 1``.
    * Size rules (off in the frozen settings, notebook 17): the size of an object is the longest side of its ``bbox``,
      the stored percentile box. :func:`bring_back` returns small objects that the filter rejected although they were
      detected often; :func:`split_by_size` takes out the large ones.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SupportParams:
    """Thresholds of the expected-visibility test (module doc)."""

    min_visible_fraction: float = 0.5  # share of the sampled points that must be visible for the frame to be expected
    occlusion_margin: float = 0.10  # m; the depth map may be this much nearer than the point before it occludes it
    max_range: float = 4.0  # m; points farther than this from the camera (along z) are not expected to be seen
    border_px: int = 4  # pixels at every image border that do not count as inside
    sample_points: int = 64  # at most this many object points are projected per frame


def sample_object_points(points: np.ndarray, n: int) -> np.ndarray:
    """At most ``n`` points, evenly spaced over the stored order (deterministic), float64 (M, 3)."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(pts) <= n:
        return pts
    return pts[np.linspace(0, len(pts) - 1, n).round().astype(int)]


def visible_fraction(
    points: np.ndarray, T_cam2world: np.ndarray, K_depth: np.ndarray, depth: np.ndarray, params: SupportParams
) -> float:
    """Fraction of ``points`` (N, 3 world) that are visible in one frame (module doc); 0 for no points."""
    if len(points) == 0:
        return 0.0
    T = np.asarray(T_cam2world, dtype=np.float64)
    cam = (np.asarray(points, dtype=np.float64) - T[:3, 3]) @ T[:3, :3]  # R^T (p - t), rows are camera-frame points
    z = cam[:, 2]
    height, width = depth.shape
    ok = (z > 1e-6) & (z <= params.max_range)
    safe_z = np.where(ok, z, 1.0)
    u = K_depth[0, 0] * cam[:, 0] / safe_z + K_depth[0, 2]
    v = K_depth[1, 1] * cam[:, 1] / safe_z + K_depth[1, 2]
    ui, vi = np.floor(u + 0.5).astype(int), np.floor(v + 0.5).astype(int)
    b = params.border_px
    ok &= (ui >= b) & (ui <= width - 1 - b) & (vi >= b) & (vi <= height - 1 - b)
    d = np.zeros(len(z))
    d[ok] = depth[vi[ok], ui[ok]]
    unknown = ~np.isfinite(d) | (d <= 0)
    occluded = ~unknown & (d < z - params.occlusion_margin)
    return float((ok & ~occluded).mean())


def expected_visible_frames(
    points: np.ndarray,
    frames: list[int],
    poses: dict[int, np.ndarray],
    K_depth: np.ndarray,
    depth_maps: dict[int, np.ndarray],
    params: SupportParams,
) -> list[int]:
    """The frames (of ``frames``, in the given order) in which the object with world ``points`` is expected visible."""
    sample = sample_object_points(points, params.sample_points)
    out = []
    for f in frames:
        if f not in poses or f not in depth_maps:
            continue
        if (
            visible_fraction(sample, poses[f], K_depth, np.asarray(depth_maps[f]), params)
            >= params.min_visible_fraction
        ):
            out.append(f)
    return out


def support_ratio(
    obj: Any,
    frames: list[int],
    poses: dict[int, np.ndarray],
    K_depth: np.ndarray,
    depth_maps: dict[int, np.ndarray],
    params: SupportParams,
) -> tuple[float, int, int]:
    """``(ratio, n_detected_frames, n_expected_frames)`` of a fused object (needs ``obj.points`` and ``obj.frames``).

    Detected = ``obj.frames``, the frames of its kept views (rejected views do not count, see the module doc).
    Expected = frames in which the object is expected visible, united with its detected frames; ratio = detected /
    expected (0 when there is nothing expected).
    """
    detected = {int(f) for f in obj.frames}
    expected = set(expected_visible_frames(obj.points, frames, poses, K_depth, depth_maps, params)) | detected
    return (len(detected) / len(expected) if expected else 0.0), len(detected), len(expected)


def filter_by_support(
    objects: Sequence[Any], ratios: Sequence[Any] | Mapping[int, Any], min_support: float, k_min: int
) -> list:
    """The objects with at least ``k_min`` detected frames and a support ratio of at least ``min_support``.

    ``ratios`` is parallel to ``objects`` or a mapping ``object.id -> entry``; an entry is either the tuple of
    :func:`support_ratio` or a bare float ratio (then the detected frames are ``len(obj.frames)``). Order is kept; ids
    are not renumbered.
    """
    kept = []
    for i, obj in enumerate(objects):
        entry = ratios[obj.id] if isinstance(ratios, Mapping) else ratios[i]
        ratio, n_detected = (entry[0], entry[1]) if isinstance(entry, tuple) else (float(entry), len(obj.frames))
        if n_detected >= k_min and ratio >= min_support:
            kept.append(obj)
    return kept


def longest_side(obj: Any) -> float:
    """Longest side of ``obj.bbox`` (2, 3) in metres."""
    return float((obj.bbox[1] - obj.bbox[0]).max())


def bring_back(
    kept: Sequence[Any],
    rejected: Sequence[Any],
    entries: Mapping[int, tuple[float, int, int]],
    min_score: float,
    max_size: float,
    copy_dist: float,
    copy_size_share: float,
) -> list:
    """The ``rejected`` objects that come back, best first: longest side below ``max_size`` and detected frames x
    support ratio at least ``min_score`` (``entries``: object id -> :func:`support_ratio`).

    They are taken in falling order of that score (ties: input order). One is left out if an accepted object (``kept``
    or already brought back) of the same class has its centroid within ``max(copy_dist, copy_size_share * the smaller
    of the two longest sides)``: it would be a second copy of that object.
    """

    def score(o: Any) -> float:
        ratio, n_detected, _ = entries[o.id]
        return ratio * n_detected

    def is_copy(o: Any, other: Any) -> bool:
        near = max(copy_dist, copy_size_share * min(longest_side(o), longest_side(other)))
        return o.label == other.label and float(np.linalg.norm(o.centroid - other.centroid)) <= near

    back: list = []
    small = [o for o in rejected if longest_side(o) < max_size and score(o) >= min_score]
    for o in sorted(small, key=score, reverse=True):  # stable: ties stay in input order
        if not any(is_copy(o, other) for other in (*kept, *back)):
            back.append(o)
    return back


def split_by_size(objects: Sequence[Any], max_size: float) -> tuple[list, list]:
    """``(objects with a longest side below max_size, the others)``, both in input order."""
    small = [o for o in objects if longest_side(o) < max_size]
    return small, [o for o in objects if longest_side(o) >= max_size]
