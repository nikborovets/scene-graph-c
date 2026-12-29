"""Per-unit causes of the missed removed things, below the stage table, with what-ifs; the library of the audit.

For one (scene, model) it re-reads the frozen run and its stored masks, follows every removed thing through masks,
the segmentation filters, lifting, fusion, the k filter and the support filter, and (on the selection scenes and the
diagnosis half) re-scores a few looser thresholds. Other post hoc scripts import it; importing it only reads the
scene order and the GT class map from the repo.

usage: python audit_lib.py <scene> <model: sam3 | gdino_sam2>      (all scenes: audit_run.py)
reads: OUTPUTS run folders (a12/runs, runs, a8/o/runs, a11/runs), the segmentation and GT files their manifests
       name, DATA/data/<scene>, REPO/configs/held_out_b3.json
writes: POSTHOC/a13/fn/out/<scene>_<model>.json
serves: report section 4.11, notebook 13 (tables are made by audit_causes.py)
"""

from __future__ import annotations

import dataclasses
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from paths import DATA, OUTPUTS, POSTHOC, REPO, recorded

from scene_graph_c import segdet
from scene_graph_c.association import associate
from scene_graph_c.benchmark import sample_removal, score
from scene_graph_c.classes import load_gt_class_map, normalise_label
from scene_graph_c.detections import iphone_depth_frames, load_detections
from scene_graph_c.fusion import fuse_detections
from scene_graph_c.insertion import insert
from scene_graph_c.oracle import thing_ids_from_graph
from scene_graph_c.pipeline import (
    Stopwatch,
    compute_stored_detections,
    config_from_dict,
)
from scene_graph_c.relation import Parent
from scene_graph_c.scannetpp import DEPTH_SIZE, depth_intrinsics, frame_index, load_colmap, scene_paths
from scene_graph_c.segment import frame_file
from scene_graph_c.support import support_ratio

OUT = OUTPUTS
HASH = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}
ROOTS = [OUT / "a12/runs", OUT / "runs", OUT / "a8/o/runs", OUT / "a11/runs"]
SEEDS = ("0", "1", "2")
TAU = "0.25"
VIS_MIN_PX = 50
IOU_MIN = 0.5
SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
EVALUATION = ("0d2ee665be", "9071e139d9")
EXTENDED = ("7b6477cb95", "3864514494", "5eb31827b7", "3db0a1c8f3", "27dd4da69e")
B3 = json.loads((REPO / "configs/held_out_b3.json").read_text())["order"]
DIAG = tuple(B3[:20])
CONF = tuple(B3[20:])
BLOCK = {}
for s in SELECTION:
    BLOCK[s] = "selection"
for s in EVALUATION:
    BLOCK[s] = "evaluation"
for s in EXTENDED:
    BLOCK[s] = "extended"
for s in B3:
    BLOCK[s] = "large"
WHATIF_OK = set(SELECTION) | set(DIAG)  # never the confirmation half or the evaluation scenes
CLASS_NAMES, GT_CLASS_MAP = load_gt_class_map()


def find_run(scene: str, model: str) -> Path:
    for root in ROOTS:
        hits = [p for p in sorted(root.glob(f"{scene}_{model}_iphone_{HASH[model]}")) if (p / "summary.json").is_file()]
        if hits:
            return hits[0]
    raise FileNotFoundError((scene, model))


