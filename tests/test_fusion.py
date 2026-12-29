"""Tests of fusion v2 (point-overlap matching, view rejection, robust geometry, post-merge) on synthetic clouds."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from scene_graph_c import fusion
from scene_graph_c.detections import Detection
from scene_graph_c.fusion import (
    FusionParams,
    PointIndex,
    box_iou,
    fuse_detections,
    geometric_median,
    largest_component,
    oracle_fusion,
    reject_views,
    voxel_downsample,
    voxel_keys,
)

CUP = (1.0, 1.0, 1.0)


def box_points(center, size=(0.08, 0.08, 0.08), step: float = 0.005) -> np.ndarray:
    """A regular grid of points (spacing ``step``) filling the axis-aligned box of the given centre and size."""
    axes = [np.arange(-s / 2, s / 2 + 1e-9, step) for s in size]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    return (grid + np.asarray(center)).astype(np.float32)


def make_det(frame: int, label: str, points: np.ndarray, score: float = 0.8, instance_id: int = -1) -> Detection:
    return Detection(frame, label, score, points, len(points), instance_id, np.zeros(4))


def det(frame: int, label: str, center, score: float = 0.8, instance_id: int = -1, shift=(0, 0, 0)) -> Detection:
    return make_det(frame, label, box_points(np.asarray(center) + np.asarray(shift)), score, instance_id)


def extent(obj) -> np.ndarray:
    return obj.bbox[1] - obj.bbox[0]


# ---- matching, rejection, geometry -----------------------------------------------------------------------------


def test_two_detections_of_one_cup_in_two_frames_fuse() -> None:
    objs = fuse_detections([det(0, "cup", CUP, 0.6), det(5, "cup", CUP, shift=(0.01, 0, 0), score=0.8)])
    assert len(objs) == 1
    o = objs[0]
    assert o.label == "cup" and o.n_detections == 2 and o.frames == (0, 5) and o.rejected == ()
    assert o.score == pytest.approx(0.7)
    np.testing.assert_allclose(o.centroid, [1.005, 1, 1], atol=0.005)
    np.testing.assert_allclose(o.centroid, o.points.mean(axis=0), atol=1e-5)  # D-12
    np.testing.assert_allclose(o.bbox[0], [0.96 + 0.0008, 0.9608, 0.9608], atol=0.012)  # 2nd percentile of the cube
    assert o.points.dtype == np.float32


def test_one_cup_with_a_half_displaced_mask_keeps_the_box_of_the_cup() -> None:
    """Frame 3's mask is 30 % on the cup, 70 % on the wall 40 cm behind: it joins by overlap, then it is rejected."""
    good = box_points(CUP)
    wall = good.copy()
    wall[int(len(wall) * 0.3) :] += np.array([0, 0.4, 0], dtype=np.float32)  # 70 % of the grid sits on the wall
    dets = [det(f, "cup", CUP) for f in (0, 1, 2, 4)] + [make_det(3, "cup", wall)]
    (obj,) = fuse_detections(dets)
    assert obj.n_detections == 4 and obj.frames == (0, 1, 2, 4)
    assert [r.frame for r in obj.rejected] == [3] and obj.rejected[0].deviation > obj.rejected[0].threshold == 0.5
    assert extent(obj).max() < 0.085 and obj.points[:, 1].max() < 1.045  # nothing of the wall


@pytest.mark.parametrize("k", [1, 2])
def test_a_whole_mask_on_the_wall_does_not_touch_the_cup(k: int) -> None:
    dets = [det(f, "cup", CUP) for f in range(5)]
    dets[2] = det(2, "cup", CUP, shift=(0, 0.4, 0))  # the whole mask lifted onto the wall
    objs = fuse_detections(dets, FusionParams(k=k))
    cup = max(objs, key=lambda o: o.n_detections)
    assert cup.n_detections == 4 and extent(cup).max() < 0.085
    assert len(objs) == (2 if k == 1 else 1)  # with k = 2 the lone wall detection is dropped


