from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from scene_graph_c import synthetic
from scene_graph_c.lifting import (
    backproject,
    check_pose,
    depth_to_metres,
    invert_pose,
    lift_mask,
    project,
    rescale_intrinsics,
    resize_nearest,
    transform_points,
)

MM = 1e-3

# Bounded strategies for property tests (indoor scale: metres).
coordinate = st.floats(-5.0, 5.0, allow_nan=False)
depth = st.floats(0.2, 10.0, allow_nan=False)
focal = st.floats(100.0, 2000.0, allow_nan=False)
angle = st.floats(-np.pi, np.pi, allow_nan=False)


def rotation_from_axis_angle(ax: float, ay: float, az: float) -> np.ndarray:
    """Rotation matrix from an axis-angle vector (Rodrigues formula)."""
    w = np.array([ax, ay, az])
    theta = np.linalg.norm(w)
    if theta < 1e-12:
        return np.eye(3)
    k = w / theta
    K = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + np.sin(theta) * K + (1 - np.cos(theta)) * K @ K


def make_pose(ax: float, ay: float, az: float, tx: float, ty: float, tz: float) -> np.ndarray:
    T = np.eye(4)
    T[:3, :3] = rotation_from_axis_angle(ax, ay, az)
    T[:3, 3] = [tx, ty, tz]
    return T


pose = st.builds(make_pose, angle, angle, angle, coordinate, coordinate, coordinate)


# --- round trips ------------------------------------------------------------------------------


def test_round_trip_point_pixel_point() -> None:
    """world point -> camera -> pixel + depth -> camera -> world returns the same point."""
    rng = np.random.default_rng(0)
    T_cam2world = synthetic.default_pose()
    points_cam = rng.uniform([-1.0, -1.0, 0.3], [1.0, 1.0, 5.0], size=(1000, 3))
    points_world = transform_points(T_cam2world, points_cam)

    u, v, z = project(transform_points(invert_pose(T_cam2world), points_world), synthetic.K)
    recovered = transform_points(T_cam2world, backproject(u, v, z, synthetic.K))

    assert np.abs(recovered - points_world).max() < MM


@settings(max_examples=200, deadline=None)
@given(pose, coordinate, coordinate, depth, focal, focal)
def test_round_trip_holds_for_any_pose_and_camera(
    T_cam2world: np.ndarray, x: float, y: float, z: float, fx: float, fy: float
) -> None:
    K = np.array([[fx, 0.0, 127.5], [0.0, fy, 95.5], [0.0, 0.0, 1.0]])
    point_world = transform_points(T_cam2world, np.array([[x, y, z]]))

    u, v, d = project(transform_points(invert_pose(T_cam2world), point_world), K)
    recovered = transform_points(T_cam2world, backproject(u, v, d, K))

    assert np.abs(recovered - point_world).max() < MM


@settings(max_examples=200, deadline=None)
@given(pose)
def test_invert_pose_gives_the_identity(T: np.ndarray) -> None:
    check_pose(T)
    np.testing.assert_allclose(T @ invert_pose(T), np.eye(4), rtol=0, atol=1e-9)
    np.testing.assert_allclose(invert_pose(T), np.linalg.inv(T), rtol=0, atol=1e-9)


# --- lifting on the synthetic scene -----------------------------------------------------------


def test_lifted_box_and_floor_lie_on_the_true_surfaces() -> None:
    T_cam2world = synthetic.default_pose()
    depth_m, labels = synthetic.render(T_cam2world)
    assert (labels == synthetic.LABEL_BOX).sum() > 500  # the box is clearly visible

    box = lift_mask(labels == synthetic.LABEL_BOX, depth_m, synthetic.K, T_cam2world)
    floor = lift_mask(labels == synthetic.LABEL_FLOOR, depth_m, synthetic.K, T_cam2world)

    assert synthetic.distance_to_box_surface(box).max() < MM
    assert np.abs(floor[:, 2]).max() < MM


def test_lifting_from_uint16_millimetre_depth() -> None:
    """The same check through the storage format of real depth: uint16 millimetres."""
    T_cam2world = synthetic.default_pose()
    depth_m, labels = synthetic.render(T_cam2world)
    depth_png = np.round(depth_m * 1000).astype(np.uint16)

    box = lift_mask(labels == synthetic.LABEL_BOX, depth_to_metres(depth_png), synthetic.K, T_cam2world)

    # Rounding to whole millimetres moves a point by at most 0.5 mm along z.
    assert synthetic.distance_to_box_surface(box).max() < MM


