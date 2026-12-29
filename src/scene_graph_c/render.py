"""Rendering the ScanNet++ mesh to z-depth and instance-id maps (verification V3/V4/V8).

Conventions (see lifting.py for the shared ones, D-16..D-22)
------------------------------------------------------------
* Rays go through pixel centres: pixel ``(u, v)`` (integers at centres, D-18) has the camera-frame
  direction ``((u - cx) / fx, (v - cy) / fy, 1)``. Poses are ``T_cam2world`` (D-17).
* The ray direction is *not* normalised: its camera z component is 1. Open3D measures the hit
  parameter ``t`` in units of the direction length, so ``t`` is directly the z-depth in metres
  (D-19), not the distance along the ray.
* Output depth is float32 metres, 0 where no surface is hit. Output ids are int32 GT instance ids
  (``objectId`` of ``segments_anno.json``), -1 where nothing is hit or the hit face is unannotated.
* Instance ids per vertex: ``segments.json`` gives a segment index per mesh vertex and
  ``segments_anno.json`` groups segments into objects. A *face* takes the id that at least two of
  its three vertices share (majority); if all three differ it takes the id of its first vertex.
* Heavy packages (open3d) are imported inside the functions that need them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

NO_ID = -1


def load_segments(
    segments_json: str | Path, segments_anno_json: str | Path
) -> tuple[np.ndarray, dict[int, tuple[int, str]]]:
    """Read per-vertex segment indices and the segment -> (objectId, label) map."""
    seg_indices = np.asarray(json.loads(Path(segments_json).read_text())["segIndices"], dtype=np.int64)
    anno = json.loads(Path(segments_anno_json).read_text())
    seg_to_object: dict[int, tuple[int, str]] = {}
    for group in anno["segGroups"]:
        for seg in group["segments"]:
            seg_to_object[int(seg)] = (int(group["objectId"]), str(group["label"]))
    return seg_indices, seg_to_object


def vertex_instance_ids(seg_indices: np.ndarray, seg_to_object: dict[int, tuple[int, str]]) -> np.ndarray:
    """Per-vertex GT instance id (``objectId``); -1 for vertices whose segment is in no group."""
    lookup = {seg: obj for seg, (obj, _) in seg_to_object.items()}
    return np.array([lookup.get(int(s), NO_ID) for s in seg_indices], dtype=np.int32)


def vertex_labels(seg_indices: np.ndarray, seg_to_object: dict[int, tuple[int, str]]) -> np.ndarray:
    """Per-vertex raw ScanNet++ label (string); empty string for unannotated vertices."""
    lookup = {seg: label for seg, (_, label) in seg_to_object.items()}
    return np.array([lookup.get(int(s), "") for s in seg_indices], dtype=object)


def face_instance_ids(faces: np.ndarray, vertex_ids: np.ndarray) -> np.ndarray:
    """Per-face instance id from per-vertex ids: majority of the three vertices, else the first vertex."""
    a, b, c = vertex_ids[faces[:, 0]], vertex_ids[faces[:, 1]], vertex_ids[faces[:, 2]]
    return np.where((a == b) | (a == c), a, np.where(b == c, b, a)).astype(np.int32)


FLOOR_UP_NORMAL_Z = 0.7  # a floor vertex with a normal z above this faces up
FLOOR_TRIM_M = 0.01  # floor vertices further than this from the fitted plane are outliers
FLOOR_TRIM_ITERATIONS = 2


def _plane_fit(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(centre, unit normal) of the least-squares plane through ``points`` (SVD)."""
    centre = points.mean(axis=0)
    return centre, np.linalg.svd(points - centre, full_matrices=False)[2][-1]