def test_two_views_cannot_reject_each_other() -> None:
    consensus, deviation, threshold = reject_views(np.array([[0.0, 0, 0], [1.0, 0, 0]]), 0.1, 3.0)
    assert threshold == float("inf") and deviation.tolist() == [0.5, 0.5] and consensus[0] == 0.5


def test_geometric_median_ignores_an_outlier_and_rejection_threshold() -> None:
    pts = np.array([[0.0, 0, 0], [0.01, 0, 0], [0, 0.01, 0], [2.0, 0, 0]])
    assert np.linalg.norm(geometric_median(pts)) < 0.02
    _, deviation, threshold = reject_views(pts, 0.1, 3.0)
    assert threshold == pytest.approx(0.1) and deviation[3] > threshold and (deviation[:3] <= threshold).all()


def test_two_books_side_by_side_are_not_merged() -> None:
    """Standing books 3 x 15 x 20 cm with a 4 cm gap, each detection on its own book: two objects."""
    size = (0.03, 0.15, 0.2)
    left, right = (1.0, 1.0, 1.0), (1.07, 1.0, 1.0)
    dets = [make_det(f, "book", box_points(left if f % 2 == 0 else right, size)) for f in range(6)]
    objs = fuse_detections(dets, FusionParams(fuse_dist=0.0))
    assert sorted(o.frames for o in objs) == [(0, 2, 4), (1, 3, 5)]
    assert all(extent(o)[0] < 0.04 for o in objs)


def test_the_distance_rule_can_be_switched_off_and_joins_when_on() -> None:
    apart = [det(0, "cup", (0, 0, 0)), det(1, "cup", (0.12, 0, 0))]  # 4 cm gap between the cubes: no overlap
    assert len(fuse_detections(apart, FusionParams(k=1, fuse_dist=0.15))) == 1
    assert len(fuse_detections(apart, FusionParams(k=1, fuse_dist=0.0))) == 2
    assert len(fuse_detections(apart, FusionParams(k=1, fuse_dist=0.05))) == 2


def test_overlap_rule_picks_the_highest_share_object() -> None:
    a, b = det(0, "cup", (0, 0, 0)), det(1, "cup", (0.14, 0, 0))  # 6 cm gap: two objects
    third = make_det(2, "cup", box_points((0.085, 0, 0)))  # nearer to b: its share with b is the larger
    objs = fuse_detections([a, b, third], FusionParams(k=1, fuse_dist=0.0, merge_overlap=2.0, merge_iou=2.0))
    assert sorted(o.n_detections for o in objs) == [1, 2]
    assert next(o for o in objs if o.n_detections == 2).centroid[0] > 0.1  # joined b


def test_fragments_of_one_object_from_different_views_merge_afterwards() -> None:
    """Left and right ends are seen apart (6 cm gap), then a whole view joins the left one; the right one merges."""
    size_end, size_whole = (0.08, 0.08, 0.08), (0.22, 0.08, 0.08)
    dets = [
        det(0, "cup", (0.04, 0, 0)),
        det(1, "cup", (0.04, 0, 0)),
        det(2, "cup", (0.18, 0, 0)),
        det(3, "cup", (0.18, 0, 0)),
        make_det(4, "cup", box_points((0.11, 0, 0), size_whole)),
    ]
    separate = fuse_detections(dets, FusionParams(fuse_dist=0.0, merge_overlap=2.0, merge_iou=2.0))
    assert len(separate) == 2 and size_end[0] < size_whole[0]  # without the post-merge pass the fragments stay apart
    (obj,) = fuse_detections(dets, FusionParams(fuse_dist=0.0))
    assert obj.frames == (0, 1, 2, 3, 4) and obj.n_detections == 5 and extent(obj)[0] > 0.2


