from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c import pose_quality as pq


def smooth_texture(h: int = 360, w: int = 480, seed: int = 0) -> np.ndarray:
    """Random texture blurred enough to have gradients on a 2 px scale."""
    return pq.gaussian_blur(np.random.default_rng(seed).random((h, w)), 3.0)


# --- depth agreement -------------------------------------------------------------------------------------------------


def test_depth_agreement_median_share_and_validity() -> None:
    rendered = np.array([[1.0, 1.0, 1.0, 0.0], [2.0, 2.0, 5.0, 1.0]])
    measured = np.array([[1.01, 1.10, 0.0, 1.0], [2.02, 2.04, 5.01, 4.5]])
    a = pq.depth_agreement(rendered, measured)
    # valid: (0,0) (0,1) (1,0) (1,1); (1,2) is beyond 4 m, (1,3) too, (0,2) / (0,3) have a zero
    assert a.n_valid == 4
    assert a.median_abs_m == pytest.approx(np.median([0.01, 0.10, 0.02, 0.04]))
    assert a.share_over == pytest.approx(0.25)


def test_depth_agreement_without_valid_pixels_is_nan() -> None:
    a = pq.depth_agreement(np.zeros((3, 3)), np.ones((3, 3)))
    assert a.n_valid == 0
    assert np.isnan(a.median_abs_m) and np.isnan(a.share_over)


def test_thing_depth_agreement_per_id_and_restriction() -> None:
    rendered = np.full((2, 4), 1.0)
    measured = np.array([[1.1, 1.1, 1.3, 0.0], [1.1, 1.1, 1.3, 0.0]])
    ids = np.array([[5, 5, 7, 7], [5, 5, 7, -1]])
    out = {t.object_id: t for t in pq.thing_depth_agreement(rendered, measured, ids)}
    assert out[5].n_px == 4 and out[5].depth_med_m == pytest.approx(0.1)
    assert out[7].n_px == 3 and out[7].n_valid == 2 and out[7].depth_med_m == pytest.approx(0.3)
    only7 = pq.thing_depth_agreement(rendered, measured, ids, object_ids=[7])
    assert [t.object_id for t in only7] == [7]


def test_thing_without_valid_depth_has_nan_median() -> None:
    out = pq.thing_depth_agreement(np.ones((1, 2)), np.zeros((1, 2)), np.array([[3, 3]]))
    assert out[0].n_px == 2 and out[0].n_valid == 0 and np.isnan(out[0].depth_med_m)


# --- image alignment -------------------------------------------------------------------------------------------------


def test_gaussian_blur_keeps_constant_images_and_mass() -> None:
    img = np.full((20, 30), 3.0, dtype=np.float32)
    assert np.allclose(pq.gaussian_blur(img, 2.0), 3.0, atol=1e-5)


def test_erode_removes_border_of_a_block() -> None:
    mask = np.zeros((9, 9), dtype=bool)
    mask[2:8, 2:8] = True
    eroded = pq.erode(mask, 1)
    assert eroded[3:7, 3:7].all() and not eroded[2, 2:8].any() and eroded.sum() == 16


def test_erode_treats_the_image_border_as_set() -> None:
    assert pq.erode(np.ones((5, 5), dtype=bool), 2).all()


@pytest.mark.parametrize("dx, dy", [(0, 0), (7, -12), (-20, 15), (40, 30)])
def test_alignment_recovers_a_known_shift_with_its_sign(dx: int, dy: int) -> None:
    render = smooth_texture()
    photo = np.roll(render, (dy, dx), axis=(0, 1))  # photo(p + (dx, dy)) = render(p)
    to_rgb = lambda g: np.repeat(g[..., None], 3, axis=2)  # noqa: E731
    al = pq.align_photo_to_render(to_rgb(photo), to_rgb(render), np.ones(render.shape, dtype=bool))
    assert (al.dx, al.dy) == (dx, dy)
    assert al.ncc_best > 0.95
    assert al.ncc_best >= al.ncc0