def decode_depthres(path: Path):
    """All stored detections of one frame at depth resolution: masks (N,192,256) bool, labels, scores.

    Same index arithmetic as segdet.downsample_masks(segment.load_detections(...).masks)."""
    with np.load(path, allow_pickle=False) as z:
        if int(z["format_version"]) == 1:  # older storage format: full-resolution masks
            masks = segdet.downsample_masks(z["masks"])
            return masks, np.asarray(z["labels"]), np.asarray(z["scores"], dtype=np.float32)
        h, w = (int(v) for v in z["image_size"])
        scores, labels = z["scores"], z["labels"]
        bits, crops, offsets = z["mask_bits"], z["mask_crops"], z["mask_offsets"]
        n = len(scores)
        dh, dw = DEPTH_SIZE[1], DEPTH_SIZE[0]
        rows = np.floor((np.arange(dh) + 0.5) * h / dh).astype(int)
        cols = np.floor((np.arange(dw) + 0.5) * w / dw).astype(int)
        out = np.zeros((n, dh, dw), dtype=bool)
        for k in range(n):
            x0, y0, x1, y1 = (int(v) for v in crops[k])
            size = (y1 - y0) * (x1 - x0)
            if size == 0:
                continue
            crop = np.unpackbits(bits[offsets[k] : offsets[k + 1]], count=size).astype(bool).reshape(y1 - y0, x1 - x0)
            rs = np.flatnonzero((rows >= y0) & (rows < y1))
            cs = np.flatnonzero((cols >= x0) & (cols < x1))
            if len(rs) and len(cs):
                out[k][np.ix_(rs, cs)] = crop[np.ix_(rows[rs] - y0, cols[cs] - x0)]
        return out, np.asarray(labels), np.asarray(scores, dtype=np.float32)


def kept_indices(masks, labels, scores, sd: segdet.SegDetParams):
    """Indices (into the full stored arrays) of the masks that segdet.convert_frame hands to lifting."""
    keep = np.flatnonzero(scores >= sd.min_score)
    labs = segdet.merge_labels(labels[keep], sd.class_merges)
    m = masks[keep]
    sc = scores[keep]
    big = np.flatnonzero(m.sum(axis=(1, 2)) >= max(sd.min_mask_px, 1))
    m, sc, labs, idx = m[big], sc[big], labs[big], keep[big]
    _, after_cross = segdet.mask_nms(m, sc, labs, sd.same_class_nms_iou, sd.cross_class_nms_iou)
    m, sc, labs, idx = m[after_cross], sc[after_cross], labs[after_cross], idx[after_cross]
    final = segdet.containment_filter(m, sc, labs, sd.containment_frac, sd.containment_keep)
    return idx[final]


def load_scene_inputs(man: dict):
    roles = {i["role"]: str(recorded(i["path"])) for i in man["inputs"]}
    return roles


def sparse_depth_and_poses(scene: str, frames_stored: list[int], cfg):
    paths = scene_paths(DATA / "data", scene)
    cam, by_name = load_colmap(paths.colmap)
    poses = {frame_index(n): T for n, T in by_name.items()}
    K = depth_intrinsics(cam.K, (cam.width, cam.height), DEPTH_SIZE)
    want = [f for f in frames_stored if f in poses]
    depth = iphone_depth_frames(paths.depth, want, cfg.depth_offset)
    used = [f for f in want if f in depth]
    return {f: depth[f] for f in used}, {f: poses[f] for f in used}, K