def test_post_merge_by_box_iou_alone() -> None:
    """Two shells of one cube, offset by 2 cm so no point is within 0.5 mm of the other: the IoU merges them."""
    shell_a = box_points((0, 0, 0), (0.2, 0.2, 0.2), step=0.02)
    shell_b = box_points((0.0, 0.0, 0.0), (0.2, 0.2, 0.2), step=0.02) + np.float32(0.01)
    dets = [make_det(0, "box", shell_a), make_det(1, "box", shell_a), make_det(2, "box", shell_b)]
    params = FusionParams(k=1, fuse_dist=0.0, match_radius=0.0005, fuse_overlap=0.9, merge_overlap=2.0, merge_iou=0.3)
    assert len(fuse_detections(dets, params)) == 1
    assert len(fuse_detections(dets, dataclasses.replace(params, merge_iou=2.0))) == 2
    assert len(fuse_detections(dets, dataclasses.replace(params, merge_iou=0.0))) == 2  # 0 = rule off (the default)


def test_box_iou() -> None:
    unit = np.array([[0.0, 0, 0], [1, 1, 1]])
    assert box_iou(unit, unit) == pytest.approx(1.0)
    assert box_iou(unit, unit + [0.5, 0, 0]) == pytest.approx(1 / 3)
    assert box_iou(unit, unit + 2) == 0.0


def test_largest_component_drops_the_displaced_piece() -> None:
    near, far = box_points((0, 0, 0)), box_points((0, 0.4, 0), (0.04, 0.04, 0.04))
    kept = largest_component(np.concatenate([near, far]), 0.03)
    assert len(kept) == len(near) and kept[:, 1].max() < 0.1
    assert len(largest_component(np.empty((0, 3), np.float32), 0.03)) == 0
    two_equal_sides_touching = largest_component(box_points((0, 0, 0), (0.1, 0.01, 0.01)), 0.03)
    assert len(two_equal_sides_touching) == len(box_points((0, 0, 0), (0.1, 0.01, 0.01)))  # connected across cells


# ---- bookkeeping -----------------------------------------------------------------------------------------------


def test_k_counts_distinct_frames() -> None:
    same_frame = [det(0, "cup", CUP), det(0, "cup", CUP)]
    assert fuse_detections(same_frame) == []  # two detections, one frame: below k = 2
    # exclusivity: two masks of one frame are two tracks (and co-visible, so they never merge afterwards)
    objs = fuse_detections(same_frame, FusionParams(k=1))
    assert [(o.n_detections, o.frames) for o in objs] == [(1, (0,)), (1, (0,))]
    assert len(fuse_detections([*same_frame, det(7, "cup", CUP)], FusionParams(k=1))) == 2
    assert len(fuse_detections([*same_frame, det(7, "cup", CUP)])) == 1  # k = 2: only the track that got frame 7


def test_exclude_frames_ignores_those_detections() -> None:
    dets = [det(f, "cup", CUP) for f in (0, 1, 2)]
    (obj,) = fuse_detections(dets, FusionParams(exclude_frames=frozenset({1})))
    assert obj.frames == (0, 2) and obj.n_detections == 2
    assert fuse_detections(dets, FusionParams(exclude_frames=frozenset({0, 1}))) == []
    assert fuse_detections(dets, FusionParams(exclude_frames=frozenset({99})))[0].frames == (0, 1, 2)


def test_a_cup_and_a_mug_at_the_same_place_stay_apart() -> None:
    objs = fuse_detections([det(0, "cup", CUP), det(1, "mug", CUP), det(2, "cup", CUP)], FusionParams(k=1))
    assert sorted((o.label, o.n_detections) for o in objs) == [("cup", 2), ("mug", 1)]


def test_labels_are_normalised_and_votes_kept() -> None:
    objs = fuse_detections([det(0, "Books", (0, 0, 0)), det(1, "book", (0, 0, 0))])
    assert len(objs) == 1 and objs[0].label == "book" and objs[0].label_votes == {"Books": 1, "book": 1}


