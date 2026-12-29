"""Occlusion-aware support ("fix 2"): what-if runs on the selection scenes and the diagnosis half of the large set.

Per (scene, model): re-fusion at k = 1 from the stored run's detections.npz, the k filter, support ratios with the
frozen test and with the fix (support.min_expected_px = segdet.min_mask_px = 20, depth tolerance 0.05 m), then
association, insertion (dummy parents) and scoring (tau 0.25, class-aware) per seed for the variants below. The
prediction-side size rule ("fix 1") drops unmatched objects whose largest box side is >= 0.5 m before insertion.

Needs the pipeline change in scripts/posthoc/support_fix.patch: run it from a copy of the repo on which
``git apply scripts/posthoc/support_fix.patch`` was done.

Usage: python support_fix.py <shard> <n_shards>
Reads: the frozen runs under SGC_OUTPUTS (a12/runs, runs, a8/o/runs, a11/runs) with their masks and GT graphs,
the iPhone depth and COLMAP poses under SGC_DATA, configs/held_out_b3.json.
Writes: SGC_POSTHOC/a13/v2/out/<scene>_<model>.json (an existing file is not recomputed).
Serves: report section 4.11 (fix 2), notebook 13.
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import dataclasses  # noqa: E402
import functools  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402
from multiprocessing import Pool  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from paths import DATA, OUTPUTS, POSTHOC, REPO, recorded  # noqa: E402

import scene_graph_c.support as support_mod  # noqa: E402
from scene_graph_c import segdet  # noqa: E402
from scene_graph_c.association import associate  # noqa: E402
from scene_graph_c.benchmark import sample_removal, score  # noqa: E402
from scene_graph_c.classes import load_gt_class_map  # noqa: E402
from scene_graph_c.detections import iphone_depth_frames, load_detections  # noqa: E402
from scene_graph_c.fusion import fuse_detections  # noqa: E402
from scene_graph_c.insertion import insert  # noqa: E402
from scene_graph_c.pipeline import config_from_dict, matches_by_tau  # noqa: E402
from scene_graph_c.relation import Parent  # noqa: E402
from scene_graph_c.scannetpp import DEPTH_SIZE, depth_intrinsics, frame_index, load_colmap, scene_paths  # noqa: E402
from scene_graph_c.support import support_ratio  # noqa: E402

V2_DIR = POSTHOC / "a13/v2"
HASH = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}
ROOTS = [OUTPUTS / "a12/runs", OUTPUTS / "runs", OUTPUTS / "a8/o/runs", OUTPUTS / "a11/runs"]
TAU = "0.25"
SIZE_CUT = 0.5
DEPTH_TOL = 0.05
SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")


@functools.cache
def diagnosis_scenes() -> tuple[str, ...]:
    """The diagnosis half: the first 20 scenes of the large held-out set's order."""
    order = json.loads((REPO / "configs/held_out_b3.json").read_text())["order"]
    return tuple(order[:20])


@functools.cache
def gt_class_map():
    return load_gt_class_map()[1]


def find_run(scene: str, model: str) -> Path:
    for root in ROOTS:
        hits = [p for p in sorted(root.glob(f"{scene}_{model}_iphone_{HASH[model]}")) if (p / "summary.json").is_file()]
        if hits:
            return hits[0]
    raise FileNotFoundError((scene, model))


def sparse_depth_and_poses(scene: str, frames_stored: list[int], cfg):
    """The used frames (stored npz, COLMAP pose, depth map)."""
    paths = scene_paths(DATA / "data", scene)
    cam, by_name = load_colmap(paths.colmap)
    poses = {frame_index(n): T for n, T in by_name.items()}
    K = depth_intrinsics(cam.K, (cam.width, cam.height), DEPTH_SIZE)
    want = [f for f in frames_stored if f in poses]
    depth = iphone_depth_frames(paths.depth, want, cfg.depth_offset)
    used = [f for f in want if f in depth]
    return {f: depth[f] for f in used}, {f: poses[f] for f in used}, K


def max_side(o) -> float:
    lo, hi = o.bbox
    return float(np.max(np.asarray(hi, float) - np.asarray(lo, float)))