def evaluate_objects(gt, cfg, objects, seeds=(0, 1, 2)):
    """Class-aware tau-0.25 TP/FP/FN per seed for ``objects`` (association + insertion with dummy parents + scorer)."""
    b = cfg.benchmark
    res = {}
    for seed in seeds:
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
        m = sc["by_tau"][TAU]["class_aware"]
        res[str(seed)] = {"tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "n_removed": len(removed)}
    return res


def prf(c):
    tp, fp, fn = c["tp"], c["fp"], c["fn"]
    r = tp / (tp + fn) if tp + fn else None
    p = tp / (tp + fp) if tp + fp else None
    f = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return r, p, f


def job(scene: str, model: str, do_whatif: bool = True, sam_ms=(0.5, 0.6, 0.7, 0.8), gd_thr=(0.3, 0.35, 0.4)):
    run = find_run(scene, model)
    man = json.loads((run / "manifest.json").read_text())
    cfg = config_from_dict(man["config"])
    roles = load_scene_inputs(man)
    gt = json.loads(Path(roles["gt_graph"]).read_text())
    things = {n["id"]: n for n in gt["nodes"] if n["level"] == "thing"}
    seg_dir = recorded(man["segmentation"]["dir"])
    sd = cfg.segdet
    thr = sd.min_score
    # --- units
    units = []
    removed_any = set()
    per_seed = {}
    for seed in SEEDS:
        d = run / "removal" / seed
        removed = json.loads((d / "removed.json").read_text())["removed_ids"]
        matches = json.loads((d / "matches.json").read_text())[TAU]
        fails = json.loads((d / "failures.json").read_text())["by_tau"][TAU]
        tp = {m["removed_id"] for m in matches["class_aware"]["tp"]}
        atp = {m["removed_id"] for m in matches["class_agnostic"]["tp"]}
        per_seed[seed] = (removed, tp, atp, fails["recall_decomposition"]["per_removed"], fails["per_removed"])
        removed_any |= set(removed)
    # --- visibility / frames
    with np.load(roles["oracle_id_maps"]) as z:
        frames_ids = [int(f) for f in z["frames"]]
        ids = z["ids"]
    stored = set(segdet.stored_frames(seg_dir))
    thing_inst = {int(t.removeprefix("obj_")): t for t in removed_any}
    frames_vis: Counter = Counter()
    vis_by_frame: dict[int, dict[int, int]] = {}
    for i, f in enumerate(frames_ids):
        if f not in stored:
            continue
        vals, n = np.unique(ids[i], return_counts=True)
        d = {int(v): int(c) for v, c in zip(vals, n, strict=False) if v in thing_inst and c >= VIS_MIN_PX}
        if d:
            vis_by_frame[f] = d
            for v in d:
                frames_vis[v] += 1
    # --- mask scan
    info = {
        t: {
            "frames_vis": frames_vis.get(i, 0),
            "n_same50": 0,
            "best_same_score": 0.0,
            "frame_best": [],
            "n_same50_above": 0,
            "n_kept50": 0,
            "kept_keys": [],
            "other_cls": Counter(),
            "other_best": 0.0,
            "best_same_iou": 0.0,
        }
        for i, t in thing_inst.items()
    }
    cls_of = {}
    for t in removed_any:
        lab = normalise_label(things[t]["label"])
        cls_of[t] = (lab, GT_CLASS_MAP.get(lab))
    id_frames = {f: i for i, f in enumerate(frames_ids)}
    for f, d in sorted(vis_by_frame.items()):
        masks, labels, scores = decode_depthres(frame_file(seg_dir, f))
        n = len(masks)
        if n == 0:
            continue
        kept = set(int(x) for x in kept_indices(masks, labels, scores, sd))
        merged = segdet.merge_labels(labels, sd.class_merges)
        norm = np.array([normalise_label(str(x)) for x in merged])
        flat = masks.reshape(n, -1).astype(np.float32)
        area = flat.sum(axis=1)
        idmap = ids[id_frames[f]]
        for inst in d:
            t = thing_inst[inst]
            vocab_cls = cls_of[t][1]
            g = (idmap == inst).reshape(-1).astype(np.float32)
            inter = flat @ g
            iou = inter / np.maximum(area + g.sum() - inter, 1)
            rec = info[t]
            if vocab_cls is not None:
                same = norm == vocab_cls
                cand = np.flatnonzero(same & (iou >= IOU_MIN))
                if len(same) and same.any():
                    rec["best_same_iou"] = max(rec["best_same_iou"], float(iou[same].max()))
                if len(cand):
                    rec["n_same50"] += 1
                    rec["frame_best"].append(float(scores[cand].max()))
                    rec["best_same_score"] = max(rec["best_same_score"], float(scores[cand].max()))
                    if any(scores[c] >= thr for c in cand):
                        rec["n_same50_above"] += 1
                    kc = [c for c in cand if int(c) in kept]
                    if kc:
                        rec["n_kept50"] += 1
                        for c in kc:
                            rec["kept_keys"].append((f, str(merged[c]), int(area[c]), float(scores[c])))
                oth = np.flatnonzero((~same) & (iou >= IOU_MIN))
            else:
                oth = np.flatnonzero(iou >= IOU_MIN)
            for c in oth:
                rec["other_cls"][str(norm[c])] += 1
                if scores[c] >= thr:
                    rec["other_best"] = max(rec["other_best"], float(scores[c]))
    # --- refusion (k = 1) with detection rows as source_index, and support ratios
    dets = load_detections(run / "detections.npz")
    dets = [dataclasses.replace(d, source_index=i) for i, d in enumerate(dets)]
    key_rows = defaultdict(list)
    for i, d in enumerate(dets):
        key_rows[(d.frame, d.label, d.n_pixels)].append((d.score, i))
    objs1 = fuse_detections(dets, dataclasses.replace(cfg.fusion, k=1))
    k = cfg.fusion.k
    surv = [o for o in objs1 if len(o.frames) >= k]
    fo = json.loads((run / "fused_objects.json").read_text())
    ref = sorted(tuple(o["frames"]) for o in fo["objects"] + fo["removed_by_support"])
    mine = sorted(tuple(o.frames) for o in surv)
    check_fusion = ref == mine
    depth, poses, K = sparse_depth_and_poses(scene, sorted(stored), cfg)
    frames_used = sorted(depth)
    params = cfg.support.params()
    obj_support = {}
    for oi, o in enumerate(objs1):
        if len(o.frames) >= k:
            obj_support[oi] = support_ratio(o, frames_used, poses, K, depth, params)
    ref_ratio = {tuple(o["frames"]): o["support_ratio"] for o in fo["objects"] + fo["removed_by_support"]}
    max_dr = max(
        [
            abs(obj_support[oi][0] - ref_ratio[tuple(objs1[oi].frames)])
            for oi in obj_support
            if tuple(objs1[oi].frames) in ref_ratio
        ]
        or [0.0]
    )
    row_track = {}
    for oi, o in enumerate(objs1):
        for _fr, idx in o.views:
            row_track[idx] = oi
    det_count = Counter()
    for d in dets:
        if d.instance_id >= 0:
            det_count[(d.instance_id, d.frame)] += 1
    min_support = cfg.support.min_support

    def dominant(o):
        if not o.instance_ids:
            return -1
        return min(o.instance_ids, key=lambda j: (-sum(det_count.get((j, f), 0) for f in o.frames), j))

    # --- per-thing chain (seed independent part)
    thing_out = {}
    for _inst, t in thing_inst.items():
        rec = info[t]
        lab, vcls = cls_of[t]
        rows = []
        for f, lb, npx, sc in rec["kept_keys"]:
            cand = [i for s2, i in key_rows.get((f, lb, npx), []) if abs(s2 - sc) < 1e-6]
            if cand:
                rows.append(cand[0])
        n_lifted_frames = len({dets[i].frame for i in rows})
        tr = Counter(row_track[i] for i in rows if i in row_track)
        n_not_in_view = sum(1 for i in rows if i not in row_track)
        best = None
        if tr:
            oi = max(tr, key=lambda x: (tr[x], len(objs1[x].frames)))
            o = objs1[oi]
            r = obj_support.get(oi)
            best = {
                "n_u_views": tr[oi],
                "n_frames": len(o.frames),
                "ratio": (r[0] if r else None),
                "n_expected": (r[2] if r else None),
                "dominant": dominant(o),
                "label": o.label,
                "n_tracks_with_u": len(tr),
                "kept": bool(r is not None and r[0] >= min_support and len(o.frames) >= k),
            }
            if best["kept"] and min_support <= 0:
                best["kept"] = True
        thing_out[t] = {
            "label": lab,
            "vocab_class": vcls,
            "in_vocab": vcls is not None,
            "frames_vis": rec["frames_vis"],
            "n_same50": rec["n_same50"],
            "best_same_score": rec["best_same_score"],
            "best_same_iou": rec["best_same_iou"],
            "n_same50_above": rec["n_same50_above"],
            "n_kept50": rec["n_kept50"],
            "n_lifted_frames": n_lifted_frames,
            "n_rows_not_in_views": n_not_in_view,
            "best_track": best,
            "other_cls": dict(rec["other_cls"]),
            "other_best": rec["other_best"],
        }
    # --- units rows
    for seed in SEEDS:
        removed, tp, atp, decomp, attrib = per_seed[seed]
        for t in removed:
            to = thing_out[t]
            units.append(
                {
                    "scene": scene,
                    "model": model,
                    "seed": seed,
                    "thing": t,
                    "matched": t in tp,
                    "agnostic_tp": t in atp,
                    "stage": decomp[t],
                    "attr": attrib[t],
                    **{k2: to[k2] for k2 in ("in_vocab", "frames_vis", "vocab_class", "label")},
                }
            )
    result = {
        "scene": scene,
        "model": model,
        "run": run.name,
        "block": BLOCK[scene],
        "thr": thr,
        "k": k,
        "min_support": min_support,
        "checks": {
            "fusion_equal_json": check_fusion,
            "max_ratio_diff": max_dr,
            "n_objs_k1": len(objs1),
            "n_surv": len(surv),
        },
        "things": thing_out,
        "units": units,
    }
    # --- what-if
    if do_whatif and scene in WHATIF_OK:
        wi = {}
        if model == "sam3":
            for ms in sam_ms:
                kept_objs = []
                for oi, o in enumerate(objs1):
                    if oi in obj_support and obj_support[oi][0] >= ms:
                        kept_objs.append(o)
                kept_objs = [dataclasses.replace(o, id=i) for i, o in enumerate(kept_objs)]
                wi[f"ms{ms}"] = evaluate_objects(gt, cfg, kept_objs)
        else:
            watch = Stopwatch()
            thing_ids = thing_ids_from_graph(gt)
            for th in gd_thr:
                c2 = dataclasses.replace(cfg, segdet=dataclasses.replace(cfg.segdet, min_score=th))
                dd, _, _ = compute_stored_detections(frames_used, seg_dir, {}, thing_ids, depth, K, poses, c2, watch)
                dd = [dataclasses.replace(d, source_index=i) for i, d in enumerate(dd)]
                o1 = fuse_detections(dd, dataclasses.replace(cfg.fusion, k=1))
                o3 = [o for o in o1 if len(o.frames) >= k]
                kept_objs = []
                for o in o3:
                    r = support_ratio(o, frames_used, poses, K, depth, params)
                    if r[0] >= min_support:
                        kept_objs.append(o)
                kept_objs = [dataclasses.replace(o, id=i) for i, o in enumerate(kept_objs)]
                wi[f"thr{th}"] = evaluate_objects(gt, cfg, kept_objs)
                wi[f"thr{th}"]["_n_objects"] = len(kept_objs)
        result["whatif"] = wi
    frozen = {}
    for seed in SEEDS:
        sc = json.loads((run / "removal" / seed / "score.json").read_text())["by_tau"][TAU]["class_aware"]
        frozen[seed] = {"tp": sc["tp"], "fp": sc["fp"], "fn": sc["fn"]}
    result["frozen_counts"] = frozen
    return result


def main() -> None:
    scene, model = sys.argv[1], sys.argv[2]
    t0 = time.time()
    r = job(scene, model)
    r["seconds"] = time.time() - t0
    out_dir = POSTHOC / "a13/fn/out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{scene}_{model}.json").write_text(json.dumps(r))
    print(scene, model, r["checks"], round(r["seconds"], 1), r.get("whatif", {}).keys() if "whatif" in r else "")


if __name__ == "__main__":
    main()