def _trimmed_plane_fit(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Plane fit refitted ``FLOOR_TRIM_ITERATIONS`` times on the inliers (residual < ``FLOOR_TRIM_M``)."""
    centre, normal = _plane_fit(points)
    for _ in range(FLOOR_TRIM_ITERATIONS):
        inliers = np.abs((points - centre) @ normal) < FLOOR_TRIM_M
        if inliers.sum() < 3:
            break
        centre, normal = _plane_fit(points[inliers])
    return centre, normal


def floor_up_axis(vertices: np.ndarray, floor_mask: np.ndarray, normals: np.ndarray | None = None) -> np.ndarray:
    """Unit normal of the plane fitted to the floor vertices, robust to mislabelled strips (V8, D-32 item 1).

    ``vertices`` is (N, 3) in the world frame and ``floor_mask`` a boolean (N,) selecting the floor-labelled vertices.
    If unit vertex ``normals`` (N, 3) are given, only floor vertices facing up (normal z > ``FLOOR_UP_NORMAL_Z``) are
    used (all of them if fewer than 3 face up). The SVD fit is then trimmed: refitted twice on the vertices within
    1 cm of the plane. The sign is chosen so the normal points from the floor towards the rest of the mesh (the
    centroid of all vertices lies on the positive side), i.e. it is "up".
    """
    mask = np.asarray(floor_mask, dtype=bool)
    if normals is not None and (mask & (normals[:, 2] > FLOOR_UP_NORMAL_Z)).sum() >= 3:
        mask = mask & (normals[:, 2] > FLOOR_UP_NORMAL_Z)
    floor = vertices[mask]
    if len(floor) < 3:
        raise ValueError("need at least 3 floor vertices to fit a plane")
    centre, normal = _trimmed_plane_fit(floor)
    if (vertices.mean(axis=0) - centre) @ normal < 0:
        normal = -normal
    return normal / np.linalg.norm(normal)


@dataclass
class RenderScene:
    """A triangle mesh prepared for ray casting, with one GT instance id per face."""

    scene: Any  # open3d.t.geometry.RaycastingScene
    face_ids: np.ndarray  # (F,) int32


def build_render_scene(vertices: np.ndarray, faces: np.ndarray, face_ids: np.ndarray | None = None) -> RenderScene:
    """Put a mesh into an Open3D ``RaycastingScene``. ``face_ids`` defaults to -1 for every face."""
    import open3d as o3d  # ty: ignore[import-not-found]

    if face_ids is None:
        face_ids = np.full(len(faces), NO_ID, dtype=np.int32)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(
        o3d.core.Tensor(np.ascontiguousarray(vertices, dtype=np.float32)),
        o3d.core.Tensor(np.ascontiguousarray(faces, dtype=np.uint32)),
    )
    return RenderScene(scene=scene, face_ids=np.asarray(face_ids, dtype=np.int32))


def load_scene_mesh(mesh_ply: str | Path, segments_json: str | Path, segments_anno_json: str | Path):
    """Load a ScanNet++ mesh with its annotation.

    Returns (vertices (N, 3) float64, faces (F, 3) int64, vertex_ids (N,) int32, vertex_labels (N,) object).
    """
    import open3d as o3d  # ty: ignore[import-not-found]

    mesh = o3d.io.read_triangle_mesh(str(mesh_ply))
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.triangles, dtype=np.int64)
    seg_indices, seg_to_object = load_segments(segments_json, segments_anno_json)
    if len(seg_indices) != len(vertices):
        raise ValueError(f"{len(seg_indices)} segIndices for {len(vertices)} mesh vertices")
    return vertices, faces, vertex_instance_ids(seg_indices, seg_to_object), vertex_labels(seg_indices, seg_to_object)


def pixel_rays(K: np.ndarray, T_cam2world: np.ndarray, width: int, height: int) -> np.ndarray:
    """(height, width, 6) float32 rays [origin, direction] in the world frame, through pixel centres.

    The direction has camera z = 1 (not unit length), so a hit parameter ``t`` equals the z-depth.
    """
    v, u = np.mgrid[0:height, 0:width].astype(np.float64)
    d_cam = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones_like(u)], axis=-1)
    d_world = d_cam @ T_cam2world[:3, :3].T
    origin = np.broadcast_to(T_cam2world[:3, 3], d_world.shape)
    return np.concatenate([origin, d_world], axis=-1).astype(np.float32)


def render_depth_and_ids(
    scene: RenderScene, K: np.ndarray, T_cam2world: np.ndarray, width: int, height: int
) -> tuple[np.ndarray, np.ndarray]:
    """Render z-depth (metres, float32, 0 = no hit) and instance ids (int32, -1 = none), both (height, width).

    ``K`` must belong to the ``width`` x ``height`` image (use ``lifting.rescale_intrinsics``).
    """
    import open3d as o3d  # ty: ignore[import-not-found]

    rays = pixel_rays(K, T_cam2world, width, height).reshape(-1, 6)
    hits = scene.scene.cast_rays(o3d.core.Tensor(rays))
    t = hits["t_hit"].numpy().reshape(height, width)
    prim = hits["primitive_ids"].numpy().reshape(height, width).astype(np.int64)
    hit = np.isfinite(t) & (prim != 0xFFFFFFFF)
    depth = np.where(hit, t, 0.0).astype(np.float32)
    ids = np.full((height, width), NO_ID, dtype=np.int32)
    ids[hit] = scene.face_ids[prim[hit]]
    return depth, ids
