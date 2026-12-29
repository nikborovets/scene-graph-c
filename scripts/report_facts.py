"""Numbers quoted in the report, derived from the finished run folders and the stored segmentation.

Every fact is one entry ``{claim, value, method, files}`` in the output JSON and is printed. Facts:

1. best stored detection score per removed GT thing and class (Grounding DINO + SAM 2.1 and SAM 3, scene 9071e139d9);
2. oracle-mask ceiling: removed units lost per stage, per scene and oracle variant (evaluation scenes);
3. oracle anchor accuracy given a match (type-agnostic, over TPs), per scene and oracle variant;
4. centroid error over TPs (tau 0.25, class-aware), both frozen models, five scenes;
5. support ratios of the fused objects the support filter dropped (SAM 3: cc5237fd77 books 19-23, 9071e139d9 obj_100).

Run inside the container (reads ``summary.json`` and ``removal/<seed>/*.json`` of the runs, the GT graphs, the GT id
maps ``visibility/<scene>_ids_depthres.npz`` and ``seg/<model>/<scene>/frame_*.npz``)::

    python scripts/report_facts.py --out /outputs/report_facts.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from analyse_comparisons import EVALUATION, MODELS, SCENES, SEEDS, VIS_MIN_PX, find_run, seed_files, tp_errors

from scene_graph_c import segdet
from scene_graph_c.classes import gt_class, load_class_merges, load_gt_class_map, scored_class
from scene_graph_c.oracle import thing_ids_from_graph
from scene_graph_c.segment import frame_file, load_detections

TAU = "0.25"
IOU_MIN = 0.5  # the notebook 07 diagnostic: own-class mask, IoU >= 0.5 at depth resolution, frames with >= 50 px
SCORE_SCENE = "9071e139d9"
SCORE_KEYS = ("iou05", "iou05_px50", "overlap")
ORACLE = {"sam3": "sam3-downstream oracle (ea931553)", "gdino_sam2": "gdino-downstream oracle (1f9831ee)"}


def fact(claim: str, value: Any, method: str, files: list[str | Path]) -> dict[str, Any]:
    return {"claim": claim, "value": value, "method": method, "files": sorted({str(f) for f in files})}


def load(path: Path) -> Any:
    return json.loads(path.read_text())


def summary_of(run: Path) -> dict:
    return load(run / "summary.json")


def run_files(run: Path, names: tuple[str, ...]) -> list[Path]:
    return [run / "summary.json"] + [run / "removal" / s / n for s in SEEDS for n in names]


# ---------------------------------------------------------------- 1: best detection score per removed thing


def best_scores(outputs: Path, scene: str, model: str, things: dict[int, str]) -> dict[int, dict[str, Any]]:
    """Per thing: best stored score of a detection of the thing's class, in any stored frame, under three overlaps.

    ``iou05``: the detection mask (downsampled to depth resolution as in ``segdet.convert_frame``) has IoU >= 0.5
    with the thing's GT mask in the frame. ``iou05_px50``: the same, counting only frames where the thing covers
    >= 50 depth pixels; this is the notebook 07 definition (its ``maxscore.py`` and table).
    ``overlap``: at least one shared pixel (looser).
    ``frames_visible_50px``: stored frames where the thing covers >= 50 pixels.
    None means no such detection in any stored frame. ``things`` maps object id -> vocabulary class.
    """
    merges = load_class_merges()
    seg_dir = segdet.seg_frame_dir(outputs / "seg", model, scene)
    with np.load(outputs / "visibility" / f"{scene}_ids_depthres.npz") as z:
        frames, ids = [int(f) for f in z["frames"]], z["ids"]
    stored = set(segdet.stored_frames(seg_dir))
    best: dict[int, dict[str, Any]] = {
        t: {"iou05": None, "iou05_px50": None, "overlap": None, "frames_visible_50px": 0} for t in things
    }
    for i, f in enumerate(frames):
        if f not in stored:
            continue
        present = [t for t in things if (ids[i] == t).any()]
        if not present:
            continue
        det = load_detections(frame_file(seg_dir, f))
        if len(det.scores) == 0:
            continue
        masks = segdet.downsample_masks(det.masks)
        labels = [scored_class(str(x), merges) for x in det.labels]
        for t in present:
            gt = ids[i] == t
            big = int(gt.sum()) >= VIS_MIN_PX
            best[t]["frames_visible_50px"] += big
            same = np.array([lab == things[t] for lab in labels])
            if not same.any():
                continue
            inter = (masks & gt).sum(axis=(1, 2))
            union = masks.sum(axis=(1, 2)) + gt.sum() - inter
            iou = np.divide(inter, union, out=np.zeros(len(union)), where=union > 0)
            hit = same & (iou >= IOU_MIN)
            for key, ok in (("iou05", hit), ("iou05_px50", hit & big), ("overlap", same & (inter > 0))):
                if ok.any():
                    s = float(det.scores[ok].max())
                    best[t][key] = s if best[t][key] is None else max(best[t][key], s)
    return best


def score_stats(values: list[float | None]) -> dict[str, Any]:
    """Max and median over things; a thing without a matching detection counts as 0 (and is counted separately)."""
    v = np.array([0.0 if x is None else x for x in values])
    return {
        "n_things": len(v),
        "n_without_detection": sum(x is None for x in values),
        "max": float(v.max()) if len(v) else None,
        "median": float(np.median(v)) if len(v) else None,
        "n_at_least_0.7": int((v >= 0.7).sum()),
    }


def fact_best_scores(roots: list[Path], outputs: Path) -> list[dict[str, Any]]:
    scene = SCORE_SCENE
    gt_file = outputs / "gt_graphs" / f"{scene}.json"
    _, class_map = load_gt_class_map()
    labels = thing_ids_from_graph(load(gt_file))
    vocab = {
        t: gt_class(lab, class_map) for t, lab in labels.items() if gt_class(lab, class_map) in set(class_map.values())
    }
    out = []
    for model in MODELS:
        run = find_run(roots, scene, model, "main")
        removed = {int(r.removeprefix("obj_")) for s in SEEDS for r in seed_files(run, s)[0]}
        removed_vocab = {t: vocab[t] for t in sorted(removed) if t in vocab}
        best = best_scores(outputs, scene, model, vocab)
        value: dict[str, Any] = {}
        for group, things in (("removed_in_vocab_union_over_seeds", removed_vocab), ("all_gt_things_in_vocab", vocab)):
            per_class: dict[str, Any] = {}
            for cls in sorted(set(things.values())):
                ids = [t for t, c in things.items() if c == cls]
                per_class[cls] = {k: score_stats([best[t][k] for t in ids]) for k in SCORE_KEYS}
                per_class[cls]["median_frames_visible_50px"] = float(
                    np.median([best[t]["frames_visible_50px"] for t in ids])
                )
            overall = {k: score_stats([best[t][k] for t in things]) for k in SCORE_KEYS}
            value[group] = {"per_class": per_class, "overall": overall}
        value["per_removed_thing"] = {f"obj_{t}": {"class": c, **best[t]} for t, c in removed_vocab.items()}
        out.append(
            fact(
                f"best stored detection score per removed thing, {model}, {scene} "
                "(iou05_px50 = notebook 07 definition)",
                value,
                "per GT thing: max over all stored frames of the score of any detection whose (merged) class equals "
                "the thing's vocabulary class and whose mask, downsampled to 256x192, has IoU >= 0.5 with the GT mask "
                "of the thing "
                "(id map == thing id) in that frame; 'iou05_px50' = the same counting only frames with >= 50 GT "
                "pixels; 'overlap' = any shared pixel. "
                "Things without such a detection "
                "count as 0 in max/median (n_without_detection counts them). Removed things = union over the three "
                "seeds, in vocabulary; 'all_gt_things_in_vocab' = every GT thing of a vocabulary class.",
                [gt_file, outputs / "visibility" / f"{scene}_ids_depthres.npz", outputs / "seg" / model / scene]
                + [run / "removal" / s / "removed.json" for s in SEEDS],
            )
        )
    return out


# ---------------------------------------------------------------- 2, 3: oracle ceiling and anchors


def fact_oracle_decomposition(roots: list[Path]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    files: list[Path] = []
    for model in MODELS:
        for scene in EVALUATION:
            run = find_run(roots, scene, model, "oracle")
            rd = summary_of(run)["failures"][TAU]["recall_decomposition"]
            n_removed = sum(len(seed_files(run, s)[0]) for s in SEEDS)
            groups, total = rd["groups_over_seeds"], rd["total_over_seeds"]
            value[f"{scene}/{ORACLE[model]}"] = {
                "n_removed_units": n_removed,
                "matched": groups["e_matched"],
                "lost": n_removed - groups["e_matched"],
                "groups_over_seeds": groups,
                "detail_over_seeds": total,
                "per_seed": rd["per_seed"],
            }
            files += run_files(run, ("removed.json",))
    return fact(
        "oracle-mask ceiling: removed (seed, thing) units lost per stage, evaluation scenes",
        value,
        f"summary.json failures.{TAU}.recall_decomposition (groups_over_seeds: a never segmented, b lost in lifting, "
        "c lost in fusion = k/support + all views rejected + merged into another instance, d lost in association, "
        "e matched); lost = n_removed_units - matched, n_removed_units = sum of len(removed_ids) over the 3 seeds.",
        files,
    )


def fact_oracle_anchor(roots: list[Path]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    files: list[Path] = []
    pooled: dict[str, list[int]] = {m: [0, 0, 0, 0] for m in MODELS}
    for model in MODELS:
        for scene in SCENES:
            run = find_run(roots, scene, model, "oracle")
            m = summary_of(run)["by_tau"][TAU]["class_aware"]
            correct = n_tp = correct_p = n_tp_p = 0
            for seed in SEEDS:
                sc = seed_files(run, seed)[2]["by_tau"][TAU]["class_aware"]
                a = sc["anchor_accuracy"]
                n_tp += sc["tp"]
                correct += round(a["type_agnostic_over_tp"] * sc["tp"]) if sc["tp"] else 0
                n_tp_p += a["n_tp_with_parent"]
                correct_p += (
                    round(a["type_agnostic_over_tp_with_parent"] * a["n_tp_with_parent"])
                    if a["n_tp_with_parent"]
                    else 0
                )
            for i, v in enumerate((correct, n_tp, correct_p, n_tp_p)):
                pooled[model][i] += v
            value[f"{scene}/{ORACLE[model]}"] = {
                "mean_over_seeds_type_agnostic_over_tp": m["anchor_type_agnostic_over_tp"]["mean"],
                "per_seed": m["anchor_type_agnostic_over_tp"]["per_seed"],
                "pooled_correct_over_tp": f"{correct}/{n_tp}",
                "pooled_correct_over_tp_with_parent": f"{correct_p}/{n_tp_p}",
            }
            files += run_files(run, ("score.json",))
    value["pooled_all_scenes"] = {
        ORACLE[m]: {"over_tp": f"{p[0]}/{p[1]}", "over_tp_with_parent": f"{p[2]}/{p[3]}"} for m, p in pooled.items()
    }
    return fact(
        "oracle anchor accuracy given a match (type-agnostic over TP), tau 0.25 class-aware",
        value,
        "summary.json by_tau.0.25.class_aware.anchor_type_agnostic_over_tp (mean over seeds); pooled counts rebuilt "
        "from score.json: correct = round(anchor_accuracy.type_agnostic_over_tp * tp) per seed, summed; the "
        "'with_parent' variant uses n_tp_with_parent as the denominator.",
        files,
    )


# ---------------------------------------------------------------- 4: centroid error


def fact_centroid(roots: list[Path]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    files: list[Path] = []
    for model in MODELS:
        per_scene, all_d = {}, []
        for scene in SCENES:
            run = find_run(roots, scene, model, "main")
            d = [x for s in SEEDS for x in tp_errors(seed_files(run, s)[1], TAU).values()]
            all_d += d
            mean_med = summary_of(run)["by_tau"][TAU]["class_aware"]["centroid_error_median"]["mean"]
            per_scene[scene] = {
                "mean_over_seeds_of_median_m": mean_med,
                "pooled_median_m": float(np.median(d)),
                "n_tp": len(d),
            }
            files += run_files(run, ("matches.json",))
        means = [v["mean_over_seeds_of_median_m"] for v in per_scene.values()]
        pooled = [v["pooled_median_m"] for v in per_scene.values()]
        value[model] = {
            "per_scene": per_scene,
            "range_of_mean_over_seeds_of_median_m": [min(means), max(means)],
            "range_of_pooled_median_m": [min(pooled), max(pooled)],
            "pooled_median_all_scenes_m": float(np.median(all_d)),
            "n_tp_all_scenes": len(all_d),
        }
    return fact(
        "centroid error median over TPs, tau 0.25 class-aware, frozen models, 5 scenes (metres)",
        value,
        "summary.json by_tau.0.25.class_aware.centroid_error_median.mean (mean over seeds of per-seed medians) and "
        "the median of all TP distances in removal/<seed>/matches.json (0.25.class_aware.tp[].distance) pooled over "
        "seeds (per scene) and over scenes.",
        files,
    )


# ---------------------------------------------------------------- 5: support ratios of dropped fused objects


def object_rows(objs: list[dict], wanted: set[int]) -> list[dict[str, Any]]:
    return [
        {
            "fused_id": o["id"],
            "label": o["label"],
            "instance_ids": o["instance_ids"],
            "support_ratio": o["support_ratio"],
            "n_frames_detected": o["n_frames_detected"],
            "n_frames_expected": o["n_frames_expected"],
        }
        for o in objs
        if wanted & set(o["instance_ids"])
    ]


def fact_support(roots: list[Path]) -> list[dict[str, Any]]:
    out = []
    note = (
        "fused_objects.json is written once per run (fusion and the support filter do not depend on the removal "
        "seed), so the ratios are identical for the three seeds. 'dropped' = in removed_by_support, 'kept' = in "
        "objects."
    )
    for scene, wanted, label in (
        ("cc5237fd77", {19, 20, 21, 23}, "books 19, 20, 21, 23"),
        ("9071e139d9", {100}, "obj_100"),
    ):
        run = find_run(roots, scene, "sam3", "main")
        fo = load(run / "fused_objects.json")
        sup = summary_of(run)["support"]
        out.append(
            fact(
                f"support ratios of SAM 3 fused objects whose GT instance list contains {label}, {scene}",
                {
                    "dropped_by_support": object_rows(fo["removed_by_support"], wanted),
                    "kept": object_rows(fo["objects"], wanted),
                    "min_support": sup["min_support"],
                },
                "fused_objects.json: removed_by_support[] and objects[] with fields instance_ids (GT instances of the "
                "fused object's detections), support_ratio, n_frames_detected, n_frames_expected. " + note,
                [run / "fused_objects.json", run / "summary.json"],
            )
        )
    return out


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", nargs="+", default=["/outputs/runs", "/outputs/a8/o/runs"], help="run roots, in order")
    p.add_argument("--outputs", default="/outputs", help="holds gt_graphs/, visibility/ and seg/")
    p.add_argument("--out", default="/outputs/report_facts.json")
    args = p.parse_args(argv)
    roots, outputs = [Path(r) for r in args.runs], Path(args.outputs)
    facts = {
        "1_best_detection_scores": fact_best_scores(roots, outputs),
        "2_oracle_recall_decomposition": fact_oracle_decomposition(roots),
        "3_oracle_anchor_accuracy": fact_oracle_anchor(roots),
        "4_centroid_error": fact_centroid(roots),
        "5_support_ratios": fact_support(roots),
    }
    Path(args.out).write_text(json.dumps(facts, indent=1))
    for key, entries in facts.items():
        print(f"== {key}")
        for e in entries if isinstance(entries, list) else [entries]:
            print(f"-- {e['claim']}\n   method: {e['method']}")
            print(json.dumps(e["value"], indent=1))
    print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
