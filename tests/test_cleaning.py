"""Cleaning filters on synthetic depth maps and masks (no data, no open3d)."""

from __future__ import annotations

import numpy as np

from scene_graph_c.cleaning import (
    CleaningParams,
    clean_and_lift,
    clean_depth,
    erode_mask,
    flying_pixel_mask,
    mad_inliers,
    range_gate,
    select_pixels,
)

K = np.array([[100.0, 0, 8.0], [0, 100.0, 6.0], [0, 0, 1.0]])


def test_range_gate_zeroes_far_and_invalid_pixels():
    d = np.array([[1.0, 4.0, 4.01], [0.0, np.nan, 10.0]])
    np.testing.assert_array_equal(range_gate(d, 4.0), [[1.0, 4.0, 0.0], [0.0, 0.0, 0.0]])


def test_flying_pixel_filter_drops_step_edge_and_keeps_smooth_slope():
    d = np.full((5, 6), 1.0)
    d[:, 3:] = 2.0  # step edge: both sides of the step disagree by far more than 5 %
    keep = flying_pixel_mask(d, 0.05)
    assert not keep[:, 2:4].any()
    assert keep[:, 0].all()
    assert keep[:, 5].all()
    slope = np.tile(1.0 + 0.01 * np.arange(6), (5, 1))  # 1 % per pixel
    assert flying_pixel_mask(slope, 0.05).all()


def test_flying_pixel_filter_ignores_missing_neighbours_and_drops_missing_pixels():
    d = np.full((3, 3), 1.0)
    d[0, 0] = 0.0
    keep = flying_pixel_mask(d, 0.05)
    assert not keep[0, 0]
    assert keep.sum() == 8


def test_flying_pixel_threshold_is_relative_to_own_depth():
    near = np.array([[1.0, 1.06]])  # step 0.06 > 0.05 * 1.0 for the nearer pixel, but 0.06 <= 0.05 * 1.06? no: 0.053
    keep = flying_pixel_mask(near, 0.05)
    assert not keep[0, 0] and not keep[0, 1]
    ok = np.array([[1.0, 1.04]])
    assert flying_pixel_mask(ok, 0.05).all()
    asym = np.array([[1.0, 1.052]])  # 0.052 > 0.05 * 1.0 (flying) but <= 0.05 * 1.052 = 0.0526 (kept)
    keep = flying_pixel_mask(asym, 0.05)
    assert not keep[0, 0] and keep[0, 1]


def test_clean_depth_combines_gate_and_flying_filter():
    d = np.full((5, 5), 1.0)
    d[2, 2] = 3.0  # isolated flying pixel
    d[0, 0] = 5.0  # beyond the gate
    out = clean_depth(d, CleaningParams(max_range=4.0))
    assert out[2, 2] == 0 and out[0, 0] == 0
    assert out[4, 4] == 1.0


def test_erode_mask_shrinks_by_one_pixel_but_not_at_the_image_border():
    m = np.zeros((7, 7), dtype=bool)
    m[2:6, 2:6] = True
    e = erode_mask(m, 4)
    assert e.sum() == 4 and e[3:5, 3:5].all()
    border = np.zeros((6, 6), dtype=bool)
    border[:, :4] = True  # touches the left, top and bottom borders
    eb = erode_mask(border, 4)
    assert eb[:, 0].all() and not eb[:, 3].any()


def test_erode_mask_is_skipped_when_too_little_would_remain():
    m = np.zeros((7, 7), dtype=bool)
    m[2:5, 2:5] = True  # 3x3 -> 1 px
    np.testing.assert_array_equal(erode_mask(m, 4), m)
    thin = np.zeros((7, 7), dtype=bool)
    thin[3, 1:6] = True
    np.testing.assert_array_equal(erode_mask(thin, 4), thin)


def test_mad_inliers_removes_outliers_and_respects_floor():
    z = np.array([1.0, 1.001, 0.999, 1.002, 1.5])
    keep = mad_inliers(z, 2.5, 0.01)
    np.testing.assert_array_equal(keep, [True, True, True, True, False])
    flat = np.array([1.0, 1.0, 1.0, 1.005])  # MAD = 0: the floor keeps the 5 mm neighbour
    assert mad_inliers(flat, 2.5, 0.01).all()
    assert mad_inliers(np.zeros(0)).size == 0


def test_select_pixels_applies_erosion_validity_and_mad():
    d = np.full((12, 16), 1.0)
    d[5, 5] = 1.8  # outlier inside the mask
    d[5, 6] = 0.0  # missing
    m = np.zeros(d.shape, dtype=bool)
    m[3:9, 3:9] = True
    keep = select_pixels(m, d, CleaningParams(erode=True))
    assert keep.sum() == 16 - 2  # eroded 4x4 interior, minus the outlier and the missing pixel
    assert not keep[5, 5] and not keep[5, 6]
    assert not keep[3, 3]


def test_clean_and_lift_returns_world_points_or_none():
    d = np.full((12, 16), 2.0)
    m = np.zeros(d.shape, dtype=bool)
    m[4:9, 4:9] = True
    T = np.eye(4)
    T[:3, 3] = [1.0, 0.0, 0.0]
    pts = clean_and_lift(m, d, K, T)
    assert pts is not None and pts.dtype == np.float32 and pts.shape == (9, 3)
    np.testing.assert_allclose(pts[:, 2], 2.0)
    np.testing.assert_allclose(pts[:, 0].mean(), 1.0 + (6.0 - 8.0) * 2.0 / 100.0, atol=1e-5)
    tiny = np.zeros(d.shape, dtype=bool)
    tiny[5, 5:7] = True
    assert clean_and_lift(tiny, d, K, T) is None