def test_far_detections_are_separate_objects_and_k_filters() -> None:
    dets = [det(0, "cup", (0, 0, 0)), det(1, "cup", (0, 0, 0)), det(2, "cup", (3, 0, 0))]
    objs = fuse_detections(dets)  # k = 2: the lone cup at x = 3 is dropped
    assert [o.n_detections for o in objs] == [2] and objs[0].id == 0
    assert len(fuse_detections(dets, FusionParams(k=1))) == 2
    assert fuse_detections(dets, FusionParams(k=3)) == []


def test_points_are_downsampled_to_1_cm_and_empty_detections_ignored() -> None:
    empty = make_det(2, "cup", np.empty((0, 3), np.float32))
    o = fuse_detections([det(0, "cup", (0, 0, 0)), det(1, "cup", (0, 0, 0)), empty])[0]
    assert len(o.points) == len(voxel_downsample(o.points, 0.01)) <= 9**3


def test_detections_are_processed_in_frame_order() -> None:
    dets = [det(9, "cup", (0, 0, 0)), det(1, "cup", (0, 0, 0))]
    assert fuse_detections(dets)[0].frames == (1, 9)


def test_voxel_helpers() -> None:
    pts = np.array([[0.001, 0.001, 0.001], [0.004, 0.004, 0.004], [0.011, 0.0, 0.0]])
    assert len(voxel_keys(pts, 0.01)) == 2
    down = voxel_downsample(pts, 0.01)
    assert len(down) == 2 and any(np.allclose(p, [0.0025, 0.0025, 0.0025]) for p in down)
    assert voxel_downsample(np.empty((0, 3)), 0.01).shape == (0, 3)
    assert voxel_keys(np.array([[-0.001, 0.0, 0.0]]), 0.01)[0] < voxel_keys(np.array([[0.001, 0.0, 0.0]]), 0.01)[0]


# ---- nearest-neighbour backends --------------------------------------------------------------------------------


def test_point_index_hash_fallback_matches_brute_force() -> None:
    rng = np.random.default_rng(0)
    ref, query = rng.uniform(-0.2, 0.2, (400, 3)), rng.uniform(-0.25, 0.25, (300, 3))
    brute = np.linalg.norm(query[:, None] - ref[None], axis=2).min(axis=1) <= 0.03
    got = PointIndex(ref, 0.03, use_scipy=False).within(query)
    assert (got == brute).mean() > 0.995 and got.any() and not got.all()  # allow float noise at exactly the radius
    if fusion.cKDTree is not None:
        np.testing.assert_array_equal(PointIndex(ref, 0.03, use_scipy=True).within(query), got)


def test_point_index_edge_cases() -> None:
    assert PointIndex(np.empty((0, 3)), 0.03, use_scipy=False).share(np.zeros((2, 3))) == 0.0
    idx = PointIndex(np.zeros((1, 3)), 0.03, use_scipy=False)
    assert idx.share(np.empty((0, 3))) == 0.0 and idx.share(np.array([[0.02, 0, 0], [0.05, 0, 0]])) == 0.5


# ---- the oracle ceiling ----------------------------------------------------------------------------------------


def test_oracle_fusion_groups_by_instance_id_and_ignores_unknown() -> None:
    dets = [
        det(0, "cup", (0, 0, 0), instance_id=7),
        det(1, "mug", (3, 0, 0), instance_id=7),  # a wrong label does not split the instance
        det(2, "cup", (0, 0, 0), instance_id=7),
        det(0, "pen", (1, 1, 1), instance_id=8),
        det(1, "pen", (1, 1, 1), instance_id=-1),  # no GT id: ignored
    ]
    objs = oracle_fusion(dets)  # k = 2 drops the pen
    assert len(objs) == 1 and objs[0].label == "cup" and objs[0].instance_ids == (7,) and objs[0].n_detections == 3
    assert objs[0].rejected == () and objs[0].bbox[1][0] > 2.9  # the mug-labelled mask at x = 3 is kept: no filtering
    assert len(oracle_fusion(dets, k=1)) == 2


