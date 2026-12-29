"""Lifting 2D masks to 3D world points (pipeline stage [2]).

Conventions used by every function in this module
-------------------------------------------------
* Camera frame: OpenCV / COLMAP. x points right, y points down, z points
  forward (along the viewing direction).
* Pixels: ``u`` is the column (x direction), ``v`` is the row (y direction).
  Integer coordinates sit at pixel centres, so the top-left pixel covers
  [-0.5, 0.5] x [-0.5, 0.5]. Arrays are indexed ``image[v, u]``.
* Intrinsics ``K``: 3x3 matrix [[fx, 0, cx], [0, fy, cy], [0, 0, 1]] in pixels.
  ``K`` must belong to the resolution of the image it is used with.
* Depth: z-depth (distance along the camera z axis, not along the ray),
  in metres. A value of 0 (or anything non-finite) means "no measurement".
* Pose ``T_cam2world``: 4x4 rigid transform that maps a point from the camera
  frame to the world frame: ``p_world = T_cam2world @ p_cam``. Its inverse is
  ``T_world2cam`` (what COLMAP stores in ``images.txt``).
* Lens distortion is ignored (pinhole model).
"""

from __future__ import annotations

import numpy as np


def depth_to_metres(depth_raw: np.ndarray, units_per_metre: float = 1000.0) -> np.ndarray:
    """Convert a raw depth image to float metres.

    The default (1000 units per metre) is for 16-bit depth stored in millimetres.
    Zero stays zero, so "no measurement" pixels remain recognisable.
    """
    return depth_raw.astype(np.float64) / units_per_metre


def rescale_intrinsics(K: np.ndarray, src_size: tuple[int, int], dst_size: tuple[int, int]) -> np.ndarray:
    """Adapt ``K`` from an image of ``src_size`` to the same view at ``dst_size``.

    Sizes are (width, height). Example: RGB 1920x1440 -> depth 256x192 (factor 1/7.5).

    With pixel centres at integer coordinates, a point at ``u`` in the source
    image lands at ``(u + 0.5) * s - 0.5`` in the resized image, hence
    ``fx' = s * fx`` and ``cx' = (cx + 0.5) * s - 0.5`` (same for y).
    """
    sx = dst_size[0] / src_size[0]
    sy = dst_size[1] / src_size[1]
    K_new = np.array(K, dtype=np.float64)
    K_new[0, 0] = K[0, 0] * sx
    K_new[1, 1] = K[1, 1] * sy
    K_new[0, 1] = K[0, 1] * sx  # skew, normally 0
    K_new[0, 2] = (K[0, 2] + 0.5) * sx - 0.5
    K_new[1, 2] = (K[1, 2] + 0.5) * sy - 0.5
    return K_new


def resize_nearest(image: np.ndarray, dst_shape: tuple[int, int]) -> np.ndarray:
    """Resize a 2D array (mask or label map) to ``dst_shape`` = (height, width).

    Nearest neighbour: every output pixel copies the input pixel under its
    centre. No values are blended, so a boolean mask stays boolean and
    instance ids stay valid ids. Use this for masks; never interpolate depth.
    """
    src_h, src_w = image.shape
    dst_h, dst_w = dst_shape
    rows = np.floor((np.arange(dst_h) + 0.5) * src_h / dst_h).astype(int)
    cols = np.floor((np.arange(dst_w) + 0.5) * src_w / dst_w).astype(int)
    return image[rows[:, None], cols[None, :]]


def check_pose(T: np.ndarray) -> None:
    """Raise ValueError unless ``T`` is a 4x4 rigid transform (rotation + translation).

    This catches scaled, reflected or malformed matrices. It cannot tell
    cam2world from world2cam: both are valid rigid transforms.
    """
    T = np.asarray(T)
    if T.shape != (4, 4):
        raise ValueError(f"pose must be 4x4, got {T.shape}")
    if not np.allclose(T[3], [0.0, 0.0, 0.0, 1.0], atol=1e-6):
        raise ValueError("last row of a pose must be [0, 0, 0, 1]")
    R = T[:3, :3]
    if not np.allclose(R @ R.T, np.eye(3), atol=1e-4):
        raise ValueError("rotation part of the pose is not orthonormal")
    if np.linalg.det(R) < 0:
        raise ValueError("rotation part of the pose is a reflection (det = -1)")


def invert_pose(T: np.ndarray) -> np.ndarray:
    """Invert a rigid transform: cam2world <-> world2cam."""
    R = T[:3, :3]
    t = T[:3, 3]
    T_inv = np.eye(4)
    T_inv[:3, :3] = R.T
    T_inv[:3, 3] = -R.T @ t
    return T_inv


def transform_points(T: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Apply a 4x4 transform to an (N, 3) array of points."""
    return points @ T[:3, :3].T + T[:3, 3]


def backproject(u: np.ndarray, v: np.ndarray, z: np.ndarray, K: np.ndarray) -> np.ndarray:
    """Pixels (u, v) with z-depth ``z`` in metres -> (N, 3) points in the camera frame."""
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    x = (u - cx) * z / fx
    y = (v - cy) * z / fy
    return np.stack([x, y, z], axis=1)


def project(points_cam: np.ndarray, K: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(N, 3) camera-frame points -> pixel coordinates (u, v) and z-depth.

    The inverse of :func:`backproject`. Points with z <= 0 are behind the
    camera; the caller must filter them.
    """
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    x, y, z = points_cam[:, 0], points_cam[:, 1], points_cam[:, 2]
    u = fx * x / z + cx
    v = fy * y / z + cy
    return u, v, z


def lift_mask(
    mask: np.ndarray,
    depth_m: np.ndarray,
    K: np.ndarray,
    T_cam2world: np.ndarray,
    min_depth: float = 0.0,
    max_depth: float = np.inf,
) -> np.ndarray:
    """Lift the masked pixels of one frame to (N, 3) points in the world frame.

    ``mask`` (boolean) and ``depth_m`` (metres) must have the same shape, and
    ``K`` must belong to that resolution. Pixels without a depth measurement
    (0 or non-finite) or outside (min_depth, max_depth] are skipped.
    """
    if mask.shape != depth_m.shape:
        raise ValueError(
            f"mask {mask.shape} and depth {depth_m.shape} differ; "
            "resize the mask to the depth resolution with resize_nearest first"
        )
    check_pose(T_cam2world)
    has_depth = np.isfinite(depth_m) & (depth_m > min_depth) & (depth_m <= max_depth)
    valid = mask.astype(bool) & has_depth
    v, u = np.nonzero(valid)
    points_cam = backproject(u, v, depth_m[v, u], K)
    return transform_points(T_cam2world, points_cam)
