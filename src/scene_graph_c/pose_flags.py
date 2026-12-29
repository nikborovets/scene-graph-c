"""A per-frame pose flag that needs no ground truth: COLMAP poses against the raw ARKit poses of the same video.

``iphone/pose_intrinsic_imu.json`` holds, for **every** video frame (8364 in cc5237fd77, while COLMAP registers only a
subset), a raw ARKit camera-to-world ``pose`` and an ``aligned_pose``. The raw poses live in ARKit's own world and
drift slowly; the COLMAP poses live in the mesh frame. Two independent trackers should agree up to a slowly varying
rigid transform, so a frame whose COLMAP pose departs from that transform is suspicious.

Method
------
For frame ``i`` take the ``window`` nearest COLMAP frames (in frame order), leave frame ``i`` out, and estimate the
rigid transform ``(G, t)`` that maps the ARKit poses onto the COLMAP poses:

* ``G`` is the chordal mean of ``R_colmap_j @ R_arkit_j^T`` (orientation only, so a straight walking path does not make
  it ill-posed); the scale is fixed to 1 (both trackers are metric);
* ``t`` is the mean of ``c_colmap_j - G @ c_arkit_j`` over camera centres;
* a few trimming rounds drop the worst fraction of the window, so a cluster of bad frames (up to ~30 % of the window)
  does not pull the fit.

The flag score of frame ``i`` is the rotation angle and the centre distance between its COLMAP pose and the ARKit pose
mapped by ``(G, t)``.

Conventions (see lifting.py and scannetpp.py, D-16..D-22)
--------------------------------------------------------
* Poses are ``T_cam2world`` (4x4), keyed by the video frame index. ARKit ``pose`` and ``aligned_pose`` use the same
  camera axes as the COLMAP poses here (+z forward), so no axis flip is applied.
* Angles are in degrees, distances in cm.
* Leakage: only ``pose`` (raw ARKit) is used by default, which carries no information from the laser scan or the mesh.
  ``aligned_pose`` is not independent of the COLMAP poses (see scripts/pose_flags.py), so it is offered for comparison
  only (``key="aligned_pose"``).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scene_graph_c.scannetpp import frame_index

RAW_KEY = "pose"
ALIGNED_KEY = "aligned_pose"
# COLMAP frames per local fit. 120 rather than 60, so that a cluster of 20-30 bad frames stays under the trimmed share
# (dev scene; adversarial check V6, finding F1).
WINDOW = 120
MIN_FIT_FRAMES = 6  # a window with fewer usable frames gives no verdict (NaN)
TRIM_KEEP = 0.7  # share of the window kept after each trimming round
TRIM_ROUNDS = 3
ROT_REF_DEG = 1.0  # trimming ranks frames by max(rot / ROT_REF_DEG, trans / TRANS_REF_CM)
TRANS_REF_CM = 5.0


# ---- Loading ------------------------------------------------------------------------------------------------------


def load_arkit_poses(imu_json: str | Path, key: str = RAW_KEY) -> dict[int, np.ndarray]:
    """{video frame index: ``T_cam2world``} of ``pose`` (raw ARKit) or ``aligned_pose`` of the IMU json.

    The json keys are ``frame_000123`` (no extension).
    """
    data = json.loads(Path(imu_json).read_text())
    return {frame_index(f"{name}.jpg"): np.array(v[key], dtype=np.float64) for name, v in data.items() if key in v}


def colmap_by_index(poses: Mapping[str, np.ndarray]) -> dict[int, np.ndarray]:
    """{frame name: T} of ``scannetpp.load_colmap`` -> {video frame index: T}."""
    return {frame_index(name): T for name, T in poses.items()}


# ---- Rigid fit ----------------------------------------------------------------------------------------------------


def rotation_angle_deg(R: np.ndarray) -> float:
    """Angle of a 3x3 rotation matrix in degrees."""
    return float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1.0, 1.0))))


def chordal_mean_rotation(rotations: np.ndarray) -> np.ndarray:
    """Rotation closest (Frobenius) to the mean of an (n, 3, 3) stack of rotations."""
    U, _, Vt = np.linalg.svd(rotations.sum(axis=0))
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(U @ Vt))])
    return U @ D @ Vt


def fit_offset(ref: np.ndarray, src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rigid ``(G, t)`` with ``G @ R_src ~ R_ref`` and ``G @ c_src + t ~ c_ref`` for two (n, 4, 4) pose stacks."""
    G = chordal_mean_rotation(np.einsum("nij,nkj->nik", ref[:, :3, :3], src[:, :3, :3]))
    t = (ref[:, :3, 3] - src[:, :3, 3] @ G.T).mean(axis=0)
    return G, t


