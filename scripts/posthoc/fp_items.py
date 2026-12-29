"""Merge the seed-level false positives (FPs) of the 47 held-out scenes into items and render their crops.

2,336 seed-level FPs (tau 0.25 m, class-aware, seeds 0-2, both models) become 767 items: same scene, model and
predicted class, centroids within 5 cm (single linkage). Serves report section 4.11 ("the full adjudication")
and notebook 13 (amendment 1).

Usage:
    python fp_items.py collect            writes a13/fp_full/items_all.json (merged items and counts)
    python fp_items.py scene <scene>...   writes a13/fp_full/scene/<scene>.json and a13/fp_full/png/*.png

Reads configs/held_out_b3.json; from the pipeline outputs the runs and masks (a12/, a11/ and the outputs
root), the GT graphs and pose_quality; and, for `scene`, the ScanNet++ scene (mesh, annotations, COLMAP
model, iPhone RGB). The crops show ScanNet++ imagery and stay outside the repository.
"""

from __future__ import annotations

import csv
import glob
import json
import sys
import textwrap
import time
from pathlib import Path

import cv2
import numpy as np
from paths import DATA, OUTPUTS, POSTHOC, REPO
from scipy.spatial import cKDTree

OUT = POSTHOC / "a13/fp_full"
A12, A11 = OUTPUTS / "a12", OUTPUTS / "a11"
MODELS = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}
SHORT = {"sam3": "sam3", "gdino_sam2": "gdino"}
EVAL = ["0d2ee665be", "9071e139d9"]
EXT = ["7b6477cb95", "3864514494", "5eb31827b7", "3db0a1c8f3", "27dd4da69e"]
TAU, NEAR, DEDUP = "0.25", 0.5, 0.05
# instance id -> annotation label of the scene being processed (set by cmd_scene)
LABEL_OF: dict[int, str] = {}


def held_out_scenes():
    """All 47 scenes in the order used, and the report block of each."""
    large = jl(REPO / "configs/held_out_b3.json")["order"]
    block = {**{s: "large" for s in large}, **{s: "evaluation" for s in EVAL}, **{s: "extended" for s in EXT}}
    return large + EVAL + EXT, block


def jl(p):
    with Path(p).open() as fh:
        return json.load(fh)


def dump(obj, p, **kwargs):
    with Path(p).open("w") as fh:
        json.dump(obj, fh, **kwargs)


def run_dir(scene, model):
    _, block = held_out_scenes()
    root = {"large": A12, "evaluation": OUTPUTS, "extended": A11}[block[scene]]
    d = glob.glob(f"{root}/runs/{scene}_{model}_iphone_*")  # noqa: PTH207
    assert len(d) == 1 and d[0].endswith(MODELS[model]), d
    return Path(d[0])


def gt_path(scene):
    p = A12 / f"gt_graphs/{scene}.json"
    _, block = held_out_scenes()
    return p if block[scene] == "large" else OUTPUTS / f"gt_graphs/{scene}.json"


def seg_dir(m, scene):
    for r in (A12, OUTPUTS):
        p = r / f"seg/{m}/{scene}"
        if p.exists():
            return p
    raise FileNotFoundError((m, scene))


