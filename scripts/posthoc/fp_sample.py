"""Draw the declared sample of seed-0 false positives (FPs) and render two crops per sampled item.

The sample is 120 FPs per model (tau 0.25 m, class-aware, seed 0, large held-out set), drawn with
numpy.random.default_rng(2026). Serves report section 4.11 ("the declared sample") and notebook 13 (part B2).

Usage:
    python fp_sample.py sample            writes a13/fp_prep/{fps_all.json,sample.json}
    python fp_sample.py scene <scene>...  writes a13/fp_prep/scene/<scene>.json and a13/fp_prep/png/*.png
    python fp_sample.py assemble          writes a13/fp_prep/records.json

Reads configs/held_out_b3.json; from the pipeline outputs a12/runs, a12/gt_graphs, a12/seg and pose_quality;
and, for `scene`, the ScanNet++ scene (mesh, annotations, COLMAP model, iPhone RGB). A scene whose JSON
already exists is skipped. The crops show ScanNet++ imagery and stay outside the repository.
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

OUT = POSTHOC / "a13/fp_prep"
A12 = OUTPUTS / "a12"
MODELS = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}
SHORT = {"sam3": "sam3", "gdino_sam2": "gdino"}
TAU, SEED, N_SAMPLE, RNG_SEED, NEAR = "0.25", 0, 120, 2026, 0.5
# instance id -> annotation label of the scene being processed (set by cmd_scene)
LABEL_OF: dict[int, str] = {}


def run_dir(scene, model):
    d = glob.glob(f"{A12}/runs/{scene}_{model}_iphone_*")  # noqa: PTH207
    assert len(d) == 1 and d[0].endswith(MODELS[model]), d
    return Path(d[0])


def jl(p):
    with Path(p).open() as fh:
        return json.load(fh)


def dump(obj, p, **kwargs):
    with Path(p).open("w") as fh:
        json.dump(obj, fh, **kwargs)


def cmd_sample():
    OUT.mkdir(parents=True, exist_ok=True)
    allfps = {m: [] for m in MODELS}
    seed_sums = {m: 0 for m in MODELS}
    for scene in jl(REPO / "configs/held_out_b3.json")["order"]:
        for m in MODELS:
            d = run_dir(scene, m)
            for seed in (0, 1, 2):
                mt = jl(d / f"removal/{seed}/matches.json")[TAU]["class_aware"]
                seed_sums[m] += len(mt["fp"])
                if seed == SEED:
                    for r in mt["fp"]:
                        allfps[m].append(
                            {"scene": scene, "node": r["pred_id"], "scorer_type": r["type"], "scorer_of": r["of"]}
                        )
    sample = {}
    for m in MODELS:
        lst = sorted(allfps[m], key=lambda r: (r["scene"], r["node"]))  # literal string sort of the node id
        rng = np.random.default_rng(RNG_SEED)
        idx = [int(i) for i in rng.choice(len(lst), size=N_SAMPLE, replace=False)]
        sample[m] = {
            "n_seed0_fps": len(lst),
            "n_all_seeds_fps": seed_sums[m],
            "draw": idx,
            "items": [lst[i] | {"index": i} for i in idx],
        }
        print(m, "seed0 FPs", len(lst), "all seeds", seed_sums[m])
    dump({m: {"n": len(v)} for m, v in allfps.items()} | {"all": allfps}, OUT / "fps_all.json")
    dump(
        {
            "rng": (
                f"numpy.random.default_rng({RNG_SEED}) fresh per model; rng.choice(n, {N_SAMPLE}, replace=False) "
                "on list sorted by (scene, node id string)"
            ),
            "tau": TAU,
            "seed": SEED,
            "models": sample,
        },
        OUT / "sample.json",
        indent=1,
    )


def top(counter, n=5):
    return [[k, int(v)] for k, v in sorted(counter.items(), key=lambda kv: -kv[1])[:n]]


def count_labels(sel, vid):
    c = {}
    for i, n in zip(*np.unique(vid[sel], return_counts=True), strict=False):
        lab = "none" if i < 0 else f"{LABEL_OF.get(int(i), '?')}#{int(i)}"
        c[lab] = int(n)
    return c


def build_record(base, m, scene, d, gt, removed, vocab_map, V, vid, tree, fused):
    s0 = d / f"removal/{SEED}"
    g_out = {n["id"]: n for n in jl(s0 / "g_out.json")["nodes"]}
    node = g_out[base["node"]]
    ins = {v: int(k) for k, v in jl(s0 / "associations.json")["inserted_as"].items()}
    oid = ins[base["node"]]
    fo = fused[oid]
    par = jl(s0 / "parents.json")["parents"].get(str(oid), {})
    origin = jl(s0 / "failures.json")["by_tau"][TAU]["fp_origin"]["per_pred"].get(base["node"])
    c = np.array(node["centroid"])
    ctr, size = np.array(node["bbox_3d"]["center"]), np.array(node["bbox_3d"]["size"])
    lo, hi = ctr - size / 2, ctr + size / 2
    near = []
    for t in gt:
        dist = float(np.linalg.norm(np.array(t["centroid"]) - c))
        if dist <= NEAR:
            raw = t.get("raw_label", t["label"])
            near.append(
                {
                    "id": t["id"],
                    "label": raw,
                    "vocab_class": vocab_map.get(raw) or vocab_map.get(t["label"]),
                    "distance": round(dist, 3),
                    "status": "removed" if t["id"] in removed else "remaining",
                    "bbox_size": [round(x, 3) for x in t["bbox_3d"]["size"]],
                }
            )
    near.sort(key=lambda r: r["distance"])
    inside = (lo - 0.03 <= V).all(1) & (hi + 0.03 >= V).all(1)
    ball = np.array(tree.query_ball_point(c, 0.15), dtype=int)
    ballmask = np.zeros(len(V), bool)
    ballmask[ball] = True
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
        "fp_id": f"{SHORT[m]}_{scene}_{base['node']}",
        "scene": scene,
        "model": m,
        "node": base["node"],
        "object_id": oid,
        "predicted_class": node["label"],
        "score": round(node["confidence"], 4),
        "support_ratio": fo.get("support_ratio"),
        "frames_detected": fo.get("n_frames_detected"),
        "frames_expected": fo.get("n_frames_expected"),
        "n_detections": node.get("n_detections"),
        "n_points": fo["n_points"],
        "centroid": [round(float(x), 3) for x in c],
        "bbox_size": [round(float(x), 3) for x in size],
        "scorer_fp_type": base["scorer_type"],
        "scorer_fp_of": base["scorer_of"],
        "fp_origin_diag": origin,
        "diag_instance_ids": fo.get("instance_ids"),
        "label_votes": fo.get("label_votes"),
        "predicted_anchor": par.get("anchor_id"),
        "predicted_relation": par.get("relation"),
        "nearest_gt_within_0.5m": near,
        "mesh": mesh,
        "sample_index": base["index"],
    }


def pick_views(cands, kept):
    """cands: list of (frame, n_pixels, det_index) one per frame. Returns up to 2 (view, gap)."""
    cands = sorted(cands, key=lambda r: (-(r[0] in kept) if kept is not None else 0, -r[1]))
    # largest mask among pose-ok frames; fall back to all frames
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
    side = int(min(max(2.4 * max(ux1 - ux0 + 1, uy1 - uy0 + 1), 320), h))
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

    sample = jl(OUT / "sample.json")
    (OUT / "png").mkdir(exist_ok=True)
    (OUT / "scene").mkdir(exist_ok=True)
    _, gcm = load_gt_class_map()
    for scene in scenes:
        t0 = time.time()
        todo = [(m, b) for m in MODELS for b in sample["models"][m]["items"] if b["scene"] == scene]
        if not todo or (OUT / f"scene/{scene}.json").exists():
            continue
        paths = scene_paths(DATA / "data", scene)
        V, F, vid, vlab = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
        vid = np.asarray(vid)
        LABEL_OF = {int(i): str(vlab[vid == i][0]) for i in np.unique(vid)}
        tree = cKDTree(V)
        gtg = jl(A12 / f"gt_graphs/{scene}.json")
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
        recs, jobs = [], {}  # jobs: frame -> list of (rec, view_no, det_row)
        for m in MODELS:
            items = [b for mm, b in todo if mm == m]
            if not items:
                continue
            d = run_dir(scene, m)
            removed = set(jl(d / "removal/0/removed.json")["removed_ids"])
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
            for b in items:
                rec = build_record(b, m, scene, d, gt, removed, gcm, V, vid, tree, fused)
                oid = rec["object_id"]
                fo = fused[oid]
                i = int(np.flatnonzero(fp["object_id"] == oid)[0])
                otree = cKDTree(fp["points"][fp["offsets"][i] : fp["offsets"][i + 1]])
                fr = set(fo["frames"])
                best = {}
                rule = "points>=50%within2cm"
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
                rec["views"] = []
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
                recs.append(rec)
        # decode + render
        for f, rgb in iter_rgb_frames(paths.rgb, set(jobs)):
            lst = jobs[f]
            ids = None
            for rec, rv, m, _j, sc, npx in lst:
                z = A12 / f"seg/{m}/{scene}/frame_{f:06d}.npz"
                fd = load_detections(z, min_score=sc - 1e-4)
                cand = [
                    k
                    for k in range(len(fd.scores))
                    if abs(float(fd.scores[k]) - sc) < 1e-5 or float(fd.scores[k]) == sc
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
                        _, ids = render_depth_and_ids(rs, K, poses[f"frame_{f:06d}.jpg"], rgb.shape[1], rgb.shape[0])
                    n0 = near[0]
                    gm = ids == int(n0["id"].split("_")[1])
                    rv["gt_outline_px"] = int(gm.sum())
                    gtxt = (
                        f"{n0['label']} {n0['id']} {n0['distance']} m {n0['status'].upper()} "
                        f"(green{'' if gm.sum() >= 30 else ', not visible here'})"
                    )
                lines = [
                    f"{rec['fp_id']} | {m} | class {rec['predicted_class']} | score {rec['score']} | "
                    f"support {None if rec['support_ratio'] is None else round(rec['support_ratio'], 2)} "
                    f"({rec['frames_detected']}/{rec['frames_expected']})",
                    f"view {rv['view']}/{len(rec['views'])} frame {f}, mask {npx}px (red) | centroid {rec['centroid']}",
                    f"nearest GT: {gtxt}",
                    f"mesh: {rec['mesh']['summary']}; "
                    f"under: {', '.join(k for k, _ in rec['mesh']['under_footprint'][:2])}",
                ]
                cv2.imwrite(rv["png_server"], make_panel(rgb, pm, gm, lines))
        dump(recs, OUT / f"scene/{scene}.json", indent=1)
        print(scene, len(recs), "FPs", len(jobs), "frames", f"{time.time() - t0:.0f}s", flush=True)


def cmd_assemble():
    recs = []
    for m in MODELS:
        by = {}
        for p in sorted(glob.glob(str(OUT / "scene/*.json"))):  # noqa: PTH207
            for r in jl(p):
                if r["model"] == m:
                    by[(r["scene"], r["node"])] = r
        for b in jl(OUT / "sample.json")["models"][m]["items"]:
            recs.append(by[(b["scene"], b["node"])])
    dump(recs, OUT / "records.json", indent=1)
    print(len(recs))


def main():
    c = sys.argv[1]
    {"sample": cmd_sample, "assemble": cmd_assemble}.get(c, lambda: cmd_scene(sys.argv[2:]))()


if __name__ == "__main__":
    main()