def residuals(ref: np.ndarray, src: np.ndarray, G: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per pose: (rotation angle in degrees, centre distance in cm) between ``ref`` and ``src`` mapped by ``(G, t)``."""
    rel = np.einsum("nji,njk->nik", ref[:, :3, :3], np.einsum("ij,njk->nik", G, src[:, :3, :3]))
    rot = np.degrees(np.arccos(np.clip((np.trace(rel, axis1=1, axis2=2) - 1) / 2, -1.0, 1.0)))
    trans = 100 * np.linalg.norm(ref[:, :3, 3] - (src[:, :3, 3] @ G.T + t), axis=1)
    return rot, trans


def robust_offset(ref: np.ndarray, src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """:func:`fit_offset` with trimming: refit on the best ``TRIM_KEEP`` share, ``TRIM_ROUNDS`` times."""
    keep = np.arange(len(ref))
    G, t = fit_offset(ref, src)
    for _ in range(TRIM_ROUNDS):
        rot, trans = residuals(ref, src, G, t)
        cost = np.maximum(rot / ROT_REF_DEG, trans / TRANS_REF_CM)
        keep = np.argsort(cost, kind="stable")[: max(MIN_FIT_FRAMES, int(TRIM_KEEP * len(ref)))]
        G, t = fit_offset(ref[keep], src[keep])
    return G, t


# ---- Per-frame disagreement ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PoseDisagreement:
    """How far one COLMAP pose is from the ARKit pose after the local rigid alignment (NaN: no verdict)."""

    frame: int
    rot_deg: float
    trans_cm: float
    n_fit: int  # frames in the fit (after leaving the frame out, before trimming)


def window_slice(n: int, i: int, window: int) -> tuple[int, int]:
    """Half-open index range of ``window`` consecutive items around ``i`` in ``n`` items (shifted at the ends)."""
    window = min(window, n)
    lo = min(max(i - window // 2, 0), n - window)
    return lo, lo + window


def pose_disagreement(
    colmap: Mapping[int, np.ndarray], arkit: Mapping[int, np.ndarray], window: int | None = WINDOW
) -> list[PoseDisagreement]:
    """Disagreement of every COLMAP frame that also has an ARKit pose, in frame order.

    ``window`` is the number of COLMAP frames of the local fit around each frame (the frame itself excluded); ``None``
    compares the poses as they are, without any alignment (for ``aligned_pose``, which is already in the mesh frame).
    """
    frames = sorted(set(colmap) & set(arkit))
    ref = np.array([colmap[f] for f in frames])
    src = np.array([arkit[f] for f in frames])
    if window is None:
        rot, trans = residuals(ref, src, np.eye(3), np.zeros(3))
        return [PoseDisagreement(f, float(r), float(c), 0) for f, r, c in zip(frames, rot, trans, strict=True)]
    return [_frame_disagreement(frames, ref, src, i, window) for i in range(len(frames))]


def _frame_disagreement(frames: list[int], ref: np.ndarray, src: np.ndarray, i: int, window: int) -> PoseDisagreement:
    lo, hi = window_slice(len(frames), i, window)
    others = [j for j in range(lo, hi) if j != i]
    if len(others) < MIN_FIT_FRAMES:
        return PoseDisagreement(frames[i], float("nan"), float("nan"), len(others))
    G, t = robust_offset(ref[others], src[others])
    rot, trans = residuals(ref[i : i + 1], src[i : i + 1], G, t)
    return PoseDisagreement(frames[i], float(rot[0]), float(trans[0]), len(others))


# ---- Flag ---------------------------------------------------------------------------------------------------------


def flag_score(rot_deg: np.ndarray, trans_cm: np.ndarray, rot_ref: float, trans_ref: float) -> np.ndarray:
    """One score per frame: the larger of the two disagreements, each in units of its reference (NaN stays NaN)."""
    return np.maximum(np.asarray(rot_deg) / rot_ref, np.asarray(trans_cm) / trans_ref)


def flagged_frames(rows: Iterable[PoseDisagreement], rot_deg: float, trans_cm: float) -> set[int]:
    """Frames whose rotation or translation disagreement is above the thresholds (NaN is never flagged)."""
    return {r.frame for r in rows if r.rot_deg > rot_deg or r.trans_cm > trans_cm}


# ---- Evaluation helpers -------------------------------------------------------------------------------------------


def _average_ranks(x: np.ndarray) -> np.ndarray:
    """Ranks 1..n of ``x``; tied values share the mean of their ranks."""
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    last = np.cumsum(counts)
    return (last - (counts - 1) / 2.0)[inverse]


def roc_auc(score: np.ndarray, positive: np.ndarray) -> float:
    """Probability that a random positive outscores a random negative (ties count half); NaN if one class is empty.

    Pairs with a NaN score are dropped.
    """
    score, positive = np.asarray(score, dtype=np.float64), np.asarray(positive, dtype=bool)
    ok = np.isfinite(score)
    score, positive = score[ok], positive[ok]
    n_pos, n_neg = int(positive.sum()), int((~positive).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = _average_ranks(score)
    return float((ranks[positive].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


@dataclass(frozen=True)
class PrecisionRecall:
    """Counts and rates of ``score > threshold`` against a label (NaN scores are never flagged)."""

    flagged: int
    true_positive: int
    positives: int

    @property
    def precision(self) -> float:
        return self.true_positive / self.flagged if self.flagged else float("nan")

    @property
    def recall(self) -> float:
        return self.true_positive / self.positives if self.positives else float("nan")


def precision_recall(score: np.ndarray, positive: np.ndarray, threshold: float) -> PrecisionRecall:
    """Flag ``score > threshold`` and compare with the boolean ``positive`` label."""
    score, positive = np.asarray(score, dtype=np.float64), np.asarray(positive, dtype=bool)
    with np.errstate(invalid="ignore"):
        flagged = score > threshold
    return PrecisionRecall(int(flagged.sum()), int((flagged & positive).sum()), int(positive.sum()))


def best_f1_threshold(score: np.ndarray, positive: np.ndarray) -> float:
    """The score threshold (a midpoint between two distinct scores) that maximises F1 for ``score > threshold``."""
    score, positive = np.asarray(score, dtype=np.float64), np.asarray(positive, dtype=bool)
    ok = np.isfinite(score)
    values = np.unique(score[ok])
    candidates = np.concatenate([[values[0] - 1.0], (values[:-1] + values[1:]) / 2])
    best_t, best_f1 = float(candidates[0]), -1.0
    for t in candidates:
        pr = precision_recall(score, positive, float(t))
        denom = pr.flagged + pr.positives
        f1 = 2 * pr.true_positive / denom if denom else 0.0
        if f1 > best_f1:
            best_t, best_f1 = float(t), f1
    return best_t