def evaluate(gt, cfg, objects, size_cut: bool) -> dict:
    """Per seed: class-aware tau-0.25 TP/FP/FN, the TP removed ids and the number of size-cut objects."""
    b = cfg.benchmark
    class_map = gt_class_map()
    res = {}
    for seed in b.seeds:
        g_prime, removed = sample_removal(gt, b.fraction, seed)
        assoc = associate(objects, g_prime, cfg.gate, cfg.synonyms, class_map)
        rest = [objects[i] for i in assoc.unmatched]
        n_cut = 0
        if size_cut:
            keep = [o for o in rest if max_side(o) < SIZE_CUT]
            n_cut = len(rest) - len(keep)
            rest = keep
        g_out = insert(g_prime, rest, [Parent(None, None, "none")] * len(rest), assoc.matches, objects)
        sc = score(
            gt, removed, g_prime, g_out, size_edges=b.size_edges, taus=b.taus, gate_g=cfg.score_gate,
            label_map=cfg.synonyms, gt_class_map=class_map, in_vocab_labels=frozenset(class_map),
        )  # fmt: skip
        m = sc["by_tau"][TAU]["class_aware"]
        mt = matches_by_tau(gt, removed, g_prime, g_out, cfg, class_map)[TAU]["class_aware"]
        tp_ids = sorted(t["removed_id"] for t in mt["tp"])
        assert len(tp_ids) == m["tp"] and len(mt["fp"]) == m["fp"], "matches disagree with score"
        res[str(seed)] = {
            "tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "n_removed": len(removed), "n_inserted": len(rest),
            "n_size_cut": n_cut, "tp_ids": tp_ids,
        }  # fmt: skip
    return res


