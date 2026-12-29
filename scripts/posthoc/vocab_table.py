"""Build the table of notebook 14 (unrounded; counts first), the content of docs/tables/n14_vocab.json.

usage: python scripts/posthoc/vocab_table.py [out.json]   (default: POSTHOC/n14/n14_vocab.json)

Reads POSTHOC/n14/result_12.json (vocab_aggregate.py with --resamples 200000), POSTHOC/n14/score/, POSTHOC/n14/diag/,
POSTHOC/n14/verify_b/mech_<scene>.json (vocab_nms_check.py) and configs/vocabulary_n14.json. Report section 4.13,
notebook 14.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter
from pathlib import Path

from paths import POSTHOC, REPO


def recomputed(block):
    out = {}
    for k, v in block.items():
        if isinstance(v, dict) and "units" in v:
            v = dict(
                v,
                recall_old=v["tp_old"] / v["units"],
                recall_new=v["tp_new"] / v["units"],
                diff=(v["tp_new"] - v["tp_old"]) / v["units"],
            )
        out[k] = v
    out["precision_old"] = block["tp_old"] / (block["tp_old"] + block["fp_old"])
    out["precision_new"] = block["tp_new"] / (block["tp_new"] + block["fp_new"])
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path, nargs="?", default=POSTHOC / "n14/n14_vocab.json")
    args = parser.parse_args()
    n14 = POSTHOC / "n14"
    agg = json.loads((n14 / "result_12.json").read_text())
    vocab = json.loads((REPO / "configs/vocabulary_n14.json").read_text())
    base = [c["name"] for c in vocab["classes"][:24]]
    new = [c["name"] for c in vocab["classes"][24:]]
    norm = {"headphones": "headphone"}
    base_n = {norm.get(b, b) for b in base}
    det_o, det_n, per_scene_base = Counter(), Counter(), {}
    changed = []
    for f in sorted(glob.glob(str(n14 / "diag/*.json"))):  # noqa: PTH207
        d = json.loads(Path(f).read_text())
        det_o.update(d["det"]["old"])
        det_n.update(d["det"]["new"])
        per_scene_base[d["scene"]] = [sum(v for k, v in d["det"][w].items() if k in base_n) for w in ("old", "new")]
        for c in d["changed"]:
            other = c["same_label_fused_in_other_run"]
            mech = (
                "own_object_crosses_support"
                if other and other["status"] == "removed_by_support" and other["d"] < 0.05
                else "neighbour_removed_by_support_then_association"
                if other and other["status"] == "kept" and other["d"] < 0.05
                else "other"
            )
            changed.append(
                {
                    "scene": d["scene"],
                    "seed": c["seed"],
                    "thing": c["thing"],
                    "gt_label": c["gt_label"],
                    "tp_in": c["tp_in"],
                    "pred_label": c["pred"]["label"],
                    "mechanism": mech,
                    "n_detections_tp_run": c["same_label_fused_in_tp_run"]["n_detections"],
                    "n_detections_other_run": other["n_detections"] if other else None,
                }
            )
    units_by_label = Counter()
    for f in glob.glob(str(n14 / "score/*.json")):  # noqa: PTH207
        for u in json.loads(Path(f).read_text())["units"]:
            if u["cat"] == "oov_both":
                units_by_label[u["label"]] += 1
    mtot, msup = Counter(), Counter()
    for f in sorted(glob.glob(str(n14 / "verify_b/mech_*.json"))):  # noqa: PTH207
        m = json.loads(Path(f).read_text())
        msup.update(m["lost_by_class_and_suppressor"])
        for k in (
            "n_lost_masks",
            "lost_suppressor_is_new_class",
            "lost_suppressor_is_base",
            "lost_no_suppressor",
            "n_gained_masks",
        ):
            mtot[k] += m[k]
        for k, v in m["counts"].items():
            mtot["frames_" + k] += v
        mtot["lifted_only_old"] += m["lifted"]["n_only_old"]
        mtot["lifted_only_new"] += m["lifted"]["n_only_new"]
    mechanism_check = {
        "note": (
            "Mechanism check (scripts/posthoc/vocab_nms_check.py, 12 scenes): segdet on the base and merged "
            "segmentation; frames where the raw base part is bit-identical, where a replica of the NMS equals the "
            "pipeline, and where "
            "restricting the cross-class NMS so that new-class masks cannot suppress base masks gives exactly the old "
            "run's base masks; base masks lost and their suppressors; lifted detections only in the old run."
        ),
        **dict(mtot),
        "lost_by_class_and_suppressor": dict(msup.most_common()),
        "bottle_case_09c1414f1b": (
            "The 3 'neighbour' units: the neighbouring bottle's object (GT obj_286) loses 7 of 66 "
            "detections to soap-dispenser masks, its support ratio falls 0.835 -> 0.738 and it is "
            "removed; the unchanged 76-detection bottle object is then associated with the unremoved "
            "GT bottle instead of being inserted."
        ),
    }
    gpu = agg["gpu"]
    out = {
        "note": (
            "Notebook 14 (post hoc): SAM 3 with 32 added prompts (configs/vocabulary_n14.json) on 12 diagnosis-half "
            "scenes; frozen downstream d6dcbbcf unchanged. Units are (seed, removed thing) pairs, 3 seeds. tau 0.25, "
            "class-aware. Old = notebook 12 runs, base vocabulary and GT class map; new = n14 runs, n14 vocabulary and "
            "map. diff_ci: paired scene bootstrap of the recall difference (scenes resampled with replacement, 200,000 "
            "resamples, random.Random(14) restarted for every row, nearest-rank 95 % percentile; rounded to 4 "
            "decimals). "
            "fix1 = notebook 13's prediction-side size rule (post hoc). without_excluded drops the 4 scenes under "
            "notebook 13's exclusion rule. Values unrounded."
        ),
        "scenes": agg["scenes"],
        "excluded_scenes": ["5f99900f09", "b0a08200c9", "f2dc06b1d2", "3f15a9266d"],
        "checks_all_true": agg["checks_all_true"],
        "results": {
            sub: {var: recomputed(agg[sub][var]) for var in ("main", "fix1")} for sub in ("all12", "without_excluded")
        },
        "newly_in_vocab_units_by_class": agg["newly_in_vocab_units_by_class"],
        "newly_in_vocab_tp_by_class": agg["newly_in_vocab_tp_by_class"],
        "new_class_fps_by_label": agg["new_class_fps_by_label"],
        "oov_both_units_by_label": dict(units_by_label.most_common()),
        "base_detections": {
            "total_old": sum(det_o[k] for k in base_n),
            "total_new": sum(det_n[k] for k in base_n),
            "by_class": {k: [det_o[k], det_n[k]] for k in sorted(base_n, key=lambda k: det_n[k] - det_o[k])},
            "per_scene": per_scene_base,
            "new_class_total": sum(det_n[norm.get(k, k)] for k in new),
        },
        "changed_base_units": changed,
        "mechanism_check": mechanism_check,
        "gpu": {
            "new_prompts_seconds": gpu["seconds_total"],
            "frames": gpu["frames"],
            "new_prompts_seconds_per_frame": gpu["seconds_total"] / gpu["frames"],
            # sum of gpu_seconds_total in outputs/seg/sam3/<scene>/manifest.json (notebook 12)
            "base_prompts_seconds_same_scenes": 19724.5,
            "base_prompts_seconds_per_frame": 19724.5 / gpu["frames"],
            "ratio_new_to_base": gpu["seconds_total"] / 19724.5,
            "gpu": (
                "NVIDIA A40; new prompts on GPUs 0, 2 and 3 concurrently (one container each, 10 CPUs); "
                "base from notebook 12"
            ),
            "per_scene": gpu["per_scene"],
        },
    }
    with args.out.open("w") as fh:
        json.dump(out, fh, indent=1)
    print(
        Counter(c["mechanism"] for c in changed),
        out["base_detections"]["total_old"],
        out["base_detections"]["total_new"],
        out["base_detections"]["new_class_total"],
    )


if __name__ == "__main__":
    main()
