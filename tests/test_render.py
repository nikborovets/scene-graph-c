from __future__ import annotations

import json

import numpy as np
import pytest

from scene_graph_c.lifting import rescale_intrinsics
from scene_graph_c.render import (
    face_instance_ids,
    floor_up_axis,
    load_segments,
    vertex_instance_ids,
    vertex_labels,
)

K = np.array([[100.0, 0.0, 49.5], [0.0, 100.0, 39.5], [0.0, 0.0, 1.0]])  # 100 x 80 image
W, H = 100, 80


def look_down_z() -> np.ndarray:
    """Camera at the origin looking along world +x (camera z -> world x, camera x -> world -y, y -> -z)."""
    T = np.eye(4)
    T[:3, :3] = np.array([[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])
    return T


def wall(x: float, y0: float, y1: float, z0: float, z1: float, base: int = 0):
    """Two triangles of a rectangle in the plane x = const."""
    verts = np.array([[x, y0, z0], [x, y1, z0], [x, y1, z1], [x, y0, z1]], dtype=float)
    faces = np.array([[0, 1, 2], [0, 2, 3]]) + base
    return verts, faces


# --- numpy-only parts ----------------------------------------------------------------------------


def test_face_ids_majority_and_first_vertex() -> None:
    vertex_ids = np.array([5, 5, 7, 1, 2, 3], dtype=np.int32)
    faces = np.array([[0, 1, 2], [2, 0, 1], [1, 2, 0], [3, 4, 5], [2, 3, 4]])
    # majority 5 for the first three faces; all different -> first vertex; (7, 1, 2) -> first vertex 7
    assert face_instance_ids(faces, vertex_ids).tolist() == [5, 5, 5, 1, 7]


def test_segment_maps(tmp_path) -> None:
    (tmp_path / "s.json").write_text(json.dumps({"segIndices": [10, 10, 11, 12]}))
    groups = [
        {"objectId": 3, "label": "floor", "segments": [10]},
        {"objectId": 4, "label": "table", "segments": [11]},
    ]
    (tmp_path / "a.json").write_text(json.dumps({"segGroups": groups}))
    seg, mapping = load_segments(tmp_path / "s.json", tmp_path / "a.json")
    assert vertex_instance_ids(seg, mapping).tolist() == [3, 3, 4, -1]
    assert vertex_labels(seg, mapping).tolist() == ["floor", "floor", "table", ""]


def test_floor_up_axis_tilted_plane() -> None:
    """A noisy tilted floor gives its normal, pointing towards the rest of the mesh."""
    rng = np.random.default_rng(1)
    normal = np.array([0.1, -0.2, 1.0])
    normal /= np.linalg.norm(normal)
    a = np.cross(normal, [1.0, 0.0, 0.0])
    a /= np.linalg.norm(a)
    b = np.cross(normal, a)
    floor = rng.uniform(-3, 3, (500, 1)) * a + rng.uniform(-3, 3, (500, 1)) * b + rng.normal(0, 1e-3, (500, 1)) * normal
    clutter = floor[:50] + 1.0 * normal  # objects above the floor
    vertices = np.vstack([floor, clutter])
    mask = np.arange(len(vertices)) < len(floor)
    up = floor_up_axis(vertices, mask)
    assert np.allclose(up, normal, atol=1e-3)
    assert np.allclose(floor_up_axis(vertices * [1, 1, 1], mask), up)


def test_floor_up_axis_trims_a_mislabelled_strip() -> None:
    xs, ys = np.meshgrid(np.linspace(0, 4, 80), np.linspace(0, 4, 80))
    floor = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], 1)
    xs, ys = np.meshgrid(np.linspace(0.2, 2.0, 40), np.linspace(0.2, 1.0, 40))
    strip = np.stack([xs.ravel(), ys.ravel(), np.full(xs.size, 0.05)], 1)  # 5 cm above the floor, same label
    vertices = np.vstack([floor, strip, [[2.0, 2.0, 1.0]]])
    mask = np.arange(len(vertices)) < len(floor) + len(strip)
    up = floor_up_axis(vertices, mask)
    assert np.degrees(np.arccos(up[2])) < 0.1


def test_floor_up_axis_uses_up_facing_floor_vertices_when_normals_are_given() -> None:
    xs, ys = np.meshgrid(np.linspace(0, 4, 40), np.linspace(0, 4, 40))
    floor = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], 1)
    wall = np.stack([xs.ravel(), np.zeros(xs.size), ys.ravel() * 0.25], 1)  # floor-labelled skirting, normal sideways
    vertices = np.vstack([floor, wall, [[2.0, 2.0, 1.0]]])
    normals = np.vstack([np.tile([0, 0, 1.0], (len(floor), 1)), np.tile([0, 1.0, 0], (len(wall), 1)), [[0, 0, 1.0]]])
    mask = np.arange(len(vertices)) < len(floor) + len(wall)
    assert np.allclose(floor_up_axis(vertices, mask, normals), [0, 0, 1], atol=1e-9)