def test_alignment_ignores_pixels_the_render_does_not_cover() -> None:
    render = smooth_texture(seed=1)
    photo = np.roll(render, (5, 3), axis=(0, 1))
    hit = np.zeros(render.shape, dtype=bool)
    hit[:, :300] = True
    render = np.where(hit, render, 0.0)  # the render is empty on the right
    to_rgb = lambda g: np.repeat(g[..., None], 3, axis=2)  # noqa: E731
    al = pq.align_photo_to_render(to_rgb(photo), to_rgb(render), hit)
    assert (al.dx, al.dy) == (3, 5)


def test_shift_surface_is_nan_for_a_constant_image() -> None:
    flat = np.ones((40, 50))
    surface = pq.shift_surface(flat, np.ones(flat.shape, dtype=bool), flat, max_shift=4)
    assert surface.shape == (9, 9) and np.isnan(surface).all()
    assert np.isnan(pq.best_shift(surface).ncc_best)


def test_shift_surface_needs_overlap() -> None:
    a = smooth_texture(40, 50)
    mask = np.zeros(a.shape, dtype=bool)
    mask[:, :10] = True  # valid render pixels only at the left edge: a left shift pushes them out of the photo
    surface = pq.shift_surface(a, mask, a, max_shift=8)
    assert np.isnan(surface[8, 0])  # dx = -8 leaves less than half of the valid pixels inside
    assert np.isfinite(surface[8, 16])


def test_fast_len_is_smooth_and_not_smaller() -> None:
    assert [pq._fast_len(n) for n in (1, 7, 11, 13, 425, 545)] == [1, 8, 12, 15, 432, 576]


def test_tile_regions_partition_the_image() -> None:
    tiles = pq.tile_regions((10, 12), 2, 3)
    coverage = np.sum([t.astype(int) for t in tiles], axis=0)
    assert len(tiles) == 6 and (coverage == 1).all()
    assert tiles[1][0, 4] and not tiles[1][5, 4]


def test_tile_alignments_see_a_local_shift_that_the_global_one_misses() -> None:
    render = smooth_texture(120, 180, seed=2)
    photo = render.copy()
    photo[:, 120:] = np.roll(render, (0, 6), axis=1)[:, 120:]  # only the right third moves, by 6 px to the right
    rgb = lambda g: np.repeat(g[..., None], 3, axis=2)  # noqa: E731
    inputs = pq.alignment_inputs(rgb(photo), rgb(render), np.ones(render.shape, dtype=bool))
    tiles = pq.tile_alignments(inputs, max_shift=10)
    assert tiles.shape == (9, 5)
    assert list(tiles[[0, 3, 6], 0]) == [0, 0, 0]  # the left tile column is in place
    assert list(tiles[[2, 5, 8], 0]) == [6, 6, 6]  # the right one is not
    assert pq.align(inputs, max_shift=10).dx == 0  # the global fit follows the larger, unshifted part


def test_tile_shift_summary_uses_usable_tiles_and_ignores_marginal_shifts() -> None:
    tiles = np.array(
        [
            [3, 4, 0.5, 0.9, 5000],  # shifted, 5 px
            [30, 40, 0.1, 0.2, 9000],  # no match anywhere: not usable
            [60, 80, 0.5, 0.9, 100],  # too little of the tile is covered
            [0, 0, 0.8, 0.8, 8000],  # in place
            [50, 50, 0.85, 0.9, 8000],  # a far peak only 0.05 above the NCC at zero: a false peak, counts as 0
        ]
    )
    mx, med, n = pq.tile_shift_summary(tiles, 4.0)
    assert (mx, med, n) == (20.0, 0.0, 3)
    assert n == 3 and pq.tile_shift_summary(tiles[:1], 4.0)[:2] == (20.0, 20.0)
    assert pq.tile_shift_summary(tiles[1:3], 4.0)[2] == 0 and np.isnan(pq.tile_shift_summary(tiles[1:3], 4.0)[0])


