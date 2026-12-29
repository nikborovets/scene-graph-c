"""GT-free per-frame pose flag (COLMAP against raw ARKit poses), see scene_graph_c.pose_flags, and its evaluation.

``inspect`` prints what ``iphone/pose_intrinsic_imu.json`` holds and how ``aligned_pose`` relates to the raw ``pose``
and to the COLMAP poses (the leakage question).

``compute`` writes ``<out>/<scene>.csv`` (frame, rot_deg, trans_cm, n_fit for the windowed fit of the raw poses;
aligned_rot_deg, aligned_trans_cm for ``aligned_pose`` compared directly).

``evaluate`` reads those and P1's GT-side outputs (``/outputs/pose_quality/<scene>.csv`` and ``<scene>_refit.csv``) and
prints ROC AUC, and precision / recall at a threshold set on the development scene only (best F1 there), for two labels:
the GT-side rule (depth_med_cm > RULE_DEPTH_CM) and the PnP pseudo-ground-truth (big pose error among usable refits).
The flag itself never reads the mesh, the annotations or the P1 outputs.

    just server-run 0 sh -c "python /repo/scripts/pose_flags.py inspect --scenes cc5237fd77 acd95847c5"
    just server-run 0 sh -c "python /repo/scripts/pose_flags.py compute --scenes cc5237fd77 0d2ee665be"
    just server-run 0 sh -c "python /repo/scripts/pose_flags.py evaluate --scenes cc5237fd77 0d2ee665be"
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pose_quality as pq_script  # noqa: E402  (P1's thresholds and refit reader)

from scene_graph_c import pose_flags as pf  # noqa: E402
from scene_graph_c import pose_quality as pq  # noqa: E402
from scene_graph_c.scannetpp import load_colmap, scene_paths  # noqa: E402

DEV_SCENE = "cc5237fd77"
SCENES = ("cc5237fd77", "0d2ee665be", "9071e139d9", "acd95847c5", "f9f95681fd")
DATA_ROOT = "/data/data"
OUT_DIR = "/outputs/pose_flags"
GT_DIR = "/outputs/pose_quality"
CSV_COLUMNS = ("frame", "rot_deg", "trans_cm", "n_fit", "aligned_rot_deg", "aligned_trans_cm")
# Flag score = max(rot / SCORE_ROT_DEG, trans / SCORE_TRANS_CM): 1.0 is a "big" pose error of P1's PnP check.
SCORE_ROT_DEG = pq_script.BIG_ROT_DEG
SCORE_TRANS_CM = pq_script.BIG_TRANS_CM
WINDOWS = (30, 60, 120)
FIXED_THRESHOLDS = (1.0, 2.0)  # extra thresholds shown next to the dev one
CLUSTER_GAP_FRAMES = 30  # flagged frames closer than this many video frames form one cluster


def imu_path(scene: str) -> Path:
    return scene_paths(DATA_ROOT, scene).root / "iphone" / "pose_intrinsic_imu.json"


def load_scene_poses(scene: str) -> tuple[dict[int, np.ndarray], dict[int, np.ndarray], dict[int, np.ndarray]]:
    """COLMAP, raw ARKit and aligned ARKit poses of a scene, each {frame index: T_cam2world}."""
    _, poses = load_colmap(scene_paths(DATA_ROOT, scene).colmap)
    return (
        pf.colmap_by_index(poses),
        pf.load_arkit_poses(imu_path(scene), pf.RAW_KEY),
        pf.load_arkit_poses(imu_path(scene), pf.ALIGNED_KEY),
    )


# ---- inspect ------------------------------------------------------------------------------------------------------


def alignment_rotation_spread(raw: dict[int, np.ndarray], aligned: dict[int, np.ndarray]) -> np.ndarray:
    """Angle (deg) between each frame's implied alignment ``R_aligned @ R_raw^T`` and the median-frame one."""
    frames = sorted(set(raw) & set(aligned))
    G = np.array([aligned[f][:3, :3] @ raw[f][:3, :3].T for f in frames])
    ref = pf.chordal_mean_rotation(G)
    return np.array([pf.rotation_angle_deg(ref.T @ g) for g in G])