def cmd_collect():
    OUT.mkdir(parents=True, exist_ok=True)
    scenes, block = held_out_scenes()
    items, counts = [], {}
    for scene in scenes:
        for m in MODELS:
            d = run_dir(scene, m)
            rows = []
            for seed in (0, 1, 2):
                s = d / f"removal/{seed}"
                fps = jl(s / "matches.json")[TAU]["class_aware"]["fp"]
                g = {n["id"]: n for n in jl(s / "g_out.json")["nodes"]}
                ins = {v: int(k) for k, v in jl(s / "associations.json")["inserted_as"].items()}
                for r in fps:
                    n = g[r["pred_id"]]
                    rows.append(
                        {
                            "seed": seed,
                            "node": r["pred_id"],
                            "object_id": ins[r["pred_id"]],
                            "pred_class": n["label"],
                            "score": n["confidence"],
                            "centroid": n["centroid"],
                            "scorer_fp_type": r["type"],
                            "scorer_fp_of": r["of"],
                        }
                    )
            n_before = len(rows)
            # single-linkage within the same class, centroid distance <= 5 cm
            par = list(range(len(rows)))

            def find(i, par=par):
                while par[i] != i:
                    par[i] = par[par[i]]
                    i = par[i]
                return i

            for cls in {r["pred_class"] for r in rows}:
                idx = [i for i, r in enumerate(rows) if r["pred_class"] == cls]
                C = np.array([rows[i]["centroid"] for i in idx])
                for a, b in cKDTree(C).query_pairs(DEDUP):
                    par[find(idx[a])] = find(idx[b])
            groups = {}
            for i in range(len(rows)):
                groups.setdefault(find(i), []).append(i)
            cl = []
            for g_ in groups.values():
                mem = [rows[i] for i in g_]
                rep = sorted(mem, key=lambda r: (-r["score"], r["seed"], r["node"]))[0]
                C = np.array([r["centroid"] for r in mem])
                diam = float(max((np.linalg.norm(a - b) for a in C for b in C), default=0.0))
                cl.append(
                    {
                        "scene": scene,
                        "block": block[scene],
                        "model": m,
                        "pred_class": rep["pred_class"],
                        "rep": rep,
                        "members": mem,
                        "cluster_diameter_m": round(diam, 4),
                    }
                )
            cl.sort(key=lambda c: (c["pred_class"], [round(x, 3) for x in c["rep"]["centroid"]]))
            for k, c in enumerate(cl):
                c["fp_id"] = f"{SHORT[m]}_{scene}_{k:03d}"
            items += cl
            counts[f"{scene}|{m}"] = {
                "before": n_before,
                "after": len(cl),
                "per_seed": [sum(r["seed"] == s for r in rows) for s in (0, 1, 2)],
            }
    dump(
        {
            "scenes": scenes,
            "dedup_rule": (
                f"same scene, model, predicted class; single-linkage centroid distance <= {DEDUP} m; "
                "rep = highest score (ties: lowest seed)"
            ),
            "counts": counts,
            "items": items,
        },
        OUT / "items_all.json",
    )
    for b in ("large", "evaluation", "extended"):
        for m in MODELS:
            ks = [v for k, v in counts.items() if block[k.split("|")[0]] == b and k.endswith("|" + m)]
            print(
                b,
                m,
                "before",
                sum(v["before"] for v in ks),
                "after",
                sum(v["after"] for v in ks),
                "max diam",
                max([c["cluster_diameter_m"] for c in items if c["block"] == b and c["model"] == m] or [0]),
            )


def top(counter, n=5):
    return [[k, int(v)] for k, v in sorted(counter.items(), key=lambda kv: -kv[1])[:n]]


def count_labels(sel, vid):
    c = {}
    for i, n in zip(*np.unique(vid[sel], return_counts=True), strict=False):
        c["none" if i < 0 else f"{LABEL_OF.get(int(i), '?')}#{int(i)}"] = int(n)
    return c


