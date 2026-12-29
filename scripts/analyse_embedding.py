"""Notebook 09: the embedding term in association (E1 selection grid, E2 evaluation runs, H-4). Read-only on runs.

    docker/run.sh 0 python scripts/analyse_embedding.py --grids /outputs/a9/runs \\
        --runs /outputs/runs /outputs/a8/o/runs /outputs/a9/runs --out /outputs/a9/embedding.json \\
        --e2-hash sam3 3297d592 --e2-hash gdino_sam2 f97007e4

Everything reported is pre-declared in docs/notebook/09-embedding-association.md:

* E1: the D-6 three-scene pick (``select_cells.select``) over the grid files ``<scene>_grid_e1_<model>.json``, with
  P, R and duplicate FPs per cell; if the pick is the baseline, the best cell with the term on (same rule restricted
  to those cells) is the one run in E2 ("not selected").
* E2 vs the frozen main runs, per scene and pooled: F1, P, R, in-vocabulary R, duplicate FPs and anchor accuracy at
  tau 0.25 (class-aware), and H-4.
* The decisions the term changed (``associations.json`` "embedding"), each with its outcome in the scores; the
  cosines of all allowed pairs split by whether object and node are the same GT instance (diagnostic ids only).
* Bounds: removed things lost in association in the main runs; class-aware FPs within the gate of a remaining node of
  another class (what a class-relaxed embedding match could at most absorb; not run).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyse_comparisons import EVALUATION, HASH, MODELS, SEEDS, SELECTION, metrics, seed_files  # noqa: E402
from select_cells import select  # noqa: E402

TAU, KIND = "0.25", "class_aware"
ASSOC_LOSSES = ("association_absorbed_by_remaining", "association_wrong_class", "association_centroid_off",
                "association_other")  # fmt: skip
H4_MIN_DUPLICATES = 4


def e1(grids_root: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for model in MODELS:
        grids = [json.loads((grids_root / f"{s}_grid_e1_{model}.json").read_text()) for s in SELECTION]
        res = select(grids)
        on = [
            i for i, c in enumerate(res["cells"]) if c["settings"] != {"embedding.weight": 0, "embedding.min_cos": -1}
        ]
        best_on = select([{**g, "rows": [g["rows"][i] for i in on]} for g in grids])["pick"]
        best_on = res["cells"][on[best_on["index"]]]
        for c in res["cells"]:
            c["per_scene"] = [
                {k: g["rows"][c["index"]][k] for k in ("precision", "recall", "tp", "fp", "fn", "fp_duplicate")}
                | {"run": Path(g["rows"][c["index"]]["run_dir"]).name}
                for g in grids
            ]
        res["picked_is_baseline"] = res["pick"]["index"] == 0
        res["run_in_e2"] = res["pick"] if not res["picked_is_baseline"] else best_on
        out[model] = res
    return out


def find(roots: list[Path], scene: str, model: str, h: str) -> Path:
    for root in roots:
        hits = [p for p in sorted(root.glob(f"{scene}_{model}_iphone_{h}")) if (p / "summary.json").is_file()]
        if hits:
            return hits[0]
    raise FileNotFoundError(f"{scene} {model} {h}")


def pooled(run: Path) -> dict[str, int]:
    c: Counter = Counter()
    for seed in SEEDS:
        _, _, score = seed_files(run, seed)
        a = score["by_tau"][TAU][KIND]
        c.update({"tp": a["tp"], "fp": a["fp"], "fn": a["fn"], "dup": a["fp_breakdown"]["duplicate"],
                  "tp_in_vocab": a["tp_in_vocab"], "n_in_vocab": a["n_removed_in_vocab"],
                  "n_removed": score["n_removed"]})  # fmt: skip
    return dict(c)


def assoc_losses(run: Path) -> int:
    n = 0
    for seed in SEEDS:
        f = json.loads((run / "removal" / seed / "failures.json").read_text())
        counts = f["by_tau"][TAU]["recall_decomposition"]["counts"]
        n += sum(counts.get(k, 0) for k in ASSOC_LOSSES)
    return n


def outcomes(main: Path, var: Path) -> dict[str, Any]:
    """Per seed: the decisions the term changed and what became of the objects in the scores of both runs."""
    fused = {o["id"]: o for o in json.loads((var / "fused_objects.json").read_text())["objects"]}
    rows, cos_same, cos_other, cos_none = [], [], [], 0
    stats_sum: Counter = Counter()
    for seed in SEEDS:
        d_var, d_main = var / "removal" / seed, main / "removal" / seed
        a_var = json.loads((d_var / "associations.json").read_text())
        a_main = json.loads((d_main / "associations.json").read_text())
        emb = a_var["embedding"]
        stats_sum.update({k: emb[k] for k in ("n_pairs_allowed", "n_pairs_allowed_embedded", "n_pairs_vetoed")})
        m_var = json.loads((d_var / "matches.json").read_text())[TAU][KIND]
        m_main = json.loads((d_main / "matches.json").read_text())[TAU][KIND]

        def fate(m: dict, a: dict, obj: int) -> str:
            node = a["inserted_as"].get(str(obj))
            if node is None:
                return f"matched {a['object_to_node'][str(obj)]}"
            tp = next((t["removed_id"] for t in m["tp"] if t["pred_id"] == node), None)
            if tp:
                return f"TP {tp}"
            fp = next((f for f in m["fp"] if f["pred_id"] == node), None)
            return f"FP {fp['type']}" + (f" of {fp['of']}" if fp and fp.get("of") else "") if fp else "?"

        for kind in ("matched_now_inserted", "inserted_now_matched", "node_changed"):
            for obj in emb[kind]:
                rows.append({"seed": seed, "change": kind, "object": obj, "label": fused[obj]["label"],
                             "main": fate(m_main, a_main, obj), "variant": fate(m_var, a_var, obj)})  # fmt: skip
        for obj, node, cos, _dist, _veto in emb["allowed_pairs"]:
            if cos is None:
                cos_none += 1
                continue
            inst = Counter(fused[obj]["instance_ids"]).most_common(1)
            same = bool(inst) and f"obj_{inst[0][0]}" == node
            (cos_same if same else cos_other).append(cos)

    def q(v: list[float]) -> dict[str, Any]:
        if not v:
            return {"n": 0}
        a = np.asarray(v)
        return {"n": len(v), "min": float(a.min()), "p10": float(np.percentile(a, 10)),
                "median": float(np.median(a)), "max": float(a.max())}  # fmt: skip

    return {"changes": rows, "pairs": dict(stats_sum), "cos_same_instance": q(cos_same),
            "cos_other_instance": q(cos_other), "pairs_without_embedding": cos_none}  # fmt: skip


def wrong_class_fps_near_nodes(run: Path, gate: float, outputs: Path) -> int:
    """Class-aware FPs at tau 0.25 whose inserted node lies within ``gate`` of a remaining G' thing of another class."""
    from scene_graph_c.association import class_of
    from scene_graph_c.classes import gt_class, load_gt_class_map

    _, cmap = load_gt_class_map()
    n = 0
    for seed in SEEDS:
        d = run / "removal" / seed
        g_out = json.loads((d / "g_out.json").read_text())
        g_prime = json.loads((d / "g_prime.json").read_text())
        rest = [x for x in g_prime["nodes"] if x["level"] == "thing"]
        by_id = {x["id"]: x for x in g_out["nodes"]}
        for fp in json.loads((d / "matches.json").read_text())[TAU][KIND]["fp"]:
            node = by_id[fp["pred_id"]]
            c, cls = np.asarray(node["centroid"]), class_of(node["label"])
            for r in rest:
                if gt_class(r["label"], cmap) != cls and np.linalg.norm(np.asarray(r["centroid"]) - c) <= gate:
                    n += 1
                    break
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grids", type=Path, required=True)
    p.add_argument("--runs", type=Path, nargs="+", required=True)
    p.add_argument("--outputs", type=Path, default=Path("/outputs"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--e2-hash", nargs=2, action="append", metavar=("MODEL", "HASH"), default=[],
                   help="config hash of the E2 variant run of a model (without it: no E2 entries, no H-4)")  # fmt: skip
    args = p.parse_args(argv)
    res: dict[str, Any] = {"e1": e1(args.grids)}
    e2_hash = dict(args.e2_hash)
    res["e2"] = {}
    for model in MODELS:
        main_hash = HASH[(model, "main")]
        h = e2_hash.get(model)
        gate = 0.25 if model == "sam3" else 0.15
        per: dict[str, Any] = {}
        for scene in SELECTION + EVALUATION:
            main_run = find(args.runs, scene, model, main_hash)
            entry: dict[str, Any] = {
                "main": metrics(main_run) | pooled(main_run),
                "main_association_losses": assoc_losses(main_run),
                "main_wrong_class_fps_near_other_class_node": wrong_class_fps_near_nodes(main_run, gate, args.outputs),
            }
            if h and scene in EVALUATION:
                var_run = find(args.runs, scene, model, h)
                entry["variant"] = metrics(var_run) | pooled(var_run)
                entry["variant_association_losses"] = assoc_losses(var_run)
                entry["outcomes"] = outcomes(main_run, var_run)
            per[scene] = entry
        if h:
            tot = {k: {f: sum(per[s][k][f] for s in EVALUATION) for f in ("tp", "fp", "dup", "n_removed")}
                   for k in ("main", "variant")}  # fmt: skip
            dm, dv = tot["main"]["dup"], tot["variant"]["dup"]
            rm, rv = tot["main"]["tp"] / tot["main"]["n_removed"], tot["variant"]["tp"] / tot["variant"]["n_removed"]
            testable = dm >= H4_MIN_DUPLICATES
            supported = testable and dv <= 0.75 * dm and rv >= rm
            per["evaluation_pooled"] = tot | {
                "h4": "not testable on these scenes (duplicates)" if not testable
                else ("supported" if supported else "refuted"),
                "recall_main": rm, "recall_variant": rv,
            }  # fmt: skip
        res["e2"][model] = {"variant_hash": h, "scenes": per}
    args.out.write_text(json.dumps(res, indent=1))
    print(json.dumps({m: {"pick": res["e1"][m]["pick"]["settings"], "e2": res["e1"][m]["run_in_e2"]["settings"]}
                      for m in MODELS}))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