def cmd_inspect(args: argparse.Namespace) -> None:
    import json

    for scene in args.scenes:
        colmap, raw, aligned = load_scene_poses(scene)
        entry = next(iter(json.loads(imu_path(scene).read_text()).values()))
        print(f"{scene}: keys of one frame {sorted(entry)}; frames in the json {len(raw)}, in COLMAP {len(colmap)}")
        frames = sorted(set(colmap) & set(raw))
        ref = np.array([colmap[f] for f in frames])
        direct = pf.residuals(ref, np.array([aligned[f] for f in frames]), np.eye(3), np.zeros(3))
        G, t = pf.fit_offset(ref, np.array([raw[f] for f in frames]))
        fit = pf.residuals(ref, np.array([raw[f] for f in frames]), G, t)
        spread = alignment_rotation_spread(raw, aligned)
        print(f"  aligned_pose vs COLMAP, no fit:       rot {_pct(direct[0])} deg, trans {_pct(direct[1])} cm")
        print(f"  raw pose vs COLMAP, one global fit:   rot {_pct(fit[0])} deg, trans {_pct(fit[1])} cm")
        print(f"  aligned_pose vs raw pose: implied alignment rotation varies by {_pct(spread)} deg over the video")


def _pct(x: np.ndarray) -> str:
    p = pq.percentiles(x)
    return f"p50 {p['p50']:.2f} p90 {p['p90']:.2f} max {p['max']:.2f}"


# ---- compute ------------------------------------------------------------------------------------------------------