def build_record(it, d, gt, removed_by_seed, vocab_map, V, vid, tree, fused):
    rep = it["rep"]
    seed = rep["seed"]
    s0 = d / f"removal/{seed}"
    g_out = {n["id"]: n for n in jl(s0 / "g_out.json")["nodes"]}
    node = g_out[rep["node"]]
    oid = rep["object_id"]
    fo = fused[oid]
    par = jl(s0 / "parents.json")["parents"].get(str(oid), {})
    origin = jl(s0 / "failures.json")["by_tau"][TAU]["fp_origin"]["per_pred"].get(rep["node"])
    c = np.array(node["centroid"])
    ctr, size = np.array(node["bbox_3d"]["center"]), np.array(node["bbox_3d"]["size"])
    lo, hi = ctr - size / 2, ctr + size / 2
    near = []
    for t in gt:
        dist = float(np.linalg.norm(np.array(t["centroid"]) - c))
        if dist <= NEAR:
            raw = t.get("raw_label", t["label"])
            rs = [s for s in (0, 1, 2) if t["id"] in removed_by_seed[s]]
            near.append(
                {
                    "id": t["id"],
                    "label": raw,
                    "vocab_class": vocab_map.get(raw) or vocab_map.get(t["label"]),
                    "distance": round(dist, 3),
                    "removed_in_seeds": rs,
                    "status": f"removed in seeds {rs}" if rs else "remaining (never removed)",
                    "bbox_size": [round(x, 3) for x in t["bbox_3d"]["size"]],
                }
            )
    near.sort(key=lambda r: r["distance"])
    inside = (lo - 0.03 <= V).all(1) & (hi + 0.03 >= V).all(1)
    ballmask = np.zeros(len(V), bool)
    ballmask[np.array(tree.query_ball_point(c, 0.15), dtype=int)] = True
    under = (
        (V[:, 0] >= lo[0] - 0.02)
        & (V[:, 0] <= hi[0] + 0.02)
        & (V[:, 1] >= lo[1] - 0.02)
        & (V[:, 1] <= hi[1] + 0.02)
        & (V[:, 2] >= lo[2] - 0.15)
        & (V[:, 2] <= lo[2] + 0.03)
    )
    dn, vi = tree.query(c)
    mesh = {
        "inside_bbox_pm3cm": top(count_labels(inside, vid)),
        "within_15cm": top(count_labels(ballmask, vid)),
        "under_footprint": top(count_labels(under, vid)),
        "nearest_vertex": [LABEL_OF.get(int(vid[vi]), "none") + f"#{int(vid[vi])}", round(float(dn), 3)],
    }
    for key in ("inside_bbox_pm3cm", "within_15cm", "under_footprint"):
        if mesh[key]:
            mesh["summary"] = f"{mesh[key][0][0]} ({key})"
            break
    else:
        mesh["summary"] = f"{mesh['nearest_vertex'][0]} (nearest vertex, {mesh['nearest_vertex'][1]} m)"
    return {
        "fp_id": it["fp_id"],
        "scene": it["scene"],
        "block": it["block"],
        "model": it["model"],
        "predicted_class": node["label"],
        "score": round(node["confidence"], 4),
        "support_ratio": fo.get("support_ratio"),
        "frames_detected": fo.get("n_frames_detected"),
        "frames_expected": fo.get("n_frames_expected"),
        "n_detections": node.get("n_detections"),
        "n_points": fo["n_points"],
        "centroid": [round(float(x), 3) for x in c],
        "bbox_size": [round(x, 3) for x in size],
        "rep_seed": seed,
        "rep_node": rep["node"],
        "rep_object_id": oid,
        "cluster_diameter_m": it["cluster_diameter_m"],
        "fp_members": [
            {
                "seed": r["seed"],
                "node": r["node"],
                "object_id": r["object_id"],
                "score": round(r["score"], 4),
                "scorer_fp_type": r["scorer_fp_type"],
                "scorer_fp_of": r["scorer_fp_of"],
            }
            for r in sorted(it["members"], key=lambda r: (r["seed"], r["node"]))
        ],
        "seeds_with_fp": sorted({r["seed"] for r in it["members"]}),
        "fp_origin_diag": origin,
        "label_votes": fo.get("label_votes"),
        "predicted_anchor": par.get("anchor_id"),
        "predicted_relation": par.get("relation"),
        "nearest_gt_within_0.5m": near,
        "mesh": mesh,
    }


def pick_views(cands, kept):
    pool = [r for r in cands if kept is None or r[0] in kept] or cands
    v1 = max(pool, key=lambda r: r[1])
    out = [v1]
    for gap in (100, 30, 1):
        rest = [r for r in pool if abs(r[0] - v1[0]) >= gap and r is not v1]
        if rest:
            out.append(max(rest, key=lambda r: r[1]))
            break
    return out


def outline(img, mask, colour, th):
    if mask.any():
        cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(img, cs, -1, colour, th)


def bbox(mask):
    ys, xs = np.nonzero(mask)
    return xs.min(), ys.min(), xs.max(), ys.max()


