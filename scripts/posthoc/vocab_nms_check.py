"""Does the cross-class mask NMS against the added-class masks explain the drop in base-class detections?

usage: python scripts/posthoc/vocab_nms_check.py <scene> ...

Reads OUTPUTS/a12/runs (old) and POSTHOC/n14/runs (new) with the segmentation their manifests name, and
OUTPUTS/seg/sam3_n14new/<scene>; writes POSTHOC/n14/verify_b/mech_<scene>.json. Report section 4.13, notebook 14.

Per frame:
 1. raw identity: the first na entries of the merged npz equal the base npz (all arrays, bit-exact), the rest equal
    the new-prompt npz;
 2. K_old = segdet.convert_frame on the base file (pipeline code path); K_new = convert_frame on the merged file;
 3. own replica of convert_frame's NMS on the merged file: (full) must equal K_new; (restricted) base masks may
    only be suppressed by base masks -> its base part must equal K_old;
 4. for every base mask kept in K_old but not in K_new: the suppressor (first kept mask with IoU > cross thr) and its
    class; for every base mask in K_new but not in K_old: a cascade gain.
Then the lifted detections: keys (frame, label, score, n_pixels, box) of the kept masks against detections.npz of
the old and the new run (points compared for the keys present in both).
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter

import numpy as np
from paths import OUTPUTS, POSTHOC, recorded
from vocab_score import ROOT, RUN, n14_path

from scene_graph_c import segdet
from scene_graph_c.pipeline import config_from_dict
from scene_graph_c.segment import frame_file
from scene_graph_c.segment import load_detections as load_stored_frame

KEYS = ("scores", "labels", "mask_scores", "boxes", "mask_crops")


def raw_identity(fo, fm, fn):
    """(ok_base, ok_new, na) for the base file fo, merged fm and new-prompt fn (no decoding)."""
    with (
        np.load(fo, allow_pickle=False) as a,
        np.load(fm, allow_pickle=False) as m,
        np.load(fn, allow_pickle=False) as b,
    ):
        na, nb = len(a["scores"]), len(b["scores"])
        ok_b = ok_n = len(m["scores"]) == na + nb
        for k in KEYS:
            A, M, B = a[k], m[k], b[k]
            if k in ("boxes", "mask_crops"):
                A, M, B = A.reshape(-1, 4), M.reshape(-1, 4), B.reshape(-1, 4)
            ok_b &= np.array_equal(M[:na], A)  # values (vocab_merge.py may widen dtypes)
            ok_n &= np.array_equal(M[na:], B)
        ao, mo, bo = a["mask_offsets"], m["mask_offsets"], b["mask_offsets"]
        ok_b &= np.array_equal(mo[: na + 1], ao) and np.array_equal(m["mask_bits"][: ao[-1]], a["mask_bits"])
        ok_n &= np.array_equal(mo[na:] - ao[-1], bo) and np.array_equal(m["mask_bits"][ao[-1] :], b["mask_bits"])
        ok_b &= list(m["image_size"]) == list(a["image_size"]) and int(m["frame"]) == int(a["frame"])
    return bool(ok_b), bool(ok_n), na


def pipeline_convert(path, sd):
    """(raw masks, file indices) exactly as pipeline.compute_stored_detections does it."""
    file_scores = segdet.read_scores(path)
    stored = load_stored_frame(path, min_score=sd.min_score)
    raw, counts = segdet.convert_frame(stored, sd, len(file_scores))
    in_file = np.flatnonzero(file_scores >= sd.min_score)
    return raw, [int(in_file[m.source_index]) for m in raw], stored, in_file


def replica(stored, in_file, sd, is_base_file_idx):
    """Own NMS replica on the merged file: full and restricted (base suppressed only by base)."""
    keep = np.flatnonzero(np.asarray(stored.scores) >= sd.min_score)
    masks = segdet.downsample_masks(stored.masks[keep])
    scores = np.asarray(stored.scores)[keep]
    labels = segdet.merge_labels(np.asarray(stored.labels)[keep], sd.class_merges)
    big = np.flatnonzero(masks.sum(axis=(1, 2)) >= max(sd.min_mask_px, 1))
    masks, scores, labels = masks[big], scores[big], labels[big]
    fidx = in_file[keep[big]]
    isb = np.array([is_base_file_idx(int(i)) for i in fidx], dtype=bool)
    n = len(masks)
    if n == 0:
        return [], [], {}, {}
    iou = segdet.mask_iou_matrix(masks)
    order = np.argsort(-scores.astype(float), kind="stable")
    same = labels[:, None] == labels[None, :]

    def greedy(cands, thr, only_same, protect):
        kept, supp = [], {}
        for i in cands:
            kk = np.asarray(kept, dtype=int)
            conflict = iou[i, kk] > thr
            if only_same:
                conflict &= same[i, kk]
            if protect and isb[i]:
                conflict &= isb[kk]
            if conflict.any():
                supp[int(i)] = int(kk[np.flatnonzero(conflict)[0]])
            else:
                kept.append(int(i))
        return kept, supp

    after_same, _ = greedy(order, sd.same_class_nms_iou, True, False)
    full, supp_full = greedy(np.asarray(after_same, dtype=int), sd.cross_class_nms_iou, False, False)
    restr, _ = greedy(np.asarray(after_same, dtype=int), sd.cross_class_nms_iou, False, True)
    info = {
        int(fidx[i]): {"label": str(labels[i]), "score": float(scores[i]), "npx": int(masks[i].sum())} for i in range(n)
    }
    supp = {
        int(fidx[i]): {"by": int(fidx[j]), "by_label": str(labels[j]), "by_base": bool(isb[j]), "iou": float(iou[i, j])}
        for i, j in supp_full.items()
    }
    return sorted(int(fidx[i]) for i in full), sorted(int(fidx[i]) for i in restr), supp, info


def det_keys(path, base_labels):
    with np.load(path) as z:
        fr, lab, sc, npx, box = z["frame"], z["label"], z["score"], z["n_pixels"], z["box_xyxy"]
        off, pts = z["offsets"], z["points"]
    keys = {}
    for i in range(len(fr)):
        k = (int(fr[i]), str(lab[i]), float(sc[i]), int(npx[i]), tuple(np.asarray(box[i], np.float32).tolist()))
        keys.setdefault(k, []).append((i, pts[off[i] : off[i + 1]]))
    base = {k: v for k, v in keys.items() if k[1] in base_labels}
    return keys, base


def key_of(f, m):
    return (int(f), str(m.label), float(m.score), int(m.mask.sum()), tuple(np.asarray(m.box_xyxy, np.float32).tolist()))


def job(scene):
    t0 = time.time()
    rd_o, rd_n = ROOT["old"] / RUN.format(s=scene), ROOT["new"] / RUN.format(s=scene)
    mo, mn = (json.loads((r / "manifest.json").read_text()) for r in (rd_o, rd_n))
    assert mo["config"] == mn["config"], "configs differ"
    sd = config_from_dict(mo["config"]).segdet
    seg_o = recorded(mo["segmentation"]["dir"].replace("/outputs/a12/seg", "/outputs/seg"))
    seg_m = n14_path(mn["segmentation"]["dir"])
    seg_n = OUTPUTS / "seg/sam3_n14new" / scene
    frames = segdet.stored_frames(seg_o)
    assert frames == segdet.stored_frames(seg_m) == segdet.stored_frames(seg_n)
    base_prompts = json.loads((seg_o / "manifest.json").read_text())["prompts"]
    base_labels = set(segdet.merge_labels(np.array(base_prompts), sd.class_merges).tolist())
    res = Counter()
    lost, gained, sup_cls = [], [], Counter()
    kept_keys_old, kept_keys_new_base = {}, {}
    for f in frames:
        po, pm, pn = frame_file(seg_o, f), frame_file(seg_m, f), frame_file(seg_n, f)
        ok_b, ok_n, na = raw_identity(po, pm, pn)
        res["frames"] += 1
        res["raw_base_identical"] += ok_b
        res["raw_new_identical"] += ok_n
        raw_o, idx_o = pipeline_convert(po, sd)[:2]
        raw_m, idx_m, stored_m, in_file_m = pipeline_convert(pm, sd)
        full, restr, supp, info = replica(stored_m, in_file_m, sd, lambda i, n_base=na: i < n_base)
        res["replica_full_equal_pipeline"] += full == sorted(idx_m)
        b_old = sorted(idx_o)
        b_new = sorted(i for i in idx_m if i < na)
        b_restr = sorted(i for i in restr if i < na)
        res["restricted_base_equal_old"] += b_restr == b_old
        for m, i in zip(raw_o, idx_o, strict=False):
            kept_keys_old[key_of(f, m)] = i
        for m, i in zip(raw_m, idx_m, strict=False):
            if i < na:
                kept_keys_new_base[key_of(f, m)] = i
        for i in sorted(set(b_old) - set(b_new)):
            s = supp.get(i)
            lost.append(
                {
                    "frame": f,
                    "idx": i,
                    "label": info[i]["label"],
                    "score": info[i]["score"],
                    "by_label": s and s["by_label"],
                    "by_base": s and s["by_base"],
                    "iou": s and s["iou"],
                }
            )
            sup_cls[(info[i]["label"], s["by_label"] if s else None)] += 1
        for i in sorted(set(b_new) - set(b_old)):
            s = supp.get(i)
            gained.append({"frame": f, "idx": i, "label": info[i]["label"]})
    # lifted detections
    all_o, base_o = det_keys(rd_o / "detections.npz", base_labels)
    all_n, base_n = det_keys(rd_n / "detections.npz", base_labels)
    n_base_o = sum(len(v) for v in base_o.values())
    n_base_n = sum(len(v) for v in base_n.values())
    lost_keys = {k for k, i in kept_keys_old.items() if k not in kept_keys_new_base}
    gained_keys = {k for k in kept_keys_new_base if k not in kept_keys_old}
    only_o = set(base_o) - set(base_n)
    only_n = set(base_n) - set(base_o)
    common = set(base_o) & set(base_n)
    pts_equal = all(
        len(base_o[k]) == len(base_n[k])
        and all(np.array_equal(a[1], b[1]) for a, b in zip(base_o[k], base_n[k], strict=False))
        for k in common
    )
    lifted_lost = Counter(k[1] for k in lost_keys if k in base_o)
    lifted_gained = Counter(k[1] for k in gained_keys if k in base_n)
    out = {
        "scene": scene,
        "counts": dict(res),
        "base_masks_old": len(kept_keys_old),
        "base_masks_new": len(kept_keys_new_base),
        "n_lost_masks": len(lost),
        "n_gained_masks": len(gained),
        "lost_suppressor_is_new_class": sum(1 for x in lost if x["by_base"] is False),
        "lost_suppressor_is_base": sum(1 for x in lost if x["by_base"] is True),
        "lost_no_suppressor": sum(1 for x in lost if x["by_label"] is None),
        "lost_by_class_and_suppressor": {f"{a} <- {b}": c for (a, b), c in sup_cls.most_common()},
        "gained_by_class": dict(Counter(x["label"] for x in gained)),
        "lifted": {
            "base_old": n_base_o,
            "base_new": n_base_n,
            "old_keys_subset_of_kept_masks": set(base_o) <= set(kept_keys_old),
            "new_keys_subset_of_kept_masks": set(base_n) <= set(kept_keys_new_base),
            "only_old_subset_of_lost": only_o <= lost_keys,
            "only_new_subset_of_gained": only_n <= gained_keys,
            "n_only_old": sum(len(base_o[k]) for k in only_o),
            "n_only_new": sum(len(base_n[k]) for k in only_n),
            "points_equal_on_common": pts_equal,
            "lifted_lost_by_class": dict(lifted_lost),
            "lifted_gained_by_class": dict(lifted_gained),
            "lost_masks_not_lifted_in_old": sum(1 for k in lost_keys if k not in base_o),
        },
        "seconds": round(time.time() - t0, 1),
    }
    return out


def main() -> None:
    out_dir = POSTHOC / "n14/verify_b"
    out_dir.mkdir(parents=True, exist_ok=True)
    shown = ("scene", "counts", "n_lost_masks", "n_gained_masks", "lost_suppressor_is_new_class",
             "lost_suppressor_is_base", "lost_no_suppressor", "lifted", "seconds")  # fmt: skip
    for s in sys.argv[1:]:
        r = job(s)
        (out_dir / f"mech_{s}.json").write_text(json.dumps(r, indent=1))
        print(json.dumps({k: r[k] for k in shown}), flush=True)


if __name__ == "__main__":
    main()