def cmd_compute(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for scene in args.scenes:
        colmap, raw, aligned = load_scene_poses(scene)
        windowed = pf.pose_disagreement(colmap, raw, args.window)
        direct = pf.pose_disagreement(colmap, aligned, None)
        with (out / f"{scene}.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(CSV_COLUMNS)
            for a, b in zip(windowed, direct, strict=True):
                w.writerow(
                    [a.frame, f"{a.rot_deg:.4f}", f"{a.trans_cm:.3f}", a.n_fit, f"{b.rot_deg:.4f}", f"{b.trans_cm:.3f}"]
                )
        print(f"{scene}: {len(windowed)} frames -> {out / f'{scene}.csv'}", flush=True)


# ---- evaluate -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SceneData:
    """Per frame of one scene: flag scores of every variant and the two GT-side labels (NaN score: no verdict)."""

    scene: str
    frames: np.ndarray
    scores: dict[str, np.ndarray]
    rule_bad: np.ndarray  # P1's rule: depth_med_cm > RULE_DEPTH_CM
    pnp_usable: np.ndarray
    pnp_wrong: np.ndarray  # usable refit that differs from COLMAP by >= BIG_ROT_DEG or >= BIG_TRANS_CM


def variant_scores(colmap: dict, raw: dict, aligned: dict) -> dict[str, dict[int, tuple[float, float]]]:
    """{variant: {frame: (rot_deg, trans_cm)}} for the windowed raw fits, one global fit, and aligned_pose as it is."""
    variants = {f"raw, window {w}": pf.pose_disagreement(colmap, raw, w) for w in WINDOWS}
    variants["raw, global fit"] = pf.pose_disagreement(colmap, raw, len(colmap))
    variants["aligned_pose, no fit"] = pf.pose_disagreement(colmap, aligned, None)
    return {k: {r.frame: (r.rot_deg, r.trans_cm) for r in rows} for k, rows in variants.items()}


def component_scores(rot: np.ndarray, trans: np.ndarray) -> dict[str, np.ndarray]:
    """Scores of the combined flag and of each component alone, all in units of the "big" error."""
    return {
        "": pf.flag_score(rot, trans, SCORE_ROT_DEG, SCORE_TRANS_CM),
        ", rotation only": np.asarray(rot) / SCORE_ROT_DEG,
        ", translation only": np.asarray(trans) / SCORE_TRANS_CM,
    }


def load_scene_data(scene: str) -> SceneData:
    colmap, raw, aligned = load_scene_poses(scene)
    rows = pq.read_frames_csv(Path(GT_DIR) / f"{scene}.csv")
    refit = pq_script.read_refit_csv(Path(GT_DIR) / f"{scene}_refit.csv")
    frames = np.array([r.frame for r in rows])
    scores = {}
    for name, by_frame in variant_scores(colmap, raw, aligned).items():
        rot = np.array([by_frame.get(f, (np.nan, np.nan))[0] for f in frames])
        trans = np.array([by_frame.get(f, (np.nan, np.nan))[1] for f in frames])
        for suffix, score in component_scores(rot, trans).items():
            if suffix == "" or name == f"raw, window {pf.WINDOW}":
                scores[name + suffix] = score
    main = f"raw, window {pf.WINDOW}"
    scores[main + ", scene-normalised"] = scores[main] / np.nanmedian(scores[main])
    fit = [refit[int(f)] for f in frames]
    usable = np.array([x["n_inliers"] >= pq_script.MIN_INLIERS for x in fit])
    big = np.array([x["rot_deg"] >= pq_script.BIG_ROT_DEG or x["trans_cm"] >= pq_script.BIG_TRANS_CM for x in fit])
    rule = np.array([r.depth_med_cm > pq_script.RULE_DEPTH_CM for r in rows])
    return SceneData(scene, frames, scores, rule, usable, usable & big)


def _auc_lines(data: list[SceneData], variant: str) -> list[str]:
    lines = []
    for d in data:
        s = d.scores[variant]
        known = np.isfinite(s)
        auc_rule = pf.roc_auc(s, d.rule_bad)
        auc_pnp = pf.roc_auc(s[d.pnp_usable], d.pnp_wrong[d.pnp_usable])
        lines.append(
            f"    {d.scene}: AUC vs rule {auc_rule:.3f} ({int(d.rule_bad.sum())} bad of {len(s)}); "
            f"AUC vs PnP-wrong {auc_pnp:.3f} ({int(d.pnp_wrong.sum())} of {int(d.pnp_usable.sum())} usable); "
            f"no verdict {int((~known).sum())}"
        )
    return lines


def _pr_text(pr: pf.PrecisionRecall) -> str:
    hits = f"{pr.true_positive}/{pr.positives}"
    return f"flagged {pr.flagged:4d}  precision {pr.precision:.2f}  recall {pr.recall:.2f} ({hits})"


def _label_pairs(variant: str) -> dict[str, Callable[[SceneData], tuple[np.ndarray, np.ndarray]]]:
    """Per label: picks (scores, boolean labels) of a scene; the PnP label only counts frames with a verdict."""
    return {
        "rule": lambda d: (d.scores[variant], d.rule_bad),
        "pnp": lambda d: (d.scores[variant][d.pnp_usable], d.pnp_wrong[d.pnp_usable]),
    }


def _threshold_lines(data: list[SceneData], variant: str, dev: SceneData) -> list[str]:
    """Threshold from the dev scene (best F1, per label), then precision / recall on every scene."""
    lines = []
    for label, pick in _label_pairs(variant).items():
        t = pf.best_f1_threshold(*pick(dev))
        lines.append(
            f"    label {label}: dev threshold {t:.2f} (score 1.0 = {SCORE_ROT_DEG:g} deg or {SCORE_TRANS_CM:g} cm)"
        )
        lines += [f"      {d.scene}: {_pr_text(pf.precision_recall(*pick(d), t))}" for d in data]
    return lines


def _flag_lines(data: list[SceneData], variant: str, threshold: float) -> list[str]:
    """Over all frames of each scene: how many are flagged, what the PnP check says about them, where they are."""
    lines = []
    for d in data:
        s = d.scores[variant]
        flagged = np.nan_to_num(s, nan=0.0) > threshold
        v = pq.verification(flagged, d.pnp_usable, d.pnp_wrong)
        clusters = pq.bad_clusters(list(d.frames), list(flagged), CLUSTER_GAP_FRAMES)
        text = ", ".join(f"{a}-{b} ({n})" for a, b, n in clusters)
        lines.append(
            f"      {d.scene}: flagged {v.flagged} of {len(s)} ({100 * v.flagged / len(s):.1f} %): PnP confirms "
            f"{v.confirmed}, refutes {v.refuted}, unverified {v.unverified}; clusters {text or 'none'}"
        )
    return lines


def cmd_evaluate(args: argparse.Namespace) -> None:
    data = [load_scene_data(s) for s in args.scenes]
    dev = next(d for d in data if d.scene == args.dev)
    for variant in data[0].scores:
        print(f"[{variant}]")
        print("\n".join(_auc_lines(data, variant)))
        if variant in args.threshold_variants:
            print("\n".join(_threshold_lines(data, variant, dev)))
            t = pf.best_f1_threshold(*_label_pairs(variant)["pnp"](dev))
            for threshold in (t, *FIXED_THRESHOLDS):
                print(f"    flags at score > {threshold:.2f}:")
                print("\n".join(_flag_lines(data, variant, threshold)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, func in (("inspect", cmd_inspect), ("compute", cmd_compute), ("evaluate", cmd_evaluate)):
        s = sub.add_parser(name)
        s.set_defaults(func=func)
        s.add_argument("--scenes", nargs="+", default=list(SCENES))
        if name == "compute":
            s.add_argument("--out", default=OUT_DIR)
            s.add_argument("--window", type=int, default=pf.WINDOW)
        if name == "evaluate":
            s.add_argument("--dev", default=DEV_SCENE)
            s.add_argument(
                "--threshold-variants",
                nargs="+",
                default=[f"raw, window {pf.WINDOW}", f"raw, window {pf.WINDOW}, scene-normalised"],
            )
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