def test_verification_splits_flagged_frames_by_the_refit() -> None:
    flagged = np.array([1, 1, 1, 1, 0, 0], dtype=bool)
    usable = np.array([1, 1, 0, 0, 1, 1], dtype=bool)
    big = np.array([1, 0, 0, 0, 0, 1], dtype=bool)
    assert pq.verification(flagged, usable, big) == pq.Verification(4, 1, 1, 2)


# --- summaries -------------------------------------------------------------------------------------------------------


def test_percentiles_ignore_non_finite() -> None:
    p = pq.percentiles(np.array([1.0, 2.0, 3.0, np.nan, np.inf]))
    assert p == {"p50": 2.0, "p90": pytest.approx(2.8), "max": 3.0}
    assert np.isnan(pq.percentiles(np.array([np.nan]))["p50"])


def test_average_ranks_ties() -> None:
    assert list(pq.average_ranks(np.array([10.0, 20.0, 20.0, 5.0]))) == [2.0, 3.5, 3.5, 1.0]


def test_spearman_monotone_and_reversed() -> None:
    x = np.arange(10.0)
    assert pq.spearman(x, x**3) == pytest.approx(1.0)
    assert pq.spearman(x, -x) == pytest.approx(-1.0)
    assert np.isnan(pq.spearman(x, np.ones(10)))
    assert np.isnan(pq.spearman(np.array([1.0, 2.0]), np.array([1.0, 2.0])))


def test_bad_clusters_merge_small_gaps_and_drop_small_groups() -> None:
    frames = list(range(0, 200, 10))
    bad_at = {30, 40, 60, 150, 170}
    bad = [f in bad_at for f in frames]
    assert pq.bad_clusters(frames, bad, max_gap=20, min_size=3) == [(30, 60, 3)]
    assert pq.bad_clusters(frames, bad, max_gap=20, min_size=2) == [(30, 60, 3), (150, 170, 2)]
    assert pq.bad_clusters(frames, bad, max_gap=10, min_size=3) == []


def test_observation_share_counts_pairs_on_bad_frames() -> None:
    thing = lambda n: pq.ThingDepth(1, n, 0.01, n)  # noqa: E731
    things = [(0, thing(10)), (0, thing(2)), (10, thing(10)), (20, thing(10))]
    assert pq.observation_share(things, {10, 20}) == (4, 2)
    assert pq.observation_share(things, {10, 20}, min_px=4) == (3, 2)


def _row(frame: int, depth_cm: float, shift: float) -> pq.FrameQuality:
    return pq.FrameQuality(frame, depth_cm, 0.1, shift, 0.2, 0.5, 1000, shift, 0.0, shift, shift, 9)


def test_bad_frame_set_thresholds_are_strict_and_optional() -> None:
    rows = [_row(0, 2.0, 5.0), _row(1, 6.0, 5.0), _row(2, 2.0, 40.0), _row(3, 5.0, 30.0)]
    assert pq.bad_frame_set(rows, depth_cm=5.0) == {1}
    assert pq.bad_frame_set(rows, shift_px=30.0) == {2}
    assert pq.bad_frame_set(rows, depth_cm=5.0, shift_px=30.0) == {1, 2}
    assert pq.bad_frame_set(rows) == set()


