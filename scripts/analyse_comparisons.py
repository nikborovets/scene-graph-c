"""Notebook 08 statistics from the run files: depth source (H-1, H-2), oracle ceilings, reporting breakdowns.

Reads finished run directories only (``summary.json``, ``removal/<seed>/{removed,matches,score}.json``) plus the
GT id maps and the stored segmentation frames for the frames-visible counts. Writes one JSON file with every number
that notebook 08 and the report quote, and prints the tables. Run inside the container::

    python scripts/analyse_comparisons.py --runs /outputs/runs /outputs/a8/o/runs --out /outputs/a8/comparisons.json

The statistics are the ones pre-declared in ``docs/notebook/08-required-comparisons.md``; nothing here selects.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

from scene_graph_c import segdet

SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
EVALUATION = ("0d2ee665be", "9071e139d9")
SCENES = SELECTION + EVALUATION
SEEDS = ("0", "1", "2")
MODELS = ("sam3", "gdino_sam2")
# config hashes: the frozen operating points and the declared analysis variants (configs/frozen/analysis/)
HASH = {
    ("sam3", "main"): "d6dcbbcf",
    ("sam3", "mesh"): "2e07ed22",
    ("sam3", "poserule"): "07b51c3e",
    ("sam3", "mesh_poserule"): "163dccf7",
    ("sam3", "oracle"): "ea931553",
    ("gdino_sam2", "main"): "3c2bf3a5",
    ("gdino_sam2", "mesh"): "ccc3a1ae",
    ("gdino_sam2", "poserule"): "e65b4ab3",
    ("gdino_sam2", "mesh_poserule"): "e4c60851",
    ("gdino_sam2", "oracle"): "1f9831ee",
}
VIS_BINS = ((0, 0), (1, 2), (3, 5), (6, 10), (11, 25), (26, 50), (51, 10**9))
VIS_MIN_PX = 50
N_BOOT, BOOT_SEED = 10_000, 0


def find_run(roots: list[Path], scene: str, model: str, variant: str) -> Path:
    """The run directory ``<scene>_*_<hash>`` of this model and variant (the first root that has it)."""
    h = HASH[(model, variant)]
    for root in roots:
        hits = sorted(root.glob(f"{scene}_*_{h}"))
        hits = [p for p in hits if (p / "summary.json").is_file()]
        if hits:
            return hits[0]
    raise FileNotFoundError(f"no finished run {scene} {model} {variant} ({h}) under {roots}")


def seed_files(run: Path, seed: str) -> tuple[list[str], dict, dict]:
    d = run / "removal" / seed
    removed = json.loads((d / "removed.json").read_text())["removed_ids"]
    return removed, json.loads((d / "matches.json").read_text()), json.loads((d / "score.json").read_text())


def tp_errors(matches: dict, tau: str, kind: str = "class_aware") -> dict[str, float]:
    return {m["removed_id"]: float(m["distance"]) for m in matches[tau][kind]["tp"]}


# ---------------------------------------------------------------- H-1 / H-2


def paired_recall(runs_a: dict[str, Path], runs_b: dict[str, Path], tau: str = "0.25") -> dict[str, Any]:
    """Recall difference b - a per (scene, seed), its mean, and the declared paired bootstrap interval."""
    diffs, per_pair = [], {}
    for scene in runs_a:
        for seed in SEEDS:
            removed, ma, _ = seed_files(runs_a[scene], seed)
            removed_b, mb, _ = seed_files(runs_b[scene], seed)
            if removed != removed_b:
                raise ValueError(f"{scene} seed {seed}: the two conditions removed different things")
            ta, tb = tp_errors(ma, tau), tp_errors(mb, tau)
            d = np.array([(r in tb) - (r in ta) for r in removed], dtype=float)
            diffs.append(d)
            per_pair[f"{scene}/{seed}"] = {
                "recall_a": float(np.mean([r in ta for r in removed])),
                "recall_b": float(np.mean([r in tb for r in removed])),
                "n_removed": len(removed),
            }
    mean = float(np.mean([d.mean() for d in diffs]))
    rng = np.random.default_rng(BOOT_SEED)
    boots = np.zeros(N_BOOT)
    for d in diffs:
        idx = rng.integers(0, len(d), size=(N_BOOT, len(d)))
        boots += d[idx].mean(axis=1)
    boots /= len(diffs)
    lo, hi = (float(x) for x in np.percentile(boots, [2.5, 97.5]))
    verdict = "refuted" if mean <= 0 else ("supported" if lo > 0 else "inconclusive")
    return {"mean_diff": mean, "ci95": [lo, hi], "verdict_h1": verdict, "per_pair": per_pair}


def paired_centroid(runs_iphone: dict[str, Path], runs_mesh: dict[str, Path]) -> dict[str, Any]:
    """H-2 at tau 0.5: median of paired centroid-error increases (iPhone - rendered) and the recall drop."""
    units, rec_drop = [], []
    for scene in runs_iphone:
        for seed in SEEDS:
            removed, mi, _ = seed_files(runs_iphone[scene], seed)
            _, mm, _ = seed_files(runs_mesh[scene], seed)
            ei, em = tp_errors(mi, "0.5"), tp_errors(mm, "0.5")
            units += [ei[r] - em[r] for r in removed if r in ei and r in em]
            rec_drop.append(100 * (np.mean([r in em for r in removed]) - np.mean([r in ei for r in removed])))
    u = np.array(units)
    drop = float(np.mean(rec_drop))
    if len(u) == 0:
        return {"n_paired": 0, "median_increase_m": None, "ci95_m": None, "recall_drop_points": drop,
                "verdict_h2": "not computable (no thing matched in both)"}  # fmt: skip
    med = float(np.median(u))
    rng = np.random.default_rng(BOOT_SEED)
    boots = np.median(u[rng.integers(0, len(u), size=(N_BOOT, len(u)))], axis=1)
    lo, hi = (float(x) for x in np.percentile(boots, [2.5, 97.5]))
    if med < 0.02 or drop >= 5:
        verdict = "refuted"
    elif lo <= 0:
        verdict = "inconclusive"
    else:
        verdict = "supported"
    return {"n_paired": len(u), "median_increase_m": med, "ci95_m": [lo, hi], "recall_drop_points": drop,
            "verdict_h2": verdict}  # fmt: skip


# ---------------------------------------------------------------- tables from summaries


def metrics(run: Path, tau: str = "0.25", kind: str = "class_aware") -> dict[str, Any]:
    s = json.loads((run / "summary.json").read_text())
    m = s["by_tau"][tau][kind]
    pooled = s["pooled_over_seeds"][tau][kind]
    g = lambda k: (m.get(k) or {}).get("mean")  # noqa: E731
    return {
        "run": run.name,
        "f1": g("f1"), "precision": g("precision"), "recall": g("recall"), "recall_in_vocab": g("recall_in_vocab"),
        "centroid_median": g("centroid_error_median"),
        "anchor_over_removed": g("anchor_type_agnostic_over_removed"),
        "anchor_over_tp": g("anchor_type_agnostic_over_tp"),
        "tp": pooled["tp"], "fp": pooled["fp"], "fn": pooled["fn"],
        "precision_ci95": pooled.get("precision_ci95"), "recall_ci95": pooled.get("recall_ci95"),
        "recall_in_vocab_ci95": pooled.get("recall_in_vocab_ci95"),
        "tp_in_vocab": pooled.get("tp_in_vocab"), "n_removed_in_vocab": pooled.get("n_removed_in_vocab"),
    }  # fmt: skip


def baseline_anchor(run: Path, tau: str = "0.25") -> float | None:
    s = json.loads((run / "summary.json").read_text())
    return s["baseline_anchor_accuracy"][tau]["class_aware"]["anchor_type_agnostic_over_removed"]["mean"]


def per_size(run: Path, tau: str = "0.25") -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for seed in SEEDS:
        _, _, score = seed_files(run, seed)
        for g, v in score["by_tau"][tau]["class_aware"]["per_size"].items():
            o = out.setdefault(g, {"n_removed": 0, "tp": 0})
            o["n_removed"] += v["n_removed"]
            o["tp"] += v["tp"]
    return out


def recall_decomposition(run: Path) -> dict[str, int]:
    s = json.loads((run / "summary.json").read_text())
    return s["failures"]["0.25"]["recall_decomposition"]["groups_over_seeds"]


# ---------------------------------------------------------------- frames visible vs recall


def frames_visible(outputs: Path, scene: str, model: str) -> dict[str, int]:
    """Per GT instance: stored frames of ``model`` in which it covers >= VIS_MIN_PX depth-resolution pixels."""
    with np.load(outputs / "visibility" / f"{scene}_ids_depthres.npz") as z:
        frames, ids = [int(f) for f in z["frames"]], z["ids"]
    stored = set(segdet.stored_frames(segdet.seg_frame_dir(outputs / "seg", model, scene)))
    counts: dict[int, int] = {}
    for i, f in enumerate(frames):
        if f not in stored:
            continue
        vals, n = np.unique(ids[i], return_counts=True)
        for v, c in zip(vals.tolist(), n.tolist(), strict=True):
            if v >= 0 and c >= VIS_MIN_PX:
                counts[v] = counts.get(v, 0) + 1
    return {f"obj_{k}": v for k, v in counts.items()}


def vis_bin(n: int) -> str:
    for lo, hi in VIS_BINS:
        if lo <= n <= hi:
            return f"{lo}" if lo == hi else (f">{lo - 1}" if hi >= 10**9 else f"{lo}-{hi}")
    raise ValueError(n)


def vis_recall(run: Path, vis: dict[str, int]) -> list[dict[str, Any]]:
    rows = []
    for seed in SEEDS:
        removed, matches, _ = seed_files(run, seed)
        tp = tp_errors(matches, "0.25")
        rows += [{"thing": r, "seed": seed, "frames_visible": vis.get(r, 0), "matched": r in tp} for r in removed]
    return rows


def bin_table(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for lo, hi in VIS_BINS:
        key = vis_bin(lo)
        sel = [r for r in rows if lo <= r["frames_visible"] <= hi]
        out[key] = {"n": len(sel), "tp": sum(r["matched"] for r in sel),
                    "recall": (sum(r["matched"] for r in sel) / len(sel)) if sel else None}  # fmt: skip
    return out


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", nargs="+", required=True, help="run roots, searched in order")
    p.add_argument("--outputs", default="/outputs", help="holds visibility/ and seg/")
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)
    roots = [Path(r) for r in args.runs]
    R = {(sc, m, v): find_run(roots, sc, m, v) for sc in SCENES for m in MODELS
         for v in ("main", "mesh", "poserule", "mesh_poserule", "oracle")}  # fmt: skip
    out: dict[str, Any] = {"runs": {f"{sc}/{m}/{v}": str(p) for (sc, m, v), p in R.items()}}

    # A1: depth source
    depth: dict[str, Any] = {}
    for m in MODELS:
        for group, scenes in (("evaluation", EVALUATION), ("selection", SELECTION)):
            for frames, (a, b) in (("all", ("main", "mesh")), ("pose_rule", ("poserule", "mesh_poserule"))):
                ra = {sc: R[(sc, m, a)] for sc in scenes}
                rb = {sc: R[(sc, m, b)] for sc in scenes}
                depth[f"{m}/{group}/{frames}"] = {"h1": paired_recall(ra, rb), "h2": paired_centroid(ra, rb)}
    out["depth"] = depth
    out["depth_table"] = {}
    for sc in SCENES:
        for m in MODELS:
            for v in ("main", "mesh", "poserule", "mesh_poserule"):
                t05 = metrics(R[(sc, m, v)], "0.5")
                out["depth_table"][f"{sc}/{m}/{v}"] = metrics(R[(sc, m, v)]) | {
                    "recall_tau05": t05["recall"],
                    "centroid_median_tau05": t05["centroid_median"],
                }

    # A2: oracle ceilings
    out["ceilings"] = {
        f"{sc}/{m}": {"model": metrics(R[(sc, m, "main")]), "oracle": metrics(R[(sc, m, "oracle")]),
                      "baseline_anchor": baseline_anchor(R[(sc, m, "main")]),
                      "decomposition_model": recall_decomposition(R[(sc, m, "main")]),
                      "decomposition_oracle": recall_decomposition(R[(sc, m, "oracle")])}
        for sc in SCENES for m in MODELS
    }  # fmt: skip

    # A3: breakdowns of the main runs
    out["by_tau"] = {
        f"{sc}/{m}/{tau}/{kind}": metrics(R[(sc, m, "main")], tau, kind)
        for sc in SCENES for m in MODELS for tau in ("0.1", "0.25", "0.5") for kind in ("class_aware", "class_agnostic")
    }  # fmt: skip
    out["per_size"] = {f"{sc}/{m}": per_size(R[(sc, m, "main")]) for sc in SCENES for m in MODELS}
    vis_rows: dict[str, list] = {}
    for m in MODELS:
        for sc in SCENES:
            vis_rows[f"{sc}/{m}"] = vis_recall(R[(sc, m, "main")], frames_visible(Path(args.outputs), sc, m))
    out["vis_rows"] = vis_rows
    out["vis_recall"] = {k: bin_table(v) for k, v in vis_rows.items()}
    for m in MODELS:
        out["vis_recall"][f"all/{m}"] = bin_table([r for sc in SCENES for r in vis_rows[f"{sc}/{m}"]])
        for group, scenes in (("selection", SELECTION), ("evaluation", EVALUATION)):
            out["vis_recall"][f"{group}/{m}"] = bin_table([r for sc in scenes for r in vis_rows[f"{sc}/{m}"]])
    Path(args.out).write_text(json.dumps(out, indent=1))

    for k, v in depth.items():
        h1, h2 = v["h1"], v["h2"]
        lo, hi = h1["ci95"]
        print(f"{k:34s} H-1 diff {h1['mean_diff']:+.3f} [{lo:+.3f}, {hi:+.3f}] {h1['verdict_h1']}")
        print(f"{'':34s} H-2 n {h2['n_paired']} median {h2['median_increase_m']} CI {h2['ci95_m']}")
        print(f"{'':34s}     recall drop {h2['recall_drop_points']:+.1f} points: {h2['verdict_h2']}")
    print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
