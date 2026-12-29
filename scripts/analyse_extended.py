"""Notebook 11 statistics (part B2): the extended held-out set, and recall by frames visible and by size.

Reads finished run directories of the frozen operating points on the two evaluation scenes and on the five extended
held-out scenes, the GT graphs (thing sizes) and the GT id maps with the stored segmentation frames (frames visible).
Writes one JSON file with every number notebook 11 quotes and prints the tables. Run inside the container::

    python scripts/analyse_extended.py --runs /outputs/runs /outputs/a11/runs --out /outputs/a11/extended.json

The statistics are the ones pre-declared in ``docs/notebook/11-extended-held-out.md``; nothing here selects.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyse_comparisons as ac  # noqa: E402

from scene_graph_c.benchmark import SIZE_GROUPS, size_group  # noqa: E402
from scene_graph_c.pipeline import EXTENDED_EVALUATION_SCENES, wilson_interval  # noqa: E402

EXTENDED = EXTENDED_EVALUATION_SCENES
TAU = "0.25"
BENCHMARK = Path(__file__).resolve().parents[1] / "configs" / "benchmark.json"


def scene_rows(run: Path) -> dict[str, Any]:
    """Seed-mean and pooled scores of one run, class-aware and class-agnostic, and anchor accuracy over removed."""
    aware, agn = ac.metrics(run, TAU, "class_aware"), ac.metrics(run, TAU, "class_agnostic")
    s = json.loads((run / "summary.json").read_text())

    def pooled_scores(mode: str) -> dict[str, Any]:
        pc = s["pooled_over_seeds"][TAU][mode]
        tp, fp, fn = pc["tp"], pc["fp"], pc["fn"]
        return {"tp": tp, "fp": fp, "fn": fn, "recall": pc["recall"], "precision": pc["precision"],
                "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}  # fmt: skip

    return {"run": run.name, "class_aware": aware,
            "class_agnostic": {k: agn[k] for k in ("recall", "precision", "f1", "tp", "fp", "fn")},
            "pooled": {"class_aware": pooled_scores("class_aware"), "class_agnostic": pooled_scores("class_agnostic")},
            "n_things": json.loads((run / "removal" / "0" / "removed.json").read_text())["n_things_gt"],
            "n_removed_units": sum(len(ac.seed_files(run, sd)[0]) for sd in ac.SEEDS)}  # fmt: skip


def pooled(runs: list[Path]) -> dict[str, Any]:
    tp = fp = fn = 0
    dec: dict[str, int] = {}
    for run in runs:
        for seed in ac.SEEDS:
            c = ac.seed_files(run, seed)[2]["by_tau"][TAU]["class_aware"]
            tp, fp, fn = tp + c["tp"], fp + c["fp"], fn + c["fn"]
        for k, v in ac.recall_decomposition(run).items():
            dec[k] = dec.get(k, 0) + int(v)
    r, p = tp / (tp + fn), (tp / (tp + fp) if tp + fp else None)
    return {"tp": tp, "fp": fp, "fn": fn, "recall": r, "precision": p, "f1": 2 * p * r / (p + r) if p and r else 0.0,
            "recall_ci95": wilson_interval(tp, tp + fn), "precision_ci95": wilson_interval(tp, tp + fp),
            "recall_decomposition": dec}  # fmt: skip


def unit_rows(outputs: Path, scene: str, model: str, run: Path, edges: tuple[float, float]) -> list[dict[str, Any]]:
    """One row per removed (seed, thing): frames visible, size group, matched."""
    vis = ac.frames_visible(outputs, scene, model)
    graph = json.loads((outputs / "gt_graphs" / f"{scene}.json").read_text())
    vol = {n["id"]: float(np.prod(n["bbox_3d"]["size"])) if n.get("bbox_3d") else 0.0 for n in graph["nodes"]}
    rows = ac.vis_recall(run, vis)
    for r in rows:
        r["scene"] = scene
        r["size"] = size_group(vol[r["thing"]], edges)
    scorer = ac.per_size(run, TAU)  # the sizes the scorer used must equal the ones read here
    for g in SIZE_GROUPS:
        mine = [r for r in rows if r["size"] == g]
        got = (len(mine), sum(r["matched"] for r in mine))
        want = (scorer.get(g, {}).get("n_removed", 0), scorer.get(g, {}).get("tp", 0))
        if got != want:
            raise ValueError(f"{run.name} size group {g}: {got} here, {want} in score.json")
    return rows


def cluster_ci(rows: list[dict[str, Any]], seed: int = ac.BOOT_SEED) -> list[float] | None:
    """95 % interval of recall over ``rows`` by a bootstrap over things (a thing's seeds resampled together)."""
    if not rows:
        return None
    keys = sorted({(r["scene"], r["thing"]) for r in rows})
    idx = {k: i for i, k in enumerate(keys)}
    n, tp = np.zeros(len(keys)), np.zeros(len(keys))
    for r in rows:
        i = idx[(r["scene"], r["thing"])]
        n[i] += 1
        tp[i] += r["matched"]
    rng = np.random.default_rng(seed)
    draw = rng.integers(0, len(keys), size=(ac.N_BOOT, len(keys)))
    rec = tp[draw].sum(axis=1) / n[draw].sum(axis=1)
    return [float(x) for x in np.percentile(rec, [2.5, 97.5])]


def group_table(rows: list[dict[str, Any]], key: str, groups: list[tuple[str, Any]]) -> dict[str, Any]:
    out = {}
    for name, test in groups:
        sel = [r for r in rows if test(r[key])]
        tp = sum(r["matched"] for r in sel)
        out[name] = {"n_units": len(sel), "n_things": len({(r["scene"], r["thing"]) for r in sel}), "tp": tp,
                     "recall": tp / len(sel) if sel else None, "ci95": cluster_ci(sel)}  # fmt: skip
    return out


def _in_range(lo: int, hi: int) -> Callable[[Any], bool]:
    return lambda v: lo <= v <= hi


def _equals(g: str) -> Callable[[Any], bool]:
    return lambda v: v == g


VIS_GROUPS = [(ac.vis_bin(lo), _in_range(lo, hi)) for lo, hi in ac.VIS_BINS]
VIS_COARSE = [("<=5", _in_range(0, 5)), ("6-25", _in_range(6, 25)), (">25", _in_range(26, 10**9))]
SIZE = [(g, _equals(g)) for g in SIZE_GROUPS]
ALL = [("all", _in_range(0, 10**9))]


def breakdowns(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "frames_visible": group_table(rows, "frames_visible", VIS_GROUPS),
        "frames_visible_coarse": group_table(rows, "frames_visible", VIS_COARSE),
        "size": group_table(rows, "size", SIZE),
        "all": group_table(rows, "frames_visible", ALL),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", nargs="+", required=True, help="roots holding the frozen runs (evaluation and extended)")
    p.add_argument("--outputs", default="/outputs")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    roots, outputs = [Path(x) for x in a.runs], Path(a.outputs)
    edges = tuple(json.loads(BENCHMARK.read_text())["size_edges"])
    res: dict[str, Any] = {"size_edges": edges, "models": {}}
    for model in ac.MODELS:
        runs = {s: ac.find_run(roots, s, model, "main") for s in (*ac.EVALUATION, *EXTENDED)}
        rows = {s: unit_rows(outputs, s, model, runs[s], edges) for s in runs}
        ext_rows = [r for s in EXTENDED for r in rows[s]]
        all_rows = ext_rows + [r for s in ac.EVALUATION for r in rows[s]]
        res["models"][model] = {
            "per_scene": {s: scene_rows(runs[s]) for s in runs},
            "extended_pooled": pooled([runs[s] for s in EXTENDED]),
            "evaluation_pooled": pooled([runs[s] for s in ac.EVALUATION]),
            "extended_breakdowns": breakdowns(ext_rows),
            "held_out_breakdowns": breakdowns(all_rows),
        }
        print(model, json.dumps(res["models"][model], default=str)[:3000], flush=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