# ---- v3: frame exclusivity, co-visibility guard, point-based view rejection ------------------------------------


def two_books(frames_together: range, frames_left: range = range(0), size=(0.03, 0.15, 0.2)):
    """Touching standing books (3 cm thick, no gap), seen together in ``frames_together`` and left alone later."""
    left, right = (1.0, 1.0, 1.0), (1.03, 1.0, 1.0)
    dets = []
    for f in frames_together:
        dets += [make_det(f, "book", box_points(left, size)), make_det(f, "book", box_points(right, size))]
    dets += [make_det(f, "book", box_points(left, size)) for f in frames_left]
    return dets


def test_exclusivity_keeps_two_touching_books_apart_when_seen_together() -> None:
    """The books touch (the overlap rule alone would join each mask to both), but frames 0-3 show two masks each."""
    objs = fuse_detections(two_books(range(4)))
    assert len(objs) == 2 and all(o.n_detections == 4 and o.frames == (0, 1, 2, 3) for o in objs)
    assert all(extent(o)[0] < 0.045 for o in objs)  # 3 cm thick each, never a 6 cm slab
    # the same detections one by one in separate frames would chain: the old behaviour needs a frame without exclusivity
    one_per_frame = [make_det(f, "book", d.points) for f, d in enumerate(two_books(range(4)))]
    assert len(fuse_detections(one_per_frame, FusionParams(k=1))) == 1  # not co-visible: indistinguishable


def test_a_straddling_view_does_not_chain_two_objects() -> None:
    """Cups A and B (6 cm gap) are seen apart in frames 0-2; frame 3's mask is 60 % on A, 40 % on B; 4-5 apart."""
    a, b = (0.0, 0.0, 0.0), (0.14, 0.0, 0.0)
    pts_a, pts_b = box_points(a), box_points(b)
    straddle = np.concatenate([pts_a[: int(len(pts_a) * 0.6)], pts_b[: int(len(pts_b) * 0.4)]])
    dets = []
    for f in (0, 1, 2, 4, 5):
        dets += [make_det(f, "cup", pts_a), make_det(f, "cup", pts_b)]
    dets.append(make_det(3, "cup", straddle))
    objs = fuse_detections(dets)
    assert len(objs) == 2
    assert sorted(extent(o)[0] for o in objs)[1] < 0.1  # no 22 cm object spanning both
    assert all(5 in o.frames and 4 in o.frames for o in objs)


def test_partial_views_of_a_one_metre_object_are_all_kept_and_the_box_reaches_a_metre() -> None:
    """A 1 m rail: three views of the left 40 cm, one of the right 60 cm, one complete view (all on seen surface)."""
    rail = box_points((0, 0, 0), (1.0, 0.04, 0.04), step=0.01)
    parts = [(-0.5, -0.1), (-0.5, -0.1), (-0.5, -0.1), (-0.1, 0.5), (-0.5, 0.5)]
    dets = [
        make_det(f, "pipe", rail[(rail[:, 0] >= lo - 1e-6) & (rail[:, 0] <= hi + 1e-6)])
        for f, (lo, hi) in enumerate(parts)
    ]
    (obj,) = fuse_detections(dets)
    assert obj.rejected == () and obj.n_detections == 5
    assert extent(obj)[0] > 0.95
    centroid_mode = fuse_detections(dets, FusionParams(reject_mode="centroid"))
    assert (
        len(centroid_mode) == 1 and len(centroid_mode[0].rejected) > 0
    )  # the v2 rule drops the good views (failure 3)


