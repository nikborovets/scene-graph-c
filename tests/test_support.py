"""Tests of the support ratio on a synthetic camera ring (no server data)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from scene_graph_c.support import (
    SupportParams,
    bring_back,
    expected_visible_frames,
    filter_by_support,
    longest_side,
    sample_object_points,
    split_by_size,
    support_ratio,
    visible_fraction,
)

K = np.array([[200.0, 0, 127.5], [0, 200.0, 95.5], [0, 0, 1]])  # 256 x 192 depth image
H, W = 192, 256
PARAMS = SupportParams()


def pose(t=(0.0, 0.0, -2.0), looking_away: bool = False) -> np.ndarray:
    """cam2world: the camera at ``t`` looks along +z of the world (or along -z when ``looking_away``)."""
    T = np.eye(4)
    if looking_away:
        T[:3, :3] = np.diag([-1.0, 1.0, -1.0])  # 180 degrees about y
    T[:3, 3] = t
    return T


def obj_points() -> np.ndarray:
    """A 1 m bar along x at the world origin (64 points, so the whole set is sampled)."""
    pts = np.zeros((64, 3))
    pts[:, 0] = np.linspace(-0.5, 0.5, 64)
    return pts


def wall(depth: float) -> np.ndarray:
    return np.full((H, W), depth, dtype=np.float32)


def ring() -> tuple[list[int], dict[int, np.ndarray], dict[int, np.ndarray]]:
    """Frames 0-3 see the bar; 4 is occluded; 5 looks away; 6 is too far; 7 sees a quarter; 8 has no depth; 9 no pose;
    10 has an all-zero (unknown) depth map and sees the bar."""
    poses = {
        0: pose(),
        1: pose((0.3, 0.0, -2.5)),
        2: pose((-0.3, 0.1, -3.0)),
        3: pose((0.0, -0.1, -1.5)),
        4: pose(),
        5: pose(looking_away=True),
        6: pose((0.0, 0.0, -6.0)),
        7: pose((-1.485, 0.0, -2.0)),  # the bar sticks out of the right image edge: a quarter is inside
        8: pose(),
        10: pose(),
    }
    depth = {f: wall(5.0) for f in (0, 1, 2, 3, 5, 6, 7, 9)}
    depth[4] = wall(1.0)  # a surface 1 m in front of the camera hides the bar 2 m away
    depth[10] = np.zeros((H, W), dtype=np.float32)
    return list(range(11)), poses, depth


def test_expected_visible_frames_on_the_ring() -> None:
    frames, poses, depth = ring()
    got = expected_visible_frames(obj_points(), frames, poses, K, depth, PARAMS)
    assert got == [0, 1, 2, 3, 10]  # 4 occluded, 5 behind, 6 beyond 4 m, 7 a quarter, 8 no depth map, 9 no pose


def test_support_ratio_is_detected_over_expected_with_detected_frames_always_expected() -> None:
    frames, poses, depth = ring()
    obj = SimpleNamespace(id=0, points=obj_points().astype(np.float32), frames=(0, 1, 5))  # frame 5 looks away
    ratio, n_det, n_exp = support_ratio(obj, frames, poses, K, depth, PARAMS)
    assert (n_det, n_exp) == (3, 6) and ratio == pytest.approx(0.5)  # expected {0,1,2,3,10} + the detected frame 5
    full = SimpleNamespace(id=1, points=obj_points(), frames=(0, 1, 2, 3, 10))
    assert support_ratio(full, frames, poses, K, depth, PARAMS) == (1.0, 5, 5)
    none = SimpleNamespace(id=2, points=obj_points(), frames=())
    assert support_ratio(none, [4, 5], poses, K, depth, PARAMS) == (0.0, 0, 0)


def test_visible_fraction_pieces() -> None:
    pts = obj_points()
    assert visible_fraction(pts, pose(), K, wall(5.0), PARAMS) == 1.0
    assert visible_fraction(pts, pose(), K, wall(1.0), PARAMS) == 0.0  # occluded
    assert visible_fraction(pts, pose(), K, wall(1.95), PARAMS) == 1.0  # 5 cm nearer: within the 10 cm margin
    assert visible_fraction(pts, pose(), K, wall(1.85), PARAMS) == 0.0  # 15 cm nearer: occluded
    nan = np.full((H, W), np.nan, dtype=np.float32)
    assert visible_fraction(pts, pose(), K, nan, PARAMS) == 1.0  # invalid depth = unknown = not occluded
    assert visible_fraction(pts, pose(looking_away=True), K, wall(5.0), PARAMS) == 0.0
    assert visible_fraction(np.empty((0, 3)), pose(), K, wall(5.0), PARAMS) == 0.0
    near = SupportParams(max_range=1.9)
    assert visible_fraction(pts, pose(), K, wall(5.0), near) == 0.0  # the bar is 2 m away


def test_image_border_and_quarter_visible() -> None:
    pts = obj_points()
    quarter = visible_fraction(pts, pose((-1.485, 0.0, -2.0)), K, wall(5.0), PARAMS)
    assert quarter == pytest.approx(0.25, abs=0.05)
    no_border = SupportParams(border_px=0)
    assert (
        visible_fraction(pts, pose((-1.485, 0.0, -2.0)), K, wall(5.0), no_border) > quarter
    )  # the border costs pixels


def test_sampling_is_deterministic_and_bounded() -> None:
    pts = np.random.default_rng(0).uniform(size=(1000, 3))
    a, b = sample_object_points(pts, 64), sample_object_points(pts, 64)
    assert (
        a.shape == (64, 3)
        and (a == b).all()
        and a[0].tolist() == pts[0].tolist()
        and a[-1].tolist() == pts[-1].tolist()
    )
    assert sample_object_points(pts[:10], 64).shape == (10, 3)


def test_filter_by_support_accepts_tuples_floats_and_mappings() -> None:
    objs = [SimpleNamespace(id=i, frames=(0,) * n) for i, n in enumerate([5, 2, 5, 1])]
    ratios = [(0.9, 5, 6), (0.9, 2, 3), (0.1, 5, 50), (1.0, 1, 1)]
    assert [o.id for o in filter_by_support(objs, ratios, 0.3, 2)] == [0, 1]
    assert [o.id for o in filter_by_support(objs, [0.9, 0.9, 0.1, 1.0], 0.3, 2)] == [0, 1]  # floats: len(frames)
    assert [o.id for o in filter_by_support(objs, dict(enumerate(ratios)), 0.3, 3)] == [0]
    assert filter_by_support([], [], 0.3, 2) == []


def sized(oid: int, x: float, size: float, label: str = "cup") -> SimpleNamespace:
    """An object with its centroid at ``(x, 0, 0)`` whose longest side is ``size`` (along y)."""
    half = np.array([size / 4, size / 2, size / 4])
    centre = np.array([x, 0.0, 0.0])
    return SimpleNamespace(id=oid, label=label, centroid=centre, bbox=np.stack([centre - half, centre + half]))


def test_bring_back_needs_the_score_and_the_size() -> None:
    rejected = [sized(1, 1.0, 0.25), sized(2, 2.0, 0.25), sized(3, 3.0, 0.5), sized(4, 4.0, 0.49)]
    entries = {1: (0.5, 20, 40), 2: (0.5, 19, 38), 3: (0.7, 70, 100), 4: (0.7, 70, 100)}
    back = bring_back([], rejected, entries, 10.0, 0.5, 0.05, 0.5)
    assert [o.id for o in back] == [4, 1]  # best first; 2 has 9.5, 3 is not below 0.5 m; 1 is exactly at 10


def test_bring_back_skips_second_copies_of_the_same_class() -> None:
    def back(kept: list, *rejected: SimpleNamespace) -> list[int]:
        entries = {o.id: (0.5, 30 + o.id, 60 + 2 * o.id) for o in rejected}  # a higher id has a higher score
        return [o.id for o in bring_back(kept, rejected, entries, 10.0, 0.5, 0.05, 0.5)]

    cup = [sized(0, 0.0, 0.25)]
    assert back(cup, sized(1, 0.125, 0.25)) == []  # exactly half of the size: still a copy
    assert back(cup, sized(1, 0.13, 0.25)) == [1]  # just outside
    assert back(cup, sized(1, 0.13, 0.49)) == [1]  # the smaller of the two sizes counts, not the larger
    assert back(cup, sized(1, 0.0, 0.25, "book")) == [1]  # another class may be at the same place
    assert back([sized(0, 0.0, 0.04)], sized(1, 0.05, 0.04)) == []  # tiny: 5 cm counts, not half of the size
    assert back([], sized(1, 0.0, 0.25), sized(2, 0.1, 0.25)) == [2]  # 1 is a copy of 2, which came back first
    assert back(cup) == []


def test_split_by_size_drops_from_the_limit_on() -> None:
    objs = [sized(0, 0.0, 0.75), sized(1, 0.0, 0.5), sized(2, 0.0, 0.25)]
    assert [longest_side(o) for o in objs] == [0.75, 0.5, 0.25]
    small, large = split_by_size(objs, 0.5)
    assert [o.id for o in small] == [2] and [o.id for o in large] == [0, 1]