def make_panel(rgb, pm, gm, lines, out=512):
    h, w = pm.shape
    x0, y0, x1, y1 = bbox(pm)
    if gm is not None and gm.sum() >= 30:
        gx0, gy0, gx1, gy1 = bbox(gm)
        ux0, uy0, ux1, uy1 = min(x0, gx0), min(y0, gy0), max(x1, gx1), max(y1, gy1)
        if max(ux1 - ux0, uy1 - uy0) * 1.6 > 1000:
            ux0, uy0, ux1, uy1 = x0, y0, x1, y1
    else:
        gm = None
        ux0, uy0, ux1, uy1 = x0, y0, x1, y1
    side = int(min(max(2.4 * max(ux1 - ux0 + 1, uy1 - uy0 + 1), 320), h, w))
    cx, cy = (ux0 + ux1) / 2, (uy0 + uy1) / 2
    cx0 = int(np.clip(cx - side / 2, 0, w - side))
    cy0 = int(np.clip(cy - side / 2, 0, h - side))
    sl = (slice(cy0, cy0 + side), slice(cx0, cx0 + side))
    img = cv2.resize(rgb[sl], (out, out), interpolation=cv2.INTER_AREA)

    def rs(m):
        return cv2.resize(m[sl].astype(np.uint8), (out, out), interpolation=cv2.INTER_NEAREST) > 0

    if gm is not None:
        outline(img, rs(gm), (40, 230, 40), 2)
    outline(img, rs(pm), (255, 30, 30), 2)
    wrapped = [w_ for ln in lines for w_ in textwrap.wrap(ln, 66)]
    bar = np.full((17 * len(wrapped) + 8, out, 3), 255, np.uint8)
    for k, t in enumerate(wrapped):
        cv2.putText(bar, t, (4, 16 + 17 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.41, (0, 0, 0), 1, cv2.LINE_AA)
    return cv2.cvtColor(np.concatenate([img, bar], 0), cv2.COLOR_RGB2BGR)


def cmd_scene(scenes):
    global LABEL_OF
    from scene_graph_c.classes import load_gt_class_map
    from scene_graph_c.lifting import rescale_intrinsics
    from scene_graph_c.render import build_render_scene, face_instance_ids, load_scene_mesh, render_depth_and_ids
    from scene_graph_c.scannetpp import iter_rgb_frames, load_colmap, scene_paths
    from scene_graph_c.segdet import downsample_masks
    from scene_graph_c.segment import load_detections

    allit = jl(OUT / "items_all.json")["items"]
    (OUT / "png").mkdir(exist_ok=True)
    (OUT / "scene").mkdir(exist_ok=True)
    _, gcm = load_gt_class_map()
    for scene in scenes:
        t0 = time.time()
        todo = [it for it in allit if it["scene"] == scene]
        if not todo:
            continue
        paths = scene_paths(DATA / "data", scene)
        V, F, vid, vlab = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
        vid = np.asarray(vid)
        LABEL_OF = {int(i): str(vlab[vid == i][0]) for i in np.unique(vid)}
        tree = cKDTree(V)
        gtg = jl(gt_path(scene))
        gt = [n for n in gtg["nodes"] if n["level"] == "thing"]
        pq = A12 / f"pose_quality/{scene}.csv"
        if not pq.exists():
            pq = OUTPUTS / f"pose_quality/{scene}.csv"
        kept = None
        if pq.exists():
            with pq.open() as fh:
                kept = {int(r["frame"]) for r in csv.DictReader(fh) if float(r["depth_med_cm"]) <= 6.0}
        cam, poses = load_colmap(paths.colmap)
        rs = build_render_scene(V, F, face_instance_ids(F, vid))
        recs, jobs = [], {}
        for m in MODELS:
            items = [it for it in todo if it["model"] == m]
            if not items:
                continue
            d = run_dir(scene, m)
            removed_by_seed = {s: set(jl(d / f"removal/{s}/removed.json")["removed_ids"]) for s in (0, 1, 2)}
            assert len(gt) == jl(d / "removal/0/removed.json")["n_things_gt"], (scene, len(gt))
            fused = {o["id"]: o for o in jl(d / "fused_objects.json")["objects"]}
            det = np.load(d / "detections.npz")
            fp = np.load(d / "fused_points.npz")
            dframe, dlabel, dscore, dnpx, doff, dpts = (
                det["frame"],
                det["label"],
                det["score"],
                det["n_pixels"],
                det["offsets"],
                det["points"],
            )
            for it in items:
                rec = build_record(it, d, gt, removed_by_seed, gcm, V, vid, tree, fused)
                rec["views"] = []
                rec["crop_problem"] = None
                try:
                    oid = rec["rep_object_id"]
                    fo = fused[oid]
                    i = int(np.flatnonzero(fp["object_id"] == oid)[0])
                    otree = cKDTree(fp["points"][fp["offsets"][i] : fp["offsets"][i + 1]])
                    fr = set(fo["frames"])
                    best = {}
                    rule = None
                    for relax in (0, 1):
                        thr, frac = (0.02, 0.5) if relax == 0 else (0.05, 0.3)
                        for j in np.flatnonzero((dlabel == fo["label"]) & np.isin(dframe, list(fr))):
                            pts = dpts[doff[j] : doff[j + 1]]
                            if len(pts) == 0:
                                continue
                            pts = pts[:: max(1, len(pts) // 300)]
                            if (otree.query(pts)[0] <= thr).mean() >= frac:
                                f = int(dframe[j])
                                if f not in best or dnpx[j] > best[f][1]:
                                    best[f] = (f, int(dnpx[j]), int(j))
                        if best:
                            rule = ["points>=50%within2cm", "points>=30%within5cm"][relax]
                            break
                    rec["member_rule"] = rule
                    rec["n_member_frames"] = len(best)
                    views = pick_views(list(best.values()), kept) if best else []
                    for vn, (f, npx, j) in enumerate(views, 1):
                        rv = {
                            "view": vn,
                            "frame": f,
                            "mask_px_depthres": npx,
                            "det_score": round(float(dscore[j]), 4),
                            "pose_ok": None if kept is None else f in kept,
                            "frame_gap_to_view1": abs(f - views[0][0]),
                            "png_server": str(OUT / f"png/{rec['fp_id']}_v{vn}.png"),
                        }
                        rec["views"].append(rv)
                        jobs.setdefault(f, []).append((rec, rv, m, int(j), float(dscore[j]), npx))
                    if not views:
                        rec["crop_problem"] = "no member detections"
                except Exception as e:
                    rec["crop_problem"] = f"select: {type(e).__name__}: {e}"
                recs.append(rec)
        for f, lst in sorted(jobs.items()):
            try:
                rgb = dict(iter_rgb_frames(paths.rgb, {f}))[f]
            except Exception as e:
                for _rec, rv, *_ in lst:
                    rv["error"] = f"rgb: {e}"
                continue
            ids = None
            for rec, rv, m, _j, sc, npx in lst:
                try:
                    z = seg_dir(m, scene) / f"frame_{f:06d}.npz"
                    fd = load_detections(z, min_score=sc - 1e-4)
                    cand = [
                        k
                        for k in range(len(fd.scores))
                        if float(fd.scores[k]) == sc or abs(float(fd.scores[k]) - sc) < 1e-5
                    ]
                    hit = [k for k in cand if int(downsample_masks(fd.masks[k : k + 1]).sum()) == npx]
                    rv["mask_match"] = "score+npx" if hit else "score_only"
                    k = (hit or cand)[0]
                    pm = fd.masks[k]
                    assert pm.shape == rgb.shape[:2], (pm.shape, rgb.shape)
                    near = rec["nearest_gt_within_0.5m"]
                    gm, gtxt = None, "none within 0.5 m"
                    if near:
                        if ids is None:
                            K = (
                                rescale_intrinsics(cam.K, cam.width, cam.height, rgb.shape[1], rgb.shape[0])
                                if (cam.width, cam.height) != rgb.shape[1::-1]
                                else cam.K
                            )
                            _, ids = render_depth_and_ids(
                                rs, K, poses[f"frame_{f:06d}.jpg"], rgb.shape[1], rgb.shape[0]
                            )
                        n0 = near[0]
                        gm = ids == int(n0["id"].split("_")[1])
                        rv["gt_outline_px"] = int(gm.sum())
                        gtxt = (
                            f"{n0['label']} {n0['id']} {n0['distance']} m {n0['status']} "
                            f"(green{'' if gm.sum() >= 30 else ', not visible here'})"
                        )
                    sr = rec["support_ratio"]
                    lines = [
                        f"{rec['fp_id']} | {m} | class {rec['predicted_class']} | score {rec['score']} | "
                        f"support {None if sr is None else round(sr, 2)} "
                        f"({rec['frames_detected']}/{rec['frames_expected']})",
                        f"view {rv['view']}/{len(rec['views'])} frame {f}, mask {npx}px (red) | "
                        f"centroid {rec['centroid']}",
                        f"nearest GT: {gtxt}",
                        f"mesh: {rec['mesh']['summary']}; under: {rec['mesh']['under_footprint'][:2]}",
                    ]
                    cv2.imwrite(rv["png_server"], make_panel(rgb, pm, gm, lines))
                    rv["ok"] = True
                except Exception as e:
                    rv["ok"] = False
                    rv["error"] = f"{type(e).__name__}: {e}"
        for rec in recs:
            if rec["crop_problem"] is None and not rec["views"]:
                rec["crop_problem"] = "no views"
            elif rec["crop_problem"] is None and not any(v.get("ok") for v in rec["views"]):
                rec["crop_problem"] = "all views failed: " + "; ".join(str(v.get("error")) for v in rec["views"])
        dump(recs, OUT / f"scene/{scene}.json", indent=1)
        print(scene, len(recs), "items", len(jobs), "frames", f"{time.time() - t0:.0f}s", flush=True)


def main():
    c = sys.argv[1]
    cmd_collect() if c == "collect" else cmd_scene(sys.argv[2:])


if __name__ == "__main__":
    main()
