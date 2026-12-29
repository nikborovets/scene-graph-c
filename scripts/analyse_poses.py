"""Notebook 10 statistics (part B1): ARKit ``aligned_pose`` against COLMAP poses, paired per removed thing.

Reads finished run directories (the frozen main runs and the ``pose_source = arkit_aligned`` variants), the pose
comparison of ``outputs/pose_flags/<scene>.csv`` and the GT-side depth residuals of ``outputs/pose_quality``
(``<scene>.csv`` for COLMAP, ``<scene>_arkit.csv`` for ARKit). Writes one JSON file with every number notebook 10
quotes and prints the tables. Run inside the container::

    python scripts/analyse_poses.py --runs /outputs/runs /outputs/a8/o/runs --arkit-runs /outputs/a10/runs \\
        --out /outputs/a10/poses.json

The statistics are the ones pre-declared in ``docs/notebook/10-arkit-poses.md``; nothing here selects.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyse_comparisons as ac  # noqa: E402
import pose_quality as pq_script  # noqa: E402

from scene_graph_c import segdet  # noqa: E402

ARKIT_HASH = {"sam3": "f59bf989", "gdino_sam2": "7b945720"}
SETS = {"selection": ac.SELECTION, "evaluation": ac.EVALUATION}
EXACT_ROT_DEG, EXACT_TRANS_CM = 0.01, 0.1
TAU = "0.25"


def arkit_run(roots: list[Path], scene: str, model: str) -> Path:
    for root in roots:
        hits = [
            p for p in sorted(root.glob(f"{scene}_{model}_*_{ARKIT_HASH[model]}")) if (p / "summary.json").is_file()
        ]
        if hits:
            return hits[0]
    raise FileNotFoundError(f"no ARKit run for {scene} {model}")


def check_pairing(main: Path, arkit: Path) -> None:
    """Same frames, every frame with an ARKit pose, and configs equal apart from ``pose_source``."""
    mm, ma = (json.loads((r / "manifest.json").read_text()) for r in (main, arkit))
    sm, sa = _find(mm, "n_frames_used"), _find(ma, "n_frames_used")
    if sm != sa or _find(ma, "n_poses_used_source") != _find(ma, "n_colmap_poses"):
        raise ValueError(f"{arkit.name}: frames differ from {main.name}")
    cm, ca = dict(_find(mm, "config")), dict(_find(ma, "config"))
    ca.pop("pose_source", None)
    if cm != ca:
        raise ValueError(f"{arkit.name}: config differs from {main.name} beyond pose_source")


def _find(d: Any, key: str) -> Any:
    if isinstance(d, dict):
        if key in d:
            return d[key]
        for v in d.values():
            x = _find(v, key)
            if x is not None:
                return x
    return None


def pooled_scores(runs: dict[str, Path]) -> dict[str, Any]:
    """TP / FP / FN, recall, precision, F1 and anchor accuracy over removed things, pooled over scenes and seeds."""
    tp = fp = fn = 0
    anchor_ok = n_removed = 0
    for run in runs.values():
        for seed in ac.SEEDS:
            removed, _, score = ac.seed_files(run, seed)
            c = score["by_tau"][TAU]["class_aware"]
            tp, fp, fn = tp + c["tp"], fp + c["fp"], fn + c["fn"]
            a = c["anchor_accuracy"]["type_agnostic_over_removed"]
            anchor_ok += round((a or 0.0) * len(removed))
            n_removed += len(removed)
    r = tp / (tp + fn) if tp + fn else None
    p = tp / (tp + fp) if tp + fp else None
    f1 = 2 * p * r / (p + r) if p and r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "recall": r, "precision": p, "f1": f1,
            "anchor_over_removed": anchor_ok / n_removed if n_removed else None, "n_removed": n_removed}  # fmt: skip


def pose_difference(outputs: Path, scene: str) -> dict[str, Any]:
    with (outputs / "pose_flags" / f"{scene}.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    rot = np.array([float(r["aligned_rot_deg"]) for r in rows])
    tr = np.array([float(r["aligned_trans_cm"]) for r in rows])
    ok = np.isfinite(rot) & np.isfinite(tr)
    rot, tr = rot[ok], tr[ok]
    q = lambda x: {"median": float(np.median(x)), "p90": float(np.percentile(x, 90)), "max": float(x.max())}  # noqa: E731
    return {"n_frames": int(ok.sum()), "rot_deg": q(rot), "trans_cm": q(tr),
            "n_exact": int(((rot < EXACT_ROT_DEG) & (tr < EXACT_TRANS_CM)).sum())}  # fmt: skip


def depth_residuals(outputs: Path, scene: str) -> tuple[dict[int, float], dict[int, float]]:
    def read(name: str) -> dict[int, float]:
        with (outputs / "pose_quality" / name).open() as fh:
            return {int(r["frame"]): float(r["depth_med_cm"]) for r in csv.DictReader(fh)}

    return read(f"{scene}.csv"), read(f"{scene}_arkit.csv")


def bad_frame_stats(colmap: dict[int, float], arkit: dict[int, float], bad: set[int]) -> dict[str, Any]:
    rule = pq_script.RULE_DEPTH_CM
    if bad - set(arkit):
        raise ValueError(f"{len(bad - set(arkit))} D-33 frames have no ARKit depth residual")
    on = sorted(f for f in bad if f in arkit)
    off = sorted(f for f in colmap if f not in bad and f in arkit and np.isfinite(colmap[f]))
    med = lambda xs: float(np.nanmedian(xs)) if len(xs) else None  # noqa: E731
    return {
        "n_bad": len(on),
        "median_depth_cm_colmap": med([colmap[f] for f in on]),
        "median_depth_cm_arkit": med([arkit[f] for f in on]),
        "n_bad_fixed_by_arkit": sum(arkit[f] <= rule for f in on),
        "n_other": len(off),
        "n_other_broken_by_arkit": sum(colmap[f] <= rule < arkit[f] for f in off),
        "median_depth_cm_other_colmap": med([colmap[f] for f in off]),
        "median_depth_cm_other_arkit": med([arkit[f] for f in off]),
    }


def pnp_wrong_frames(outputs: Path, scene: str) -> set[int]:
    path = outputs / "pose_quality" / f"{scene}_refit.csv"
    if not path.exists():
        return set()
    refit = pq_script.read_refit_csv(path)
    return {f for f, x in refit.items() if x["n_inliers"] >= pq_script.MIN_INLIERS
            and (x["rot_deg"] >= pq_script.BIG_ROT_DEG or x["trans_cm"] >= pq_script.BIG_TRANS_CM)}  # fmt: skip


def things_on_frames(outputs: Path, scene: str, model: str, frames: set[int]) -> set[str]:
    """Things covering >= VIS_MIN_PX depth-resolution px in at least one stored frame of ``frames``."""
    with np.load(outputs / "visibility" / f"{scene}_ids_depthres.npz") as z:
        fr, ids = [int(f) for f in z["frames"]], z["ids"]
    stored = set(segdet.stored_frames(segdet.seg_frame_dir(outputs / "seg", model, scene)))
    out: set[int] = set()
    for i, f in enumerate(fr):
        if f in frames and f in stored:
            vals, n = np.unique(ids[i], return_counts=True)
            out |= {int(v) for v, c in zip(vals, n, strict=True) if v >= 0 and c >= ac.VIS_MIN_PX}
    return {f"obj_{v}" for v in out}


def unit_flips(main: dict[str, Path], arkit: dict[str, Path], group: dict[str, set[str]]) -> dict[str, Any]:
    """Paired outcomes of removed (seed, thing) units, split by membership in ``group[scene]``."""
    out = {g: {"n": 0, "tp_colmap": 0, "tp_arkit": 0, "lost": 0, "gained": 0} for g in ("on_bad_frames", "other")}
    for scene in main:
        for seed in ac.SEEDS:
            removed, mm, _ = ac.seed_files(main[scene], seed)
            removed_b, ma, _ = ac.seed_files(arkit[scene], seed)
            if removed != removed_b:
                raise ValueError(f"{scene} seed {seed}: different removals")
            tm, ta = ac.tp_errors(mm, TAU), ac.tp_errors(ma, TAU)
            for r in removed:
                o = out["on_bad_frames" if r in group[scene] else "other"]
                o["n"] += 1
                o["tp_colmap"] += r in tm
                o["tp_arkit"] += r in ta
                o["lost"] += (r in tm) and (r not in ta)
                o["gained"] += (r in ta) and (r not in tm)
    for o in out.values():
        o["recall_diff"] = (o["tp_arkit"] - o["tp_colmap"]) / o["n"] if o["n"] else None
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", nargs="+", required=True, help="roots holding the frozen main runs")
    p.add_argument("--arkit-runs", nargs="+", required=True)
    p.add_argument("--outputs", default="/outputs")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    roots, aroots, outputs = [Path(x) for x in a.runs], [Path(x) for x in a.arkit_runs], Path(a.outputs)
    res: dict[str, Any] = {"poses": {}, "bad_frames": {}, "models": {}}
    bad: dict[str, set[int]] = {}
    for scene in ac.SCENES:
        res["poses"][scene] = pose_difference(outputs, scene)
        cm, ak = depth_residuals(outputs, scene)
        bad[scene] = {f for f, d in cm.items() if d > pq_script.RULE_DEPTH_CM}
        res["bad_frames"][scene] = {"d33_rule": bad_frame_stats(cm, ak, bad[scene])}
        pnp = pnp_wrong_frames(outputs, scene)
        if scene == "cc5237fd77" and pnp:
            res["bad_frames"][scene]["pnp_wrong"] = bad_frame_stats(cm, ak, pnp)
        print(scene, json.dumps(res["poses"][scene]), json.dumps(res["bad_frames"][scene]), flush=True)
    for model in ac.MODELS:
        res["models"][model] = {}
        for set_name, scenes in SETS.items():
            main_runs = {s: ac.find_run(roots, s, model, "main") for s in scenes}
            ark_runs = {s: arkit_run(aroots, s, model) for s in scenes}
            for s in scenes:
                check_pairing(main_runs[s], ark_runs[s])
            group = {s: things_on_frames(outputs, s, model, bad[s]) for s in scenes}
            paired = ac.paired_recall(main_runs, ark_runs, TAU)
            cent = ac.paired_centroid(ark_runs, main_runs)  # (ARKit - COLMAP) at tau 0.5
            res["models"][model][set_name] = {
                "colmap": pooled_scores(main_runs),
                "arkit": pooled_scores(ark_runs),
                "per_scene": {
                    s: {"colmap": pooled_scores({s: main_runs[s]}), "arkit": pooled_scores({s: ark_runs[s]})}
                    for s in scenes
                },  # fmt: skip
                "paired_recall": {
                    "mean_diff": paired["mean_diff"],
                    "ci95": paired["ci95"],
                    "reading": "hurts"
                    if paired["ci95"][1] < 0
                    else ("helps" if paired["ci95"][0] > 0 else "no detectable difference"),
                },  # fmt: skip
                "centroid_tau05": {
                    "n_paired": cent["n_paired"],
                    "median_diff_m": cent["median_increase_m"],
                    "ci95_m": cent["ci95_m"],
                },  # fmt: skip
                "units_by_bad_frames": unit_flips(main_runs, ark_runs, group),
                "runs": {s: [main_runs[s].name, ark_runs[s].name] for s in scenes},
            }
            print(model, set_name, json.dumps(res["models"][model][set_name], default=str)[:1500], flush=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