def test_csv_round_trip(tmp_path) -> None:
    rows = [
        _row(0, 2.5, 4.0),
        pq.FrameQuality(
            10, float("nan"), float("nan"), 0.0, 0.1, float("nan"), 0, 0.0, 0.0, float("nan"), float("nan"), 0
        ),
    ]
    pq.write_frames_csv(tmp_path / "f.csv", rows)
    back = pq.read_frames_csv(tmp_path / "f.csv")
    assert back[0] == rows[0] and back[1].frame == 10 and np.isnan(back[1].depth_med_cm)
    things = [(0, pq.ThingDepth(7, 12, 0.034, 10)), (10, pq.ThingDepth(8, 3, float("nan"), 0))]
    pq.write_things_csv(tmp_path / "t.csv", things)
    got = pq.read_things_csv(tmp_path / "t.csv")
    assert (
        got[0][1].object_id == 7 and got[0][1].depth_med_m == pytest.approx(0.034) and np.isnan(got[1][1].depth_med_m)
    )
    assert (tmp_path / "f.csv").read_text().splitlines()[0] == ",".join(pq.FRAME_COLUMNS)


def test_pose_difference() -> None:
    T = np.eye(4)
    angle = np.radians(10)
    R = np.array([[np.cos(angle), -np.sin(angle), 0], [np.sin(angle), np.cos(angle), 0], [0, 0, 1]])
    T2 = np.eye(4)
    T2[:3, :3], T2[:3, 3] = R, [0.3, 0.4, 0.0]
    deg, cm = pq.pose_difference(T, T2)
    assert deg == pytest.approx(10.0) and cm == pytest.approx(50.0)
    assert pq.pose_difference(T2, T2) == pytest.approx((0.0, 0.0), abs=1e-4)


def test_object_centroid() -> None:
    ids = np.full((5, 6), -1)
    ids[1:3, 4:6] = 9
    assert pq.object_centroid(ids, 9) == (4.5, 1.5)
    assert pq.object_centroid(ids, 3) is None


def test_lift_render_points_keeps_flat_pixels_only() -> None:
    depth = np.full((10, 10), 2.0, dtype=np.float32)
    depth[:, 6:] = 4.0  # a step between columns 5 and 6
    K = np.array([[10.0, 0.0, 4.5], [0.0, 10.0, 4.5], [0.0, 0.0, 1.0]])
    T = np.eye(4)
    T[:3, 3] = [1.0, 0.0, 0.0]
    pts, keep = pq.lift_render_points(np.array([[2.0, 4.0], [5.0, 4.0], [0.0, 4.0], [8.0, 8.0]]), depth, K, T)
    assert list(keep) == [True, False, False, True]  # the step pixel and the image-border pixel are dropped
    assert pts[0] == pytest.approx([1.0 + (2 - 4.5) * 2.0 / 10, (4 - 4.5) * 2.0 / 10, 2.0])


# --- needs open3d / cv2 (skipped on the laptop, run by `just server-test`) -------------------------------------------


def textured_plane(n: int = 60, spacing: float = 0.05):
    """A vertical plane z = 2 m (facing the camera at the origin) with random vertex colours."""
    from scene_graph_c.render import build_render_scene

    xs = (np.arange(n) - n / 2) * spacing
    gx, gy = np.meshgrid(xs, xs)
    vertices = np.stack([gx.ravel(), gy.ravel(), np.full(n * n, 2.0)], axis=1)
    idx = np.arange(n * n).reshape(n, n)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    faces = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    colours = np.random.default_rng(3).random((n * n, 3)).astype(np.float32)
    return pq.ColourScene(build_render_scene(vertices, faces), faces, colours)


K_TEST = np.array([[400.0, 0.0, 159.5], [0.0, 400.0, 119.5], [0.0, 0.0, 1.0]])  # 320 x 240


def test_colour_render_interpolates_vertex_colours() -> None:
    pytest.importorskip("open3d")
    cs = textured_plane()
    verts_x = (np.arange(60) - 30) * 0.05
    cs.colours[:] = np.repeat(((np.tile(verts_x, 60) + 1.5) / 3.0)[:, None], 3, axis=1)  # colour = linear in x
    out = pq.render_colour(cs, K_TEST, np.eye(4), 320, 240)
    assert out.hit.all() and np.allclose(out.depth, 2.0, atol=1e-4)
    u = np.arange(320)
    expected = ((u - K_TEST[0, 2]) * 2.0 / K_TEST[0, 0] + 1.5) / 3.0
    assert np.allclose(
        out.rgb[100, :, 0], expected, atol=1e-4
    )  # barycentric interpolation of a linear function is exact


