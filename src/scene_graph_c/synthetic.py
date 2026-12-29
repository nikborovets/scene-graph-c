"""A tiny synthetic scene with exact ground truth, for tests of the geometry code.

World frame: z up, metres. The scene is a floor (the plane z = 0) with one
axis-aligned box standing on it. The depth image is rendered analytically by
intersecting one ray per pixel with the floor and the box, so every pixel's
depth is exact (no mesh, no rasteriser).

Camera conventions are the same as in ``scene_graph_c.lifting``.

It lives in the package (not in ``tests/``) so that tests can import it under
pytest's importlib import mode, and so later stages can reuse it for end-to-end
checks without real data.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

# Depth-sized camera: 256 x 192, principal point at the image centre.
WIDTH, HEIGHT = 256, 192
K = np.array([[210.0, 0.0, 127.5], [0.0, 210.0, 95.5], [0.0, 0.0, 1.0]])

BOX_MIN = np.array([-0.1, -0.1, 0.0])
BOX_MAX = np.array([0.1, 0.1, 0.2])

LABEL_NONE, LABEL_FLOOR, LABEL_BOX = 0, 1, 2


def look_at(eye: Sequence[float], target: Sequence[float], up: Sequence[float] = (0.0, 0.0, 1.0)) -> np.ndarray:
    """Build T_cam2world for a camera at ``eye`` looking at ``target``."""
    position = np.asarray(eye, dtype=float)
    forward = np.asarray(target, dtype=float) - position
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, np.asarray(up, dtype=float))
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    T = np.eye(4)
    T[:3, 0] = right  # camera x axis in world coordinates
    T[:3, 1] = down  # camera y axis
    T[:3, 2] = forward  # camera z axis
    T[:3, 3] = position
    return T


def default_pose() -> np.ndarray:
    """An oblique view of the box from above; not aligned with any world axis."""
    return look_at(eye=(0.8, -1.0, 0.9), target=(0.0, 0.0, 0.1))


def render(T_cam2world: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (depth in metres, label image) for the scene seen from the pose.

    Depth is z-depth; 0 where the ray hits nothing.
    """
    v, u = np.mgrid[0:HEIGHT, 0:WIDTH]
    # Ray directions with z = 1 in the camera frame, so the ray parameter t is the z-depth.
    dirs_cam = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones(u.shape)], -1)
    dirs = dirs_cam @ T_cam2world[:3, :3].T
    origin = T_cam2world[:3, 3]

    with np.errstate(divide="ignore", invalid="ignore"):
        # Floor: origin_z + t * dir_z = 0.
        t_floor = -origin[2] / dirs[..., 2]
        t_floor[~(t_floor > 0)] = np.inf

        # Box: slab method (intersect the ray with the three pairs of faces).
        t1 = (BOX_MIN - origin) / dirs
        t2 = (BOX_MAX - origin) / dirs
        t_near = np.minimum(t1, t2).max(axis=-1)
        t_far = np.maximum(t1, t2).min(axis=-1)
    t_box = np.where((t_near <= t_far) & (t_near > 0), t_near, np.inf)

    depth = np.minimum(t_floor, t_box)
    labels = np.full(depth.shape, LABEL_NONE)
    labels[np.isfinite(t_floor)] = LABEL_FLOOR
    labels[t_box < t_floor] = LABEL_BOX
    depth[~np.isfinite(depth)] = 0.0
    return depth, labels


def distance_to_box_surface(points: np.ndarray) -> np.ndarray:
    """Absolute distance of each point to the box surface, for points on or near it."""
    centre = (BOX_MIN + BOX_MAX) / 2
    half = (BOX_MAX - BOX_MIN) / 2
    # Largest per-axis overshoot: 0 on the surface, negative inside, positive outside.
    return np.abs((np.abs(points - centre) - half).max(axis=1))
