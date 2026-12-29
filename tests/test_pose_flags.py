from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from scene_graph_c import pose_flags as pf


def rot_z(deg: float) -> np.ndarray:
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1.0]])


def pose(R: np.ndarray, c: tuple[float, float, float]) -> np.ndarray:
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = c
    return T


def trajectory(n: int = 80) -> dict[int, np.ndarray]:
    """A curved walk: camera yaw and position change smoothly; frame indices step by 10."""
    return {10 * i: pose(rot_z(3.0 * i), (0.05 * i, 0.5 * np.sin(0.2 * i), 1.5)) for i in range(n)}


def apply_world_change(poses: dict[int, np.ndarray], R: np.ndarray, t: np.ndarray) -> dict[int, np.ndarray]:
    """The same trajectory in another world frame (what ARKit's own world is to the mesh frame)."""
    out = {}
    for f, T in poses.items():
        W = np.eye(4)
        W[:3, :3], W[:3, 3] = R, t
        out[f] = W @ T
    return out


# --- rigid fit ------------------------------------------------------------------------------------------------------


def test_chordal_mean_of_identical_rotations_is_that_rotation() -> None:
    R = rot_z(30)
    assert np.allclose(pf.chordal_mean_rotation(np.stack([R, R, R])), R)


def test_chordal_mean_is_a_proper_rotation() -> None:
    G = pf.chordal_mean_rotation(np.stack([rot_z(10), rot_z(20), rot_z(40)]))
    assert np.linalg.det(G) == pytest.approx(1.0)
    assert np.allclose(G @ G.T, np.eye(3))


def test_fit_offset_recovers_a_world_change() -> None:
    mesh = trajectory(20)
    R, t = rot_z(70), np.array([1.0, -2.0, 0.3])
    arkit = apply_world_change(mesh, R.T, -R.T @ t)  # ARKit world = inverse of that change
    frames = sorted(mesh)
    G, t_hat = pf.fit_offset(np.array([mesh[f] for f in frames]), np.array([arkit[f] for f in frames]))
    assert np.allclose(G, R)
    assert np.allclose(t_hat, t)


def test_rotation_angle_deg() -> None:
    assert pf.rotation_angle_deg(rot_z(25)) == pytest.approx(25.0)
    assert pf.rotation_angle_deg(np.eye(3)) == pytest.approx(0.0)


# --- per-frame disagreement -----------------------------------------------------------------------------------------


def test_identical_trajectories_in_another_world_agree_everywhere() -> None:
    mesh = trajectory()
    arkit = apply_world_change(mesh, rot_z(110), np.array([4.0, 1.0, -0.5]))
    rows = pf.pose_disagreement(mesh, arkit, window=30)
    assert len(rows) == len(mesh)
    # The angle is arccos((trace - 1) / 2), so an error e of the trace becomes an angle of sqrt(e) radians. One rounding
    # step of a trace near 3 (4.4e-16) already gives 1.2e-6 deg, and how many steps occur depends on the CPU's BLAS.
    # 1e-4 deg allows e = 3e-12 and is still 30,000 times below the 3 deg flag threshold.
    assert max(r.rot_deg for r in rows) < 1e-4
    assert max(r.trans_cm for r in rows) < 1e-6  # no arccos: the rounding is of the order of 1e-13 cm


def test_a_wrong_colmap_frame_is_flagged_and_the_others_are_not() -> None:
    arkit = trajectory()
    mesh = apply_world_change(arkit, rot_z(40), np.array([1.0, 2.0, 3.0]))
    bad = 400
    mesh[bad] = mesh[bad] @ pose(rot_z(8.0), (0.0, 0.0, 0.0))  # 8 deg
    mesh[bad][:3, 3] += np.array([0.25, 0.0, 0.0])  # 25 cm
    rows = {r.frame: r for r in pf.pose_disagreement(mesh, arkit, window=30)}
    assert rows[bad].rot_deg == pytest.approx(8.0, abs=0.5)
    assert rows[bad].trans_cm == pytest.approx(25.0, abs=1.0)
    others = [r for f, r in rows.items() if f != bad]
    assert max(r.rot_deg for r in others) < 0.5
    assert pf.flagged_frames(rows.values(), rot_deg=3.0, trans_cm=10.0) == {bad}


def test_a_cluster_of_bad_frames_does_not_hide_itself() -> None:
    arkit = trajectory()
    mesh = apply_world_change(arkit, rot_z(-20), np.array([0.0, 0.0, 1.0]))
    cluster = range(300, 380, 10)  # 8 of the 60 frames of a window
    for f in cluster:
        mesh[f] = mesh[f] @ pose(rot_z(6.0), (0.0, 0.0, 0.0))
    flagged = pf.flagged_frames(pf.pose_disagreement(mesh, arkit, window=60), rot_deg=3.0, trans_cm=1e9)
    assert flagged == set(cluster)


def test_slow_arkit_drift_is_absorbed_by_the_local_fit_but_not_by_a_global_one() -> None:
    mesh = trajectory(80)
    arkit = {f: T @ pose(rot_z(0.1 * (f / 10)), (0.0, 0.0, 0.0)) for f, T in mesh.items()}  # up to 8 deg drift
    local = pf.pose_disagreement(mesh, arkit, window=20)
    global_fit = pf.pose_disagreement(mesh, arkit, window=len(mesh))
    assert max(r.rot_deg for r in local) < 1.2
    assert max(r.rot_deg for r in global_fit) > 2.0