def test_colour_render_leaves_misses_black() -> None:
    pytest.importorskip("open3d")
    cs = textured_plane(n=10)  # a 0.45 m square, much smaller than the field of view
    out = pq.render_colour(cs, K_TEST, np.eye(4), 320, 240)
    assert not out.hit.all() and out.hit.any()
    assert (out.rgb[~out.hit] == 0).all() and (out.depth[~out.hit] == 0).all()


def test_measure_frame_good_pose_has_zero_shift_and_perfect_depth() -> None:
    pytest.importorskip("open3d")
    cs = textured_plane()
    geo = pq.make_geometry(K_TEST, (320, 240), (80, 60), align_size=(160, 120))
    T = np.eye(4)
    photo = pq.render_colour(cs, geo.K_align, T, 160, 120).rgb * 255
    depth, _ = pq.render_depth_and_ids(cs.render, geo.K_depth, T, 80, 60)
    quality, things, tiles = pq.measure_frame(cs, geo, 7, T, photo, depth)
    assert quality.frame == 7 and quality.shift_px == 0.0 and quality.depth_med_cm == pytest.approx(0.0, abs=1e-3)
    assert quality.depth_share_5cm == 0.0 and quality.ncc0 > 0.99 and quality.n_valid_px > 0
    assert things == []  # the plane has no annotation: ids are -1
    assert tiles.shape == (9, 5) and (tiles[:, :2] == 0).all()  # every tile is in place
    assert quality.tile_n_ok == 0  # the images are small: no tile reaches TILE_MIN_PX comparable pixels


def test_measure_frame_sees_a_translated_pose() -> None:
    pytest.importorskip("open3d")
    cs = textured_plane()
    geo = pq.make_geometry(K_TEST, (320, 240), (80, 60), align_size=(160, 120))
    T_true, T_wrong = np.eye(4), np.eye(4)
    T_wrong[0, 3] = 0.1  # camera 10 cm to the right of the truth: the scene appears 20 px (full res) / 10 px (align)
    photo = pq.render_colour(cs, geo.K_align, T_true, 160, 120).rgb * 255
    depth, _ = pq.render_depth_and_ids(cs.render, geo.K_depth, T_true, 80, 60)
    quality, _, _ = pq.measure_frame(cs, geo, 0, T_wrong, photo, depth)
    # 0.1 m sideways at 2 m with f = 400 px is 20 px at the full width of 320
    assert quality.shift_px == pytest.approx(20.0, abs=4.0)
    assert quality.dx_px > 0  # the photo content is to the right of the render: the render's camera sits too far right
    assert quality.ncc_best > quality.ncc0


def test_pnp_refit_recovers_a_perturbed_pose() -> None:
    pytest.importorskip("open3d")
    pytest.importorskip("cv2")
    cs = textured_plane(n=80, spacing=0.04)
    K, size = np.array([[500.0, 0.0, 319.5], [0.0, 500.0, 239.5], [0.0, 0.0, 1.0]]), (640, 480)
    T_true = np.eye(4)
    photo = (255 * pq.render_colour(cs, K, T_true, *size).rgb).astype(np.uint8)
    angle = np.radians(4.0)
    T_start = np.eye(4)
    T_start[:3, :3] = np.array([[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]])
    T_start[:3, 3] = [0.08, -0.05, 0.0]
    fit = pq.pnp_refit(cs, photo, K, size, (0.0, 0.0, 0.0, 0.0), T_start, work_size=size)
    assert fit is not None and fit.n_inliers >= 30
    deg, cm = pq.pose_difference(fit.T, T_true)
    assert deg < 0.5 and cm < 3.0
    assert fit.reproj_after_px < fit.reproj_before_px