def test_a_view_mostly_on_the_wall_is_rejected_and_the_modes_differ() -> None:
    good = box_points(CUP)
    wall = good.copy()
    wall[int(len(wall) * 0.3) :] += np.array([0, 0.2, 0], dtype=np.float32)  # 70 % of the view on a wall 20 cm behind
    dets = [det(f, "cup", CUP) for f in (0, 1, 2, 4)] + [make_det(3, "cup", wall)]
    (obj,) = fuse_detections(dets)
    assert [r.frame for r in obj.rejected] == [3] and obj.points[:, 1].max() < 1.045
    (off,) = fuse_detections(dets, FusionParams(reject_mode="off"))
    assert off.rejected == () and off.n_detections == 5
    with pytest.raises(ValueError, match="reject_mode"):
        FusionParams(reject_mode="nope")


def test_two_views_or_fewer_are_never_rejected_by_points() -> None:
    dets = [det(0, "cup", CUP), make_det(1, "cup", box_points(CUP) + np.array([0, 0.03, 0], dtype=np.float32))]
    (obj,) = fuse_detections(dets, FusionParams(fuse_dist=0.0, fuse_overlap=0.1))
    assert obj.rejected == () and obj.n_detections == 2


def test_co_visible_tracks_never_post_merge_but_do_when_the_guard_is_off() -> None:
    """Two cups side by side (touching), always seen together; fuse_dist is off and merge_overlap is low."""
    dets = two_books(range(3), size=(0.08, 0.08, 0.08))
    assert len(fuse_detections(dets)) == 2
    unguarded = fuse_detections(dets, FusionParams(merge_max_shared_frames=0, merge_overlap=0.1))
    assert len(unguarded) == 1  # the overlap alone would fuse them
    assert len(fuse_detections(dets, FusionParams(merge_max_shared_frames=3, merge_overlap=0.1))) == 2  # only 3 shared


def test_new_param_defaults_are_the_documented_ones() -> None:
    p = FusionParams()
    assert (p.reject_mode, p.reject_dist, p.reject_frac) == ("points", 0.05, 0.5)
    assert (p.merge_max_shared_frames, p.merge_iou, p.merge_overlap, p.k) == (1, 0.0, 0.25, 2)
    assert p.box_min_views == 1


# ---- the fast view rejection gives the decisions of the pairwise definition ------------------------------------


def reference_rejection(views, radius: float, frac: float) -> tuple[list[bool], list[float]]:
    """The point-based rejection written out pairwise and without any shortcut (the first version of v3)."""
    n = len(views)
    covers = {
        (i, j): PointIndex(views[j].points, radius).within(views[i].points)
        for i in range(n)
        for j in range(n)
        if i != j
    }
    support = [
        sum((covers[i, j] for j in range(n) if j != i), np.zeros(len(views[i].points), dtype=int)) for i in range(n)
    ]
    kept, fractions = [True] * n, [0.0] * n
    for _ in range(fusion._REJECT_PASSES):
        active = [i for i in range(n) if kept[i]]
        if len(active) < 3:
            break
        for i in active:
            fractions[i] = float((support[i] == 0).mean())
        bad = sorted((i for i in active if fractions[i] > frac), key=lambda i: -fractions[i])[: len(active) - 2]
        if not bad:
            break
        for r in bad:
            kept[r] = False
        for i in active:
            for r in bad:
                if i != r:
                    support[i] = support[i] - covers[i, r]
    return kept, fractions


def random_views(rng: np.random.Generator, n: int) -> list:
    """Views of one noisy surface (a 30 cm patch), partial and shifted, with a few views that do not belong."""
    views = []
    for v in range(n):
        centre = rng.uniform(0.0, 0.3, size=2)
        size = rng.uniform(0.08, 0.3)
        xy = rng.uniform(0.0, 0.3, size=(rng.integers(150, 600), 2))
        xy = xy[np.all(np.abs(xy - centre) < size / 2, axis=1)]
        if len(xy) < 5:
            xy = rng.uniform(0.0, 0.3, size=(50, 2))
        z = 0.02 * np.sin(8 * xy[:, 0]) + rng.normal(0, 0.004, len(xy))
        pts = np.column_stack([xy, z]) + (rng.uniform(-0.12, 0.12, 3) if v % 4 == 3 else 0.0)
        views.append(fusion._make_view(make_det(v, "cup", pts.astype(np.float32)), 0.01))
    return views


