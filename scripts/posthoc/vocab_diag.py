"""Diagnostic (post hoc, descriptive): why base in-vocabulary units change between the old and the new runs.

usage: python scripts/posthoc/vocab_diag.py <scene> ...

Reads OUTPUTS/a12/runs (old), POSTHOC/n14/runs (new), POSTHOC/n14/score/<scene>.json, the GT graphs the old run
manifests name and configs/vocabulary_n14.json; writes POSTHOC/n14/diag/<scene>.json. Report section 4.13, notebook 14.

For every scene: base-class lifted detections old against new (detections.npz; the base raw masks are identical, so a
drop is suppression by new-class masks in the cross-class NMS). For every base unit whose class-aware TP verdict
changed: the old (or new) matched prediction, the nearest same-label fused object in the other run (kept or removed by
support), and the nearest new-class prediction to the GT thing.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from paths import POSTHOC, REPO
from vocab_score import ROOT, RUN, n14_path

from scene_graph_c.classes import normalise_label


def load_names() -> tuple[set, set]:
    """Normalised names of the base classes and of the added classes."""
    doc = json.loads((REPO / "configs/vocabulary_n14.json").read_text())
    base = {normalise_label(c["name"]) for c in doc["classes"][:24]}
    new = {normalise_label(c["name"]) for c in doc["classes"][24:]}
    return base, new


def dist(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)))


def fused(rd: Path) -> list[dict]:
    f = json.loads((rd / "fused_objects.json").read_text())
    kept = [dict(o, status="kept") for o in f["objects"]]
    rem = f["removed_by_support"]
    rem = rem if isinstance(rem, list) else list(rem.values())
    return kept + [dict(o, status="removed_by_support") for o in rem if isinstance(o, dict) and "centroid" in o]


def nearest(objs: list[dict], pt, label: str | None = None) -> dict | None:
    c = [o for o in objs if label is None or normalise_label(o["label"]) == label]
    if not c:
        return None
    o = min(c, key=lambda o: dist(o["centroid"], pt))
    return {
        "label": o["label"],
        "d": round(dist(o["centroid"], pt), 3),
        "status": o.get("status"),
        "n_detections": o.get("n_detections"),
        "id": o.get("id"),
    }


def job(scene: str, new_names: set) -> dict:
    rds = {w: ROOT[w] / RUN.format(s=scene) for w in ROOT}
    res = {"scene": scene, "det": {}, "changed": []}
    for w, rd in rds.items():
        z = np.load(rd / "detections.npz")
        res["det"][w] = dict(Counter(normalise_label(x) for x in z["label"]))
    man = json.loads((rds["old"] / "manifest.json").read_text())
    gtp = [i for i in man["inputs"] if i["role"] == "gt_graph"][0]["path"]
    gt = {n["id"]: n for n in json.loads(n14_path(gtp).read_text())["nodes"]}
    fo = {w: fused(rd) for w, rd in rds.items()}
    sc = json.loads((POSTHOC / "n14/score" / f"{scene}.json").read_text())
    for u in sc["units"]:
        if u["cat"] != "base_in_vocab" or u["old"] == u["new"]:
            continue
        had = "old" if u["old"] else "new"
        other = "new" if had == "old" else "old"
        d = rds[had] / "removal" / u["seed"]
        matches = json.loads((d / "matches.json").read_text())["0.25"]["class_aware"]["tp"]
        tp = [t for t in matches if t["removed_id"] == u["thing"]][0]
        go = {n["id"]: n for n in json.loads((d / "g_out.json").read_text())["nodes"]}
        p = go[tp["pred_id"]]
        lab = normalise_label(p["label"])
        g_cent = gt[u["thing"]]["centroid"]
        other_nodes = json.loads((rds[other] / "removal" / u["seed"] / "g_out.json").read_text())["nodes"]
        go_o = [n for n in other_nodes if n["level"] == "thing"]
        new_cls = [n for n in go_o if normalise_label(n["label"]) in new_names]
        res["changed"].append(
            {
                "seed": u["seed"],
                "thing": u["thing"],
                "gt_label": u["label"],
                "tp_in": had,
                "pred": {
                    "label": p["label"],
                    "d_gt": round(dist(p["centroid"], g_cent), 3),
                    "max_side": round(max(p["bbox_3d"]["size"]), 3),
                },
                "same_label_fused_in_tp_run": nearest(fo[had], p["centroid"], lab),
                "same_label_fused_in_other_run": nearest(fo[other], p["centroid"], lab),
                "same_label_pred_in_other_run": nearest([dict(n, status="g_out") for n in go_o], g_cent, lab),
                "nearest_new_class_pred_in_other_run": nearest([dict(n, status="g_out") for n in new_cls], g_cent),
                "base_dets_of_label": [res["det"]["old"].get(lab, 0), res["det"]["new"].get(lab, 0)],
            }
        )
    return res


def main() -> None:
    base_names, new_names = load_names()
    out_dir = POSTHOC / "n14/diag"
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in sys.argv[1:]:
        r = job(s, new_names)
        (out_dir / f"{s}.json").write_text(json.dumps(r))
        bo = sum(v for k, v in r["det"]["old"].items() if k in base_names)
        bn = sum(v for k, v in r["det"]["new"].items() if k in base_names)
        print(s, "base dets", bo, "->", bn, "changed units", len(r["changed"]), flush=True)


if __name__ == "__main__":
    main()