def job(scene: str, model: str) -> dict:
    # never the confirmation half (positions 21-40) or the evaluation scenes
    assert scene in set(SELECTION) | set(diagnosis_scenes()), scene
    t0 = time.time()
    run = find_run(scene, model)
    man = json.loads((run / "manifest.json").read_text())
    cfg = config_from_dict(man["config"])
    gt_path = next(i["path"] for i in man["inputs"] if i["role"] == "gt_graph")
    gt = json.loads(recorded(gt_path).read_text())
    seg_dir = recorded(man["segmentation"]["dir"])
    k = cfg.fusion.k
    # re-fusion at k = 1, then the k filter (fusion._finish_tracks: the k filter is the last step, GridMemo)
    dets = load_detections(run / "detections.npz")
    objs1 = fuse_detections(dets, dataclasses.replace(cfg.fusion, k=1))
    surv = [o for o in objs1 if len(o.frames) >= k]
    surv = [dataclasses.replace(o, id=i) for i, o in enumerate(surv)]
    fo = json.loads((run / "fused_objects.json").read_text())
    ref_objs = fo["objects"] + fo["removed_by_support"]
    check_frames = sorted(tuple(o["frames"]) for o in ref_objs) == sorted(tuple(o.frames) for o in surv)
    t_fuse = time.time() - t0
    depth, poses, K = sparse_depth_and_poses(scene, sorted(segdet.stored_frames(seg_dir)), cfg)
    frames_used = sorted(depth)
    p_old = cfg.support.params()
    sup_new = dataclasses.replace(cfg.support, min_expected_px=cfg.segdet.min_mask_px, expected_depth_tol=DEPTH_TOL)
    p_new = sup_new.params()
    t1 = time.time()
    r_old = [support_ratio(o, frames_used, poses, K, depth, p_old) for o in surv]
    t_old = time.time() - t1
    t1 = time.time()
    r_new = [support_ratio(o, frames_used, poses, K, depth, p_new) for o in surv]
    t_new = time.time() - t1
    # old ratios against the stored ones, paired by (frames, centroid)
    ref_ratio = {}
    for o in ref_objs:
        ref_ratio.setdefault(tuple(o["frames"]), []).append((np.asarray(o["centroid"]), o["support_ratio"]))
    max_dr, n_unpaired = 0.0, 0
    for o, r in zip(surv, r_old, strict=True):
        cands = ref_ratio.get(tuple(o.frames), [])
        if not cands:
            n_unpaired += 1
            continue
        c, rr = min(cands, key=lambda x: float(np.linalg.norm(x[0] - o.centroid)))
        max_dr = max(max_dr, abs(rr - r[0]))

    def kept(ratios, ms):
        sel = [o for o, r in zip(surv, ratios, strict=True) if r[1] >= k and r[0] >= ms]
        return [dataclasses.replace(o, id=i) for i, o in enumerate(sel)]

    ms0 = cfg.support.min_support
    variants = {
        "a_frozen": (r_old, ms0, False),
        "a1_fix1": (r_old, ms0, True),
        "b_fix2": (r_new, ms0, False),
        "c_fix2_fix1": (r_new, ms0, True),
    }
    if model == "sam3":
        for ms in (0.6, 0.7):
            variants[f"c_fix2_fix1_ms{ms}"] = (r_new, ms, True)
            variants[f"b_fix2_ms{ms}"] = (r_new, ms, False)  # descriptive only
    t1 = time.time()
    wi = {}
    for name, (ratios, ms, cut) in variants.items():
        objs = kept(ratios, ms)
        wi[name] = {"min_support": ms, "size_cut": cut, "n_objects": len(objs), "seeds": evaluate(gt, cfg, objs, cut)}
    t_eval = time.time() - t1
    frozen = {}
    for seed in cfg.benchmark.seeds:
        sc = json.loads((run / "removal" / str(seed) / "score.json").read_text())["by_tau"][TAU]["class_aware"]
        frozen[str(seed)] = {"tp": sc["tp"], "fp": sc["fp"], "fn": sc["fn"]}
    repro = all(
        (wi["a_frozen"]["seeds"][s]["tp"], wi["a_frozen"]["seeds"][s]["fp"], wi["a_frozen"]["seeds"][s]["fn"])
        == (frozen[s]["tp"], frozen[s]["fp"], frozen[s]["fn"])
        for s in frozen
    )
    objects = [
        {
            "label": o.label,
            "n_frames": len(o.frames),
            "max_side": round(max_side(o), 4),
            "old": [round(r1[0], 6), r1[1], r1[2]],
            "new": [round(r2[0], 6), r2[1], r2[2]],
            "instance_ids": [int(i) for i in o.instance_ids],
        }  # fmt: skip
        for o, r1, r2 in zip(surv, r_old, r_new, strict=True)
    ]
    return {
        "scene": scene, "model": model, "run": run.name, "k": k, "min_support_frozen": ms0,
        "params_old": dataclasses.asdict(p_old), "params_new": dataclasses.asdict(p_new),
        "n_frames_used": len(frames_used), "n_objs_k1": len(objs1), "n_surv": len(surv),
        "checks": {"fusion_frames_equal_json": check_frames, "max_old_ratio_diff_vs_json": max_dr,
                   "n_unpaired": n_unpaired, "a_frozen_reproduces_frozen_counts": repro},
        "frozen_counts": frozen, "whatif": wi, "objects": objects,
        "seconds": {"fuse": t_fuse, "support_old": t_old, "support_new": t_new, "eval": t_eval,
                    "total": time.time() - t0},
    }  # fmt: skip


def work(a):
    scene, model = a
    out = V2_DIR / "out" / f"{scene}_{model}.json"
    if out.exists():
        return (scene, model, "skip")
    try:
        r = job(scene, model)
        out.write_text(json.dumps(r))
        return (scene, model, f"ok {r['seconds']['total']:.0f}s {r['checks']}")
    except Exception:
        return (scene, model, "FAIL " + traceback.format_exc()[-1500:])


def main() -> None:
    assert Path(support_mod.__file__).is_relative_to(REPO / "src"), support_mod.__file__
    assert hasattr(support_mod, "consistent_pixels"), "apply scripts/posthoc/support_fix.patch first"
    shard, n_shards = int(sys.argv[1]), int(sys.argv[2])
    (V2_DIR / "out").mkdir(parents=True, exist_ok=True)
    jobs = [(s, m) for s in (*SELECTION, *diagnosis_scenes()) for m in ("sam3", "gdino_sam2")]
    big = ("09c1414f1b", "5942004064", "f3d64c30f8", "578511c8a9", "c5439f4607")
    jobs.sort(key=lambda j: (j[0] not in big, j[1] != "sam3"))  # heavy jobs first, spread over the shards
    mine = jobs[shard::n_shards]
    print("jobs", mine, flush=True)
    with Pool(2) as p:
        for r in p.imap_unordered(work, mine):
            print(*r, flush=True)
    print("ALLDONE", flush=True)


if __name__ == "__main__":
    main()
