"""Score the runs with the base vocabulary (old) against the runs with the 56-class vocabulary (new) on the same units.

usage: python scripts/posthoc/vocab_score.py <scene> ...

Reads OUTPUTS/a12/runs (old), POSTHOC/n14/runs (new), the GT graphs the run manifests name,
OUTPUTS/seg/sam3_n14new/<scene>/manifest.json, configs/vocabulary.json (base class map, through the package) and
configs/vocabulary_n14.json; writes POSTHOC/n14/score/<scene>.json. Report section 4.13, notebook 14.

Run it from this repository, not from the variant copy: configs/vocabulary.json must be the base vocabulary. For every
scene and seed: removed ids equal in both runs; each run re-scored with its own GT class map must reproduce its
score.json; per-unit class-aware TP at tau 0.25 from matches.json; FPs with label and size; fix 1 (notebook 13: drop
inserted thing nodes with bbox max side >= 0.5 m, rescore).
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from paths import OUTPUTS, POSTHOC, REPO, recorded

from scene_graph_c.benchmark import score
from scene_graph_c.classes import build_gt_class_map, load_gt_class_map, normalise_label
from scene_graph_c.pipeline import config_from_dict, match_report

TAU = "0.25"
CUT = 0.5
RUN = "{s}_sam3_iphone_d6dcbbcf"
ROOT = {"old": OUTPUTS / "a12/runs", "new": POSTHOC / "n14/runs"}


def n14_path(path: str) -> Path:
    """A path from a run manifest: what lies under /outputs/n14/ is in POSTHOC, the rest is as ``recorded`` says."""
    p = Path(path)
    return POSTHOC / p.relative_to("/outputs") if p.is_relative_to("/outputs/n14") else recorded(p)


def load_classes() -> tuple[dict, dict, set]:
    """(base GT class map, 56-class GT class map, normalised names of the added classes)."""
    _, base = load_gt_class_map()
    doc = json.loads((REPO / "configs/vocabulary_n14.json").read_text())
    new_classes = {normalise_label(c["name"]) for c in doc["classes"][24:]}
    return base, build_gt_class_map(doc), new_classes


def drop_big(g_out: dict, g_prime: dict) -> tuple[dict, set]:
    prime = {n["id"] for n in g_prime["nodes"]}
    drop = {
        n["id"]
        for n in g_out["nodes"]
        if n["id"] not in prime and n["level"] == "thing" and max(n["bbox_3d"]["size"]) >= CUT
    }
    g = copy.deepcopy(g_out)
    g["nodes"] = [n for n in g["nodes"] if n["id"] not in drop]
    g["edges"] = [e for e in g["edges"] if e["source"] not in drop and e["target"] not in drop]
    return g, drop


def job(scene: str, classes: tuple[dict, dict, set]) -> dict:
    base, n14, new_classes = classes
    maps = {"old": base, "new": n14}
    res = {"scene": scene, "runs": {}, "units": [], "checks": {}}
    gt = None
    for which in ("old", "new"):
        rd = ROOT[which] / RUN.format(s=scene)
        man = json.loads((rd / "manifest.json").read_text())
        cfg = man["config"]
        assert man.get("gt_class_map_applied"), rd
        gtp = [i for i in man["inputs"] if i["role"] == "gt_graph"][0]
        g = json.loads(n14_path(gtp["path"]).read_text())
        if gt is None:
            gt = g
        else:
            res["checks"]["gt_graph_equal"] = g == gt
        cmap = maps[which]
        b = cfg["benchmark"]
        c = config_from_dict(cfg)
        args = dict(
            size_edges=tuple(b["size_edges"]),
            taus=tuple(b["taus"]),
            gate_g=c.score_gate,
            label_map=c.synonyms,
            gt_class_map=cmap,
            in_vocab_labels=frozenset(cmap),
        )
        r = {"run": str(rd), "revision": man.get("revision"), "seeds": {}}
        for seed in b["seeds"]:
            d = rd / "removal" / str(seed)
            gp = json.loads((d / "g_prime.json").read_text())
            go = json.loads((d / "g_out.json").read_text())
            rem = json.loads((d / "removed.json").read_text())["removed_ids"]
            stored = json.loads((d / "score.json").read_text())
            sc0 = score(gt, rem, gp, go, **args)
            go2, drop = drop_big(go, gp)
            sc1 = score(gt, rem, gp, go2, **args)
            m0 = json.loads((d / "matches.json").read_text())[TAU]["class_aware"]
            m1 = match_report(gt, rem, gp, go2, float(TAU), True, c.score_gate, c.synonyms, cmap)
            nodes = {n["id"]: n for n in go["nodes"]}
            fps = [
                {
                    "id": f["pred_id"],
                    "label": nodes[f["pred_id"]]["label"],
                    "max_side": max(nodes[f["pred_id"]]["bbox_3d"]["size"]),
                    "new_class": normalise_label(nodes[f["pred_id"]]["label"]) in new_classes,
                    "type": f["type"],
                }
                for f in m0["fp"]
            ]
            a0, a1 = sc0["by_tau"][TAU]["class_aware"], sc1["by_tau"][TAU]["class_aware"]
            r["seeds"][str(seed)] = {
                "exact": sc0 == stored,
                "removed": rem,
                "tp_ids": sorted(t["removed_id"] for t in m0["tp"]),
                "tp_ids_fix1": sorted(t["removed_id"] for t in m1["tp"]),
                "counts": {"tp": a0["tp"], "fp": a0["fp"], "fn": a0["fn"]},
                "counts_fix1": {"tp": a1["tp"], "fp": a1["fp"], "fn": a1["fn"]},
                "n_dropped_fix1": len(drop),
                "fps": fps,
                "fps_fix1_new_class": sum(
                    1
                    for f in m1["fp"]
                    if normalise_label(next(n["label"] for n in go2["nodes"] if n["id"] == f["pred_id"])) in new_classes
                ),
            }
            assert (len(m0["tp"]), len(m0["fp"]), len(m0["fn"])) == (a0["tp"], a0["fp"], a0["fn"])
            assert (len(m1["tp"]), len(m1["fp"]), len(m1["fn"])) == (a1["tp"], a1["fp"], a1["fn"])
        res["runs"][which] = r
    things = {n["id"]: n for n in gt["nodes"]}
    for seed in res["runs"]["old"]["seeds"]:
        o, n = res["runs"]["old"]["seeds"][seed], res["runs"]["new"]["seeds"][seed]
        res["checks"][f"removed_equal_{seed}"] = o["removed"] == n["removed"]
        for t in o["removed"]:
            lab = normalise_label(things[t]["label"])
            cat = "base_in_vocab" if lab in base else ("newly_in_vocab" if lab in n14 else "oov_both")
            res["units"].append(
                {
                    "seed": seed,
                    "thing": t,
                    "label": lab,
                    "cat": cat,
                    "n14_class": n14.get(lab),
                    "old": t in o["tp_ids"],
                    "new": t in n["tp_ids"],
                    "old_fix1": t in o["tp_ids_fix1"],
                    "new_fix1": t in n["tp_ids_fix1"],
                }
            )
    res["checks"]["exact_old"] = all(s["exact"] for s in res["runs"]["old"]["seeds"].values())
    res["checks"]["exact_new"] = all(s["exact"] for s in res["runs"]["new"]["seeds"].values())
    for which in ("old", "new"):
        for s in res["runs"][which]["seeds"].values():
            del s["removed"]
    seg = json.loads((OUTPUTS / "seg/sam3_n14new" / scene / "manifest.json").read_text())
    res["gpu"] = {
        "gpu_seconds_total": seg.get("gpu_seconds_total"),
        "n_frames": len(seg.get("frames", [])),
        "mean_seconds_per_frame_excluding_first": seg.get("mean_seconds_per_frame_excluding_first"),
    }
    return res


def main() -> None:
    classes = load_classes()
    out_dir = POSTHOC / "n14/score"
    out_dir.mkdir(parents=True, exist_ok=True)
    for scene in sys.argv[1:]:
        r = job(scene, classes)
        (out_dir / f"{scene}.json").write_text(json.dumps(r))
        print(scene, r["checks"], flush=True)


if __name__ == "__main__":
    main()
