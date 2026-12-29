"""Tables of the side experiment with bigger objects (outside the task). Reads run directories only; writes JSON.

Per scene and pooled: recall, precision, F1 and Wilson intervals of the large-object runs, of the frozen small-object
runs and of the half-frame control; recall by number of frames a thing is visible in; per-class recall of large things.

Usage: python side_table.py <out.json>   (the stored file is SGC_POSTHOC/a13/large_side/analysis/side_results.json)
Reads: SGC_POSTHOC/a13/large_side/a14/root (large-object runs, masks, GT graphs; the builder of these is not in this
repo), SGC_POSTHOC/a13/large_side/half_small/root/runs (side_half_frames.py), and SGC_OUTPUTS/a9, a12 (frozen
small-object runs, masks, GT graphs, visibility).
Writes: <out.json>.
Serves: report section 4.11 (side experiment: bigger objects), notebook 13.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from paths import OUTPUTS, POSTHOC

SEL = ["cc5237fd77", "acd95847c5", "f9f95681fd"]
CONF = ["bde1e479ad", "21d970d8de", "c4c04e6d6c"]
EXTRA = ["ac48a9b736"]
SCENES = SEL + CONF + EXTRA
LARGE = POSTHOC / "a13/large_side/a14/root"
HALFROOT = POSTHOC / "a13/large_side/half_small/root"
SMALL_RUN = {s: OUTPUTS / ("a9" if s in SEL else "a12") / "runs" / f"{s}_sam3_iphone_d6dcbbcf" for s in SCENES}
HALF_RUN = {s: HALFROOT / "runs" / f"{s}_sam3_iphone_d6dcbbcf" for s in SCENES}
LARGE_RUN = {s: LARGE / "runs" / f"{s}_sam3_iphone_d6dcbbcf" for s in SCENES}
SMALL_VIS = {s: OUTPUTS / ("a9" if s in SEL else "a12") / "visibility" / f"{s}_ids_depthres.npz" for s in SCENES}
SMALL_SEG = {s: OUTPUTS / ("a9" if s in SEL else "a12") / "seg/sam3" / s for s in SCENES}
LARGE_SEG = {s: LARGE / "seg/sam3" / s for s in SCENES}
LARGE_GT = {s: LARGE / "gt_graphs" / f"{s}.json" for s in SCENES}
SMALL_GT = {s: OUTPUTS / ("a9" if s in SEL else "a12") / "gt_graphs" / f"{s}.json" for s in SCENES}
MIN_PX = 50
GROUPS = [("<=5", 0, 5), ("6-25", 6, 25), (">25", 26, 10**9)]


def wilson(k, n, z=1.959964):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5 / d
    return [max(0.0, c - h), min(1.0, c + h)]


def prf(tp, fp, fn):
    r = tp / (tp + fn) if tp + fn else None
    p = tp / (tp + fp) if tp + fp else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "recall": r,
        "recall_ci": wilson(tp, tp + fn),
        "precision": p,
        "precision_ci": wilson(tp, tp + fp),
        "f1_pooled": f1,
    }


def summary(run):
    s = json.loads((run / "summary.json").read_text())
    ca = s["pooled_over_seeds"]["0.25"]["class_aware"]
    bt = s["by_tau"]["0.25"]["class_aware"]
    out = prf(ca["tp"], ca["fp"], ca["fn"])
    out["f1_seed_mean"] = bt["f1"]["mean"]
    out["n_removed_per_seed"] = s["n_removed"]
    out["failures"] = s["failures"]["0.25"]["recall_decomposition"]["groups_over_seeds"]
    out["fp_origin"] = s["failures"]["0.25"]["fp_origin_total_over_seeds"]
    out["fp_scorer"] = s["failures"]["0.25"]["fp_scorer_total_over_seeds"]
    return out


def frames_visible(ids_npz, stored=None):
    with np.load(ids_npz) as z:
        frames, ids = [int(f) for f in z["frames"]], z["ids"]
    counts = {}
    for i, f in enumerate(frames):
        if stored is not None and f not in stored:
            continue
        vals, n = np.unique(ids[i], return_counts=True)
        for v, c in zip(vals.tolist(), n.tolist(), strict=False):
            if v >= 0 and c >= MIN_PX:
                counts[f"obj_{v}"] = counts.get(f"obj_{v}", 0) + 1
    return counts


def stored_set(seg_dir, every=1):
    fr = sorted(int(p.stem.split("_")[1]) for p in Path(seg_dir).glob("frame_*.npz") if p.stem.split("_")[1].isdigit())
    return set(fr[::every])


def unit_rows(run, vis_all, vis_stored, labels):
    rows = []
    for seed in (0, 1, 2):
        rem = json.loads((run / f"removal/{seed}/removed.json").read_text())["removed_ids"]
        m = json.loads((run / f"removal/{seed}/matches.json").read_text())["0.25"]["class_aware"]
        tp = {t["removed_id"] for t in m["tp"]}
        for r in rem:
            rows.append(
                {
                    "seed": seed,
                    "thing": r,
                    "label": labels.get(r),
                    "matched": r in tp,
                    "fv_all": vis_all.get(r, 0),
                    "fv_stored": vis_stored.get(r, 0),
                }
            )
    return rows


def group_table(rows, key):
    out = {}
    for name, lo, hi in GROUPS:
        sel = [r for r in rows if lo <= r[key] <= hi]
        k = sum(r["matched"] for r in sel)
        out[name] = {"n": len(sel), "tp": k, "recall": k / len(sel) if sel else None, "ci": wilson(k, len(sel))}
    return out


def labels_of(gt):
    g = json.loads(Path(gt).read_text())
    return {n["id"]: n["label"] for n in g["nodes"] if n["level"] == "thing"}


def main() -> None:
    out = sys.argv[1]
    res = {"scenes": {}}
    all_rows = {"large": [], "small": [], "half": []}
    for s in SCENES:
        e = {}
        lab_l, lab_s = labels_of(LARGE_GT[s]), labels_of(SMALL_GT[s])
        e["n_things_large"], e["n_things_small"] = len(lab_l), len(lab_s)
        e["large"] = summary(LARGE_RUN[s])
        e["small"] = summary(SMALL_RUN[s])
        e["small_n_stored"] = len(stored_set(SMALL_SEG[s]))
        e["large_n_stored"] = len(stored_set(LARGE_SEG[s]))
        e["large_frames_are_every2nd_of_small"] = (
            stored_set(LARGE_SEG[s]) <= set(sorted(stored_set(SMALL_SEG[s])))
            and sorted(stored_set(LARGE_SEG[s])) == sorted(stored_set(SMALL_SEG[s]))[::2]
        )
        vis_all_l = frames_visible(SMALL_VIS[s])  # ids map is per scene; ids are GT instance ids, same for both graphs
        rows_l = unit_rows(LARGE_RUN[s], vis_all_l, frames_visible(SMALL_VIS[s], stored_set(LARGE_SEG[s])), lab_l)
        rows_s = unit_rows(SMALL_RUN[s], vis_all_l, frames_visible(SMALL_VIS[s], stored_set(SMALL_SEG[s])), lab_s)
        for r in rows_l:
            r["scene"] = s
        for r in rows_s:
            r["scene"] = s
        all_rows["large"] += rows_l
        all_rows["small"] += rows_s
        e["large_groups_allframes"] = group_table(rows_l, "fv_all")
        e["small_groups_allframes"] = group_table(rows_s, "fv_all")
        if (HALF_RUN[s] / "summary.json").exists():
            e["half"] = summary(HALF_RUN[s])
            rows_h = unit_rows(HALF_RUN[s], vis_all_l, frames_visible(SMALL_VIS[s], stored_set(SMALL_SEG[s], 2)), lab_s)
            for r in rows_h:
                r["scene"] = s
            all_rows["half"] += rows_h
        res["scenes"][s] = e

    def pooled(kind, scenes):
        k = {"large": "large", "small": "small", "half": "half"}[kind]
        tp = sum(res["scenes"][s][k]["tp"] for s in scenes if k in res["scenes"][s])
        fp = sum(res["scenes"][s][k]["fp"] for s in scenes if k in res["scenes"][s])
        fn = sum(res["scenes"][s][k]["fn"] for s in scenes if k in res["scenes"][s])
        return prf(tp, fp, fn)

    res["pooled"] = {}
    for name, sc in (("declared6", SEL + CONF), ("all7", SCENES), ("selection3", SEL), ("confirmation3", CONF)):
        res["pooled"][name] = {k: pooled(k, sc) for k in ("large", "small", "half")}
        for k in ("large", "small", "half"):
            fl = {}
            for s in sc:
                if k in res["scenes"][s]:
                    for a, b in res["scenes"][s][k]["failures"].items():
                        fl[a] = fl.get(a, 0) + b
            res["pooled"][name][k]["failures"] = fl

    def sub(kind, scenes):
        return [r for r in all_rows[kind] if r["scene"] in scenes]

    res["groups"] = {}
    for name, sc in (("declared6", SEL + CONF), ("all7", SCENES)):
        res["groups"][name] = {}
        for k in ("large", "small", "half"):
            rows = sub(k, sc)
            res["groups"][name][k] = {
                "allframes": group_table(rows, "fv_all"),
                "own_stored_frames": group_table(rows, "fv_stored"),
            }
    # per class recall, large things
    pc = {}
    for r in sub("large", SCENES):
        d = pc.setdefault(r["label"], {"n": 0, "tp": 0})
        d["n"] += 1
        d["tp"] += r["matched"]
    res["large_per_class_all7"] = pc
    res["units"] = {k: v for k, v in all_rows.items()}
    Path(out).write_text(json.dumps(res, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