def test_world2cam_passed_as_cam2world_is_caught() -> None:
    """Using the inverse pose must throw the box far away from where it really is."""
    T_cam2world = synthetic.default_pose()
    depth_m, labels = synthetic.render(T_cam2world)
    mask = labels == synthetic.LABEL_BOX
    box_centre = (synthetic.BOX_MIN + synthetic.BOX_MAX) / 2

    right = lift_mask(mask, depth_m, synthetic.K, T_cam2world)
    wrong = lift_mask(mask, depth_m, synthetic.K, invert_pose(T_cam2world))

    assert np.linalg.norm(right.mean(axis=0) - box_centre) < 0.15
    assert np.linalg.norm(wrong.mean(axis=0) - box_centre) > 0.5
    assert synthetic.distance_to_box_surface(wrong).min() > 0.1


# --- intrinsics and resolution ----------------------------------------------------------------


def test_rescale_intrinsics_rgb_to_depth() -> None:
    K_rgb = np.array([[1600.0, 0.0, 959.5], [0.0, 1590.0, 719.5], [0.0, 0.0, 1.0]])
    K_depth = rescale_intrinsics(K_rgb, src_size=(1920, 1440), dst_size=(256, 192))

    assert K_depth[0, 0] == pytest.approx(1600.0 / 7.5)
    assert K_depth[1, 1] == pytest.approx(1590.0 / 7.5)
    # The image centre stays the image centre.
    assert K_depth[0, 2] == pytest.approx(127.5)
    assert K_depth[1, 2] == pytest.approx(95.5)
    assert K_rgb[0, 0] == 1600.0  # the input is not modified


@settings(max_examples=200, deadline=None)
@given(coordinate, coordinate, depth, focal, st.floats(800.0, 1100.0), st.floats(600.0, 850.0))
def test_rescaled_intrinsics_project_to_the_matching_pixel(
    x: float, y: float, z: float, f: float, cx: float, cy: float
) -> None:
    """A 3D point seen at RGB pixel u is seen at depth pixel (u + 0.5) / 7.5 - 0.5."""
    K_rgb = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]])
    K_depth = rescale_intrinsics(K_rgb, src_size=(1920, 1440), dst_size=(256, 192))
    point = np.array([[x, y, z]])

    u_rgb, v_rgb, _ = project(point, K_rgb)
    u_depth, v_depth, _ = project(point, K_depth)

    assert u_depth[0] == pytest.approx((u_rgb[0] + 0.5) / 7.5 - 0.5, abs=1e-9)
    assert v_depth[0] == pytest.approx((v_rgb[0] + 0.5) / 7.5 - 0.5, abs=1e-9)


def test_resize_nearest_rgb_mask_to_depth_resolution() -> None:
    mask = np.zeros((1440, 1920), dtype=bool)
    mask[150:300, 300:600] = True  # edges on multiples of 15 px = 2 depth pixels

    small = resize_nearest(mask, (192, 256))

    expected = np.zeros((192, 256), dtype=bool)
    expected[20:40, 40:80] = True
    assert small.dtype == bool
    assert np.array_equal(small, expected)


def test_resize_nearest_never_invents_values() -> None:
    rng = np.random.default_rng(0)
    ids = rng.choice([0, 7, 300], size=(1440, 1920))

    small = resize_nearest(ids, (192, 256))

    assert set(np.unique(small)) <= {0, 7, 300}
    assert np.array_equal(resize_nearest(ids, ids.shape), ids)


# --- units and input checks -------------------------------------------------------------------


def test_depth_millimetres_to_metres() -> None:
    raw = np.array([[0, 1500], [65535, 1]], dtype=np.uint16)

    metres = depth_to_metres(raw)

    assert metres.dtype == np.float64
    np.testing.assert_allclose(metres, [[0.0, 1.5], [65.535, 0.001]], rtol=0, atol=1e-12)


def test_lift_mask_skips_invalid_and_out_of_range_depth() -> None:
    depth_m = np.array([[0.0, 1.0], [np.nan, 9.0]])
    mask = np.ones((2, 2), dtype=bool)

    points = lift_mask(mask, depth_m, synthetic.K, np.eye(4), max_depth=5.0)

    assert points.shape == (1, 3)
    assert points[0, 2] == pytest.approx(1.0)


def test_lift_mask_rejects_mask_at_another_resolution() -> None:
    with pytest.raises(ValueError, match="resize the mask"):
        lift_mask(np.ones((1440, 1920), bool), np.ones((192, 256)), synthetic.K, np.eye(4))


def test_check_pose_rejects_non_rigid_matrices() -> None:
    check_pose(synthetic.default_pose())

    scaled = synthetic.default_pose()
    scaled[:3, :3] *= 1000.0
    flipped = synthetic.default_pose()
    flipped[:3, 1] *= -1.0  # one axis flipped: a reflection, not a rotation

    for bad in (scaled, flipped, np.eye(3)):
        with pytest.raises(ValueError):
            check_pose(bad)
