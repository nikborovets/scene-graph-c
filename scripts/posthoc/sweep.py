"""Precision-recall sweep of the stored-detection thresholds for one (scene, model); post hoc, CPU only.

Builds detections from the stored masks at each min_score of the grid, fuses them with k = 1, applies the frozen
k filter, computes support ratios, then applies each min_support of the grid; association, insertion (dummy parents)
and the scorer run per seed, as in the what-ifs of audit_lib.py. The frozen setting is compared with the stored frozen
TP/FP/FN of every seed (output key ``frozen_reproduced``). False-positive nodes are stored with class and centroid,
for the room-precision matching against the adjudicated verdicts (sweep_table.py).

usage: python sweep.py <scene> <model: sam3 | gdino_sam2>      (all jobs: sweep_run.py)
reads: OUTPUTS run folders (see audit_lib.find_run), the segmentation and GT files their manifests name,
       DATA/data/<scene>, REPO/configs/held_out_b3.json
writes: POSTHOC/n15/out/<scene>_<model>.json
serves: report section 4.12, notebook 15
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import dataclasses  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

from audit_lib import (  # noqa: E402
    BLOCK,
    GT_CLASS_MAP,
    Parent,
    Stopwatch,
    associate,
    compute_stored_detections,
    config_from_dict,
    find_run,
    fuse_detections,
    insert,
    sample_removal,
    score,
    segdet,
    sparse_depth_and_poses,
    support_ratio,
    thing_ids_from_graph,
)
from paths import POSTHOC, recorded  # noqa: E402

from scene_graph_c.pipeline import match_report  # noqa: E402

OUT_DIR = POSTHOC / "n15/out"
TAU = 0.25
GRID = {
    "sam3": {
        "frozen": (0.7, 0.8),
        "points": [(s, 0.8) for s in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]
        + [(0.7, m) for m in (0.0, 0.4, 0.5, 0.6, 0.7, 0.9)]
        + [(0.6, 0.7), (0.5, 0.6), (0.4, 0.5)],
    },
    "gdino_sam2": {
        "frozen": (0.4, 0.2),
        "points": [(s, 0.2) for s in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6)]
        + [(0.4, m) for m in (0.0, 0.1, 0.3, 0.4, 0.5)]
        + [(0.3, 0.1), (0.25, 0.1)],
    },
}


def evaluate(gt, cfg, objects):
    """Class-aware TAU counts and the false-positive nodes per benchmark seed for ``objects``."""
    res = {}
    b = cfg.benchmark
    for seed in b.seeds:
        g_prime, removed = sample_removal(gt, b.fraction, seed)
        assoc = associate(objects, g_prime, cfg.gate, cfg.synonyms, GT_CLASS_MAP)
        rest = [objects[i] for i in assoc.unmatched]
        g_out = insert(g_prime, rest, [Parent(None, None, "none")] * len(rest), assoc.matches, objects)
        sc = score(
            gt,
            removed,
            g_prime,
            g_out,
            size_edges=b.size_edges,
            taus=b.taus,
            gate_g=cfg.score_gate,
            label_map=cfg.synonyms,
            gt_class_map=GT_CLASS_MAP,
            in_vocab_labels=frozenset(GT_CLASS_MAP),
        )
        m = sc["by_tau"][f"{TAU:g}"]["class_aware"]
        rep = match_report(gt, removed, g_prime, g_out, TAU, True, cfg.score_gate, cfg.synonyms, GT_CLASS_MAP)
        assert (len(rep["tp"]), len(rep["fp"]), len(rep["fn"])) == (m["tp"], m["fp"], m["fn"])
        nodes = {n["id"]: n for n in g_out["nodes"]}
        fps = [
            {
                "id": f["pred_id"],
                "label": nodes[f["pred_id"]]["label"],
                "centroid": nodes[f["pred_id"]]["centroid"],
                "max_side": max(nodes[f["pred_id"]]["bbox_3d"]["size"]),
                "type": f["type"],
            }
            for f in rep["fp"]
        ]
        res[str(seed)] = {"tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "n_removed": len(removed), "fps": fps}
    return res


def job(scene: str, model: str) -> dict:
    """Every grid point of ``model`` on ``scene``."""
    run = find_run(scene, model)
    man = json.loads((run / "manifest.json").read_text())
    cfg = config_from_dict(man["config"])
    gt = json.loads(recorded({i["role"]: i["path"] for i in man["inputs"]}["gt_graph"]).read_text())
    seg_dir = recorded(man["segmentation"]["dir"])
    grid = GRID[model]
    assert (cfg.segdet.min_score, cfg.support.min_support) == grid["frozen"], (cfg.segdet, cfg.support)
    stored = sorted(segdet.stored_frames(seg_dir))
    depth, poses, K = sparse_depth_and_poses(scene, stored, cfg)
    frames_used = sorted(depth)
    params = cfg.support.params()
    thing_ids = thing_ids_from_graph(gt)
    k = cfg.fusion.k
    out = {"scene": scene, "model": model, "run": run.name, "block": BLOCK[scene], "k": k, "points": {}}
    for s in sorted({p[0] for p in grid["points"]}):
        c2 = dataclasses.replace(cfg, segdet=dataclasses.replace(cfg.segdet, min_score=s))
        dd, _, _ = compute_stored_detections(frames_used, seg_dir, {}, thing_ids, depth, K, poses, c2, Stopwatch())
        dd = [dataclasses.replace(d, source_index=i) for i, d in enumerate(dd)]
        objs = [o for o in fuse_detections(dd, dataclasses.replace(cfg.fusion, k=1)) if len(o.frames) >= k]
        entries = [support_ratio(o, frames_used, poses, K, depth, params) for o in objs]
        for ms in sorted({p[1] for p in grid["points"] if p[0] == s}):
            # as pipeline.apply_support: min_support 0 is off; otherwise n_detected >= k and ratio >= min_support
            sel = objs if ms <= 0 else [o for o, e in zip(objs, entries, strict=False) if e[1] >= k and e[0] >= ms]
            kept = [dataclasses.replace(o, id=i) for i, o in enumerate(sel)]
            out["points"][f"{s}|{ms}"] = {
                "min_score": s,
                "min_support": ms,
                "n_objects": len(kept),
                "seeds": evaluate(gt, cfg, kept),
            }
    fz = out["points"]["{}|{}".format(*grid["frozen"])]["seeds"]
    check = {}
    for seed in ("0", "1", "2"):
        sc = json.loads((run / "removal" / seed / "score.json").read_text())["by_tau"]["0.25"]["class_aware"]
        check[seed] = (fz[seed]["tp"], fz[seed]["fp"], fz[seed]["fn"]) == (sc["tp"], sc["fp"], sc["fn"])
    out["frozen_reproduced"] = check
    return out


def main() -> None:
    scene, model = sys.argv[1], sys.argv[2]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    r = job(scene, model)
    r["seconds"] = round(time.time() - t0, 1)
    (OUT_DIR / f"{scene}_{model}.json").write_text(json.dumps(r))
    print(scene, model, r["frozen_reproduced"], r["seconds"], flush=True)


if __name__ == "__main__":
    main()