def test_floor_up_axis_flips_sign_towards_scene() -> None:
    floor = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0.0]])
    above = np.array([[0.5, 0.5, 2.0]])
    mask = np.array([True] * 4 + [False])
    assert np.allclose(floor_up_axis(np.vstack([floor, above]), mask), [0, 0, 1])
    below = np.array([[0.5, 0.5, -2.0]])
    assert np.allclose(floor_up_axis(np.vstack([floor, below]), mask), [0, 0, -1])


# --- ray casting (needs open3d) ----------------------------------------------------------------------


def test_render_plane_depth_and_ids() -> None:
    pytest.importorskip("open3d")
    from scene_graph_c.render import build_render_scene, render_depth_and_ids

    v1, f1 = wall(2.0, -5, 5, -5, 5)
    scene = build_render_scene(v1, f1, np.array([7, 7], dtype=np.int32))
    depth, ids = render_depth_and_ids(scene, K, look_down_z(), W, H)
    # A fronto-parallel wall at x = 2 has z-depth 2 for every pixel, not the (longer) ray distance.
    assert depth.shape == (H, W) and ids.shape == (H, W)
    assert np.abs(depth - 2.0).max() < 1e-3
    assert (ids == 7).all()


def test_render_two_boxes_depth_ids_and_miss() -> None:
    pytest.importorskip("open3d")
    from scene_graph_c.render import build_render_scene, render_depth_and_ids

    # near wall (z-depth 1.5) covers y in [-0.2, 0.2] (camera x) i.e. columns around the centre; far wall at 3.0
    v1, f1 = wall(1.5, -0.2, 0.2, -5, 5)
    v2, f2 = wall(3.0, -0.6, 0.6, -5, 5, base=4)
    scene = build_render_scene(np.vstack([v1, v2]), np.vstack([f1, f2]), np.array([1, 1, 2, 2], dtype=np.int32))
    depth, ids = render_depth_and_ids(scene, K, look_down_z(), W, H)
    row = H // 2
    # camera x = -world y. Pixel column u sees camera-x = (u - cx) / fx * z.
    u_near = int(round(49.5 + 100 * 0.1 / 1.5))  # inside the near wall
    u_far = int(round(49.5 + 100 * 0.5 / 3.0))  # inside the far wall only
    assert abs(depth[row, u_near] - 1.5) < 1e-3 and ids[row, u_near] == 1
    assert abs(depth[row, u_far] - 3.0) < 1e-3 and ids[row, u_far] == 2
    assert depth[row, 0] == 0.0 and ids[row, 0] == -1  # outside both walls: no hit


def test_render_tilted_plane_matches_analytic_depth() -> None:
    """A plane with a general pose and rescaled K: z-depth equals the analytic plane depth (< 1 mm)."""
    pytest.importorskip("open3d")
    from scene_graph_c.render import build_render_scene, render_depth_and_ids

    # Floor z = 0, camera 1.5 m above looking forward and down by 10 degrees (OpenCV frame).
    n = 1000.0
    verts = np.array([[-n, -n, 0], [n, -n, 0], [n, n, 0], [-n, n, 0]], dtype=float)
    scene = build_render_scene(verts, np.array([[0, 1, 2], [0, 2, 3]]), np.array([9, 9], dtype=np.int32))
    th = np.deg2rad(10.0)
    # camera z axis (forward) in world: (cos th, 0, -sin th); camera x (right) = world -y; y (down) = z x ...
    fwd = np.array([np.cos(th), 0.0, -np.sin(th)])
    right = np.array([0.0, -1.0, 0.0])
    down = np.cross(fwd, right)
    T = np.eye(4)
    T[:3, :3] = np.stack([right, down, fwd], axis=1)
    T[:3, 3] = [0.5, 0.2, 1.5]
    K2 = rescale_intrinsics(K, (W, H), (50, 40))
    depth, ids = render_depth_and_ids(scene, K2, T, 50, 40)
    v, u = np.mgrid[0:40, 0:50].astype(float)
    d_cam = np.stack([(u - K2[0, 2]) / K2[0, 0], (v - K2[1, 2]) / K2[1, 1], np.ones_like(u)], axis=-1)
    d_world_z = d_cam @ T[:3, :3].T[:, 2]  # world z of the unit-z-depth ray
    hit = d_world_z < -1e-3
    expected = np.where(hit, 1.5 / -np.where(hit, d_world_z, 1.0), 0.0)
    assert hit.any() and (~hit).any()  # the horizon is inside the image, so some rays miss
    near = hit & (expected < 20.0)  # skip grazing rays near the horizon (float32 precision)
    assert near.sum() > 100
    assert np.abs(depth[near] - expected[near]).max() < 1e-3
    assert (ids[near] == 9).all()