@pytest.mark.parametrize("seed", range(6))
def test_fast_rejection_matches_the_pairwise_definition(seed: int) -> None:
    rng = np.random.default_rng(seed)
    views = random_views(rng, int(rng.integers(5, 14)))
    cover = fusion._Coverage(0.05)
    cover.extend(views[:3])  # incremental growth gives the same structure as one go
    cover.extend(views)
    for frac in (0.2, 0.5):
        assert fusion.reject_views_by_points(views, cover, frac) == reference_rejection(views, 0.05, frac)
    one_go = fusion._Coverage(0.05)
    one_go.extend(views)
    assert all((cover.first(i) == one_go.first(i)).all() for i in range(len(views)))
    assert (cover.n_unc == [(one_go.first(i) < 0).sum() for i in range(len(views))]).all()


def test_the_random_views_exercise_the_drop_path() -> None:
    """Sanity of the generator: views that do not belong get rejected in some seed, so the drop path is covered."""
    dropped = 0
    for seed in range(6):
        rng = np.random.default_rng(seed)
        views = random_views(rng, 10)
        cover = fusion._Coverage(0.05)
        cover.extend(views)
        dropped += len(views) - sum(fusion.reject_views_by_points(views, cover, 0.5)[0])
    assert dropped > 0


# ---- box_min_views ----------------------------------------------------------------------------------------------


def spill_dets() -> list[Detection]:
    """A cup seen by three views; one of them also carries a 4 cm slab on the +x side that no other view sees."""
    cube = box_points(CUP)
    slab = box_points(np.asarray(CUP) + np.array([0.06, 0.0, 0.0]), size=(0.04, 0.08, 0.08))
    return [
        make_det(0, "cup", np.concatenate([cube, slab])),
        make_det(1, "cup", cube),
        make_det(2, "cup", cube),
    ]


def test_box_min_views_leaves_out_what_only_one_view_saw() -> None:
    dets = spill_dets()
    (one,) = fuse_detections(dets)
    (two,) = fuse_detections(dets, FusionParams(box_min_views=2))
    assert one.rejected == () and two.rejected == () and one.n_detections == two.n_detections == 3
    assert extent(one)[0] > 0.105 and extent(two)[0] < 0.095  # the slab is out of the box ...
    np.testing.assert_allclose(extent(one)[1:], extent(two)[1:], atol=1e-6)
    assert one.centroid[0] > 1.01 and abs(two.centroid[0] - 1.0) < 0.006  # ... and out of the centroid
    np.testing.assert_array_equal(one.points, two.points)  # the point set itself is the same
    np.testing.assert_allclose(one.centroid, one.points.mean(axis=0), atol=1e-5)  # D-12 holds for 1
    assert fuse_detections(dets, FusionParams(box_min_views=1))[0].bbox.tolist() == one.bbox.tolist()


def test_box_min_views_falls_back_to_all_points_and_never_changes_the_grouping() -> None:
    dets = spill_dets()[:2]
    (base,) = fuse_detections(dets)
    (three,) = fuse_detections(dets, FusionParams(box_min_views=3))  # no cell is seen by 3 views
    np.testing.assert_array_equal(base.bbox, three.bbox)
    np.testing.assert_array_equal(base.centroid, three.centroid)
    many = [*spill_dets(), *[make_det(10 + i, "mug", box_points((3, 3, 3)) + i * 0.002) for i in range(3)]]
    plain, strict = fuse_detections(many), fuse_detections(many, FusionParams(box_min_views=2))
    assert [(o.label, o.frames, o.n_detections) for o in plain] == [(o.label, o.frames, o.n_detections) for o in strict]
    with pytest.raises(ValueError, match="box_min_views"):
        FusionParams(box_min_views=0)