def test_window_none_compares_poses_as_they_are() -> None:
    mesh = trajectory(5)
    arkit = {f: T @ pose(rot_z(2.0), (0.0, 0.0, 0.0)) for f, T in mesh.items()}
    arkit[0] = pose(np.eye(3), (0.1, 0.0, 1.5))  # 10 cm from mesh[0]'s centre (0, 0, 1.5)
    rows = pf.pose_disagreement(mesh, arkit, window=None)
    assert rows[1].rot_deg == pytest.approx(2.0)
    assert rows[0].trans_cm == pytest.approx(10.0)


def test_only_frames_present_in_both_are_scored() -> None:
    mesh = trajectory(30)
    arkit = {f: T for f, T in mesh.items() if f % 20 == 0}
    assert [r.frame for r in pf.pose_disagreement(mesh, arkit, window=10)] == sorted(arkit)


def test_too_few_frames_gives_no_verdict() -> None:
    mesh = trajectory(4)
    rows = pf.pose_disagreement(mesh, mesh, window=60)
    assert all(np.isnan(r.rot_deg) and np.isnan(r.trans_cm) for r in rows)
    assert pf.flagged_frames(rows, rot_deg=0.0, trans_cm=0.0) == set()


@pytest.mark.parametrize(
    ("n", "i", "window", "expected"),
    [(100, 50, 60, (20, 80)), (100, 3, 60, (0, 60)), (100, 99, 60, (40, 100)), (10, 5, 60, (0, 10))],
)
def test_window_slice(n: int, i: int, window: int, expected: tuple[int, int]) -> None:
    assert pf.window_slice(n, i, window) == expected


# --- loading --------------------------------------------------------------------------------------------------------


def test_load_arkit_poses_reads_the_requested_key(tmp_path: Path) -> None:
    raw, aligned = np.eye(4), np.eye(4)
    raw[0, 3], aligned[0, 3] = 1.0, 2.0
    data = {
        "frame_000010": {"pose": raw.tolist(), "aligned_pose": aligned.tolist()},
        "frame_000020": {"pose": raw.tolist()},  # no aligned pose: skipped for that key
    }
    path = tmp_path / "pose_intrinsic_imu.json"
    path.write_text(json.dumps(data))
    assert sorted(pf.load_arkit_poses(path)) == [10, 20]
    only = pf.load_arkit_poses(path, pf.ALIGNED_KEY)
    assert sorted(only) == [10]
    assert only[10][0, 3] == 2.0


def test_colmap_by_index_uses_the_video_frame_number() -> None:
    T = np.eye(4)
    assert list(pf.colmap_by_index({"frame_000120.jpg": T, "iphone/frame_000005.jpg": T})) == [120, 5]


# --- evaluation helpers ---------------------------------------------------------------------------------------------


def test_roc_auc_perfect_inverted_and_tied() -> None:
    label = np.array([False, False, True, True])
    assert pf.roc_auc(np.array([0.1, 0.2, 0.8, 0.9]), label) == pytest.approx(1.0)
    assert pf.roc_auc(np.array([0.9, 0.8, 0.2, 0.1]), label) == pytest.approx(0.0)
    assert pf.roc_auc(np.ones(4), label) == pytest.approx(0.5)


def test_roc_auc_matches_the_pair_count_and_ignores_nan() -> None:
    score = np.array([1.0, 3.0, 2.0, 4.0, np.nan])
    label = np.array([False, True, False, True, True])
    # positives {3, 4}, negatives {1, 2}: all four pairs are won
    assert pf.roc_auc(score, label) == pytest.approx(1.0)
    assert np.isnan(pf.roc_auc(np.array([1.0, 2.0]), np.array([True, True])))


def test_precision_recall_counts_and_nan_is_not_flagged() -> None:
    score = np.array([0.1, 0.9, 0.8, np.nan, 0.7])
    label = np.array([False, True, False, True, True])
    pr = pf.precision_recall(score, label, 0.5)
    assert (pr.flagged, pr.true_positive, pr.positives) == (3, 2, 3)
    assert pr.precision == pytest.approx(2 / 3)
    assert pr.recall == pytest.approx(2 / 3)
    assert np.isnan(pf.precision_recall(score, label, 5.0).precision)


def test_best_f1_threshold_separates_two_groups() -> None:
    score = np.array([0.1, 0.2, 0.3, 2.0, 2.5, 3.0])
    label = np.array([False, False, False, True, True, True])
    t = pf.best_f1_threshold(score, label)
    assert 0.3 <= t < 2.0
    pr = pf.precision_recall(score, label, t)
    assert pr.precision == 1.0 and pr.recall == 1.0


def test_flag_score_is_the_larger_normalised_component() -> None:
    s = pf.flag_score(np.array([1.5, 0.1]), np.array([2.0, 30.0]), rot_ref=3.0, trans_ref=10.0)
    assert np.allclose(s, [0.5, 3.0])
