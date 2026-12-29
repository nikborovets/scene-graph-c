"""Tables of the threshold sweep: pooled precision and recall with scene-bootstrap 95 % intervals, D-6 mean scene F1,
and room-precision bounds from the adjudicated false positives. Standard library only; every input is JSON.

usage: python sweep_table.py <out dir> <adjudicated_members.json> <held_out_b3.json> <dev | conf> <result.json>
       (stored files: POSTHOC/n15/out, POSTHOC/n15/adjudicated_members.json, REPO/configs/held_out_b3.json,
       POSTHOC/n15/result_dev.json and result_conf.json)
reads: the outputs of sweep.py and sweep_members.py, and the scene order
writes: <result.json>
serves: report section 4.12, notebook 15
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

SELECTION = ["cc5237fd77", "acd95847c5", "f9f95681fd"]
FROZEN = {"sam3": "0.7|0.8", "gdino_sam2": "0.4|0.2"}
RADIUS = 0.05
B = 2000


def load_members(path):
    """Adjudicated members by (scene, model, seed, class)."""
    members = {}
    for r in json.loads(Path(path).read_text())["rows"]:
        members.setdefault((r["scene"], r["model"], r["seed"], r["label"]), []).append(r)
    return members


def dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=False)) ** 0.5


def verdict(members, scene, model, seed, fp):
    """Category of the nearest adjudicated member of the same class within RADIUS of ``fp``, else None."""
    best = None
    for m in members.get((scene, model, seed, fp["label"]), []):
        d = dist(m["centroid"], fp["centroid"])
        if d <= RADIUS and (best is None or d < best[0]):
            best = (d, m["category"])
    return None if best is None else best[1]


def one_to_one(members, scene, model, seed, fps):
    """Sensitivity: each adjudicated member is inherited by at most one FP (greedy, nearest pair first)."""
    pairs = []
    for i, fp in enumerate(fps):
        for k, m in enumerate(members.get((scene, model, seed, fp["label"]), [])):
            d = dist(m["centroid"], fp["centroid"])
            if d <= RADIUS:
                pairs.append((d, i, (fp["label"], k), m["category"]))
    used_fp, used_m, out = set(), set(), []
    for _d, i, k, c in sorted(pairs):
        if i in used_fp or k in used_m:
            continue
        used_fp.add(i)
        used_m.add(k)
        out.append((fps[i], c))
    return out


def mean_defined(scenes, per):
    """Notebook 13's convention: scenes whose seed F1 is undefined at every seed are left out (not counted 0)."""
    return sum(per[s][3] for s in scenes) / len(scenes) if scenes else None


def f1(tp, fp, fn):
    d = 2 * tp + fp + fn
    return 2 * tp / d if d else None


def pooled_counts(per, scenes):
    tp = sum(per[s][0] for s in scenes)
    fp = sum(per[s][1] for s in scenes)
    fn = sum(per[s][2] for s in scenes)
    return tp, fp, fn


def interval(v):
    """95 % percentile interval of sorted bootstrap values."""
    return [v[int(0.025 * len(v))], v[min(len(v) - 1, int(0.975 * len(v)))]]


def main() -> None:
    out_dir, members_p, b3_p, which, res_p = sys.argv[1:6]
    b3 = json.loads(Path(b3_p).read_text())["order"]
    scenes = SELECTION + b3[:20] if which == "dev" else b3[20:40]
    large_set = set(b3)
    members = load_members(members_p)

    result = {"which": which, "scenes": scenes, "radius_m": RADIUS, "bootstrap": B, "models": {}}
    for model in ("sam3", "gdino_sam2"):
        data = {s: json.loads((Path(out_dir) / f"{s}_{model}.json").read_text()) for s in scenes}
        bad = [s for s, d in data.items() if not all(d["frozen_reproduced"].values())]
        keys = list(next(iter(data.values()))["points"])
        rows = []
        for key in keys:
            per = {}  # scene -> (tp, fp, fn, seed-mean f1, room counts, any f1 defined, one-to-one room counts)
            for s in scenes:
                seeds = data[s]["points"][key]["seeds"]
                tp = sum(v["tp"] for v in seeds.values())
                fp = sum(v["fp"] for v in seeds.values())
                fn = sum(v["fn"] for v in seeds.values())
                f1s = [f1(v["tp"], v["fp"], v["fn"]) for v in seeds.values()]
                f1s = [x for x in f1s if x is not None]
                room = room1 = None
                if s in large_set:
                    u = us = j = 0
                    u1 = us1 = j1 = 0
                    for seed, v in seeds.items():
                        for x in v["fps"]:
                            c = verdict(members, s, model, int(seed), x)
                            if c is not None:
                                j += 1
                                if c == "real_unlabelled_object":
                                    u += 1
                                    us += x["max_side"] < 0.5
                        for x, c in one_to_one(members, s, model, int(seed), v["fps"]):
                            j1 += 1
                            if c == "real_unlabelled_object":
                                u1 += 1
                                us1 += x["max_side"] < 0.5
                    room, room1 = (u, us, j), (u1, us1, j1)
                per[s] = (tp, fp, fn, (sum(f1s) / len(f1s)) if f1s else 0.0, room, bool(f1s), room1)

            tp, fp, fn = pooled_counts(per, scenes)
            rng = random.Random(15)
            rb, pb = [], []
            for _ in range(B):
                ss = [rng.choice(scenes) for _ in scenes]
                btp, bfp, bfn = pooled_counts(per, ss)
                if btp + bfn:
                    rb.append(btp / (btp + bfn))
                if btp + bfp:
                    pb.append(btp / (btp + bfp))
            rb.sort()
            pb.sort()
            pt = data[scenes[0]]["points"][key]
            row = {
                "key": key,
                "min_score": pt["min_score"],
                "min_support": pt["min_support"],
                "frozen": key == FROZEN[model],
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "recall": tp / (tp + fn),
                "recall_ci": interval(rb),
                "precision": tp / (tp + fp) if tp + fp else None,
                "precision_ci": interval(pb),
                "pooled_f1": f1(tp, fp, fn),
                "mean_scene_f1": sum(per[s][3] for s in scenes) / len(scenes),
                "mean_scene_f1_defined_only": mean_defined([s for s in scenes if per[s][5]], per),
            }
            large = [s for s in scenes if s in large_set]
            if large:
                T = sum(per[s][0] for s in large)
                F = sum(per[s][1] for s in large)
                U = sum(per[s][4][0] for s in large)
                US = sum(per[s][4][1] for s in large)
                J = sum(per[s][4][2] for s in large)
                U1 = sum(per[s][6][0] for s in large)
                J1 = sum(per[s][6][2] for s in large)
                row["room"] = {
                    "n_scenes": len(large),
                    "tp": T,
                    "fp": F,
                    "judged": J,
                    "coverage": J / F if F else None,
                    "real_unlabelled_judged": U,
                    "small_real_unlabelled_judged": US,
                    "p_labels": T / (T + F) if T + F else None,
                    "p_room_unl": [(T + U) / (T + F), (T + U + F - J) / (T + F)] if T + F else None,
                    "p_room_small": [(T + US) / (T + F), (T + US + F - J) / (T + F)] if T + F else None,
                    "one_to_one": {
                        "judged": J1,
                        "coverage": J1 / F if F else None,
                        "p_room_unl": [(T + U1) / (T + F), (T + U1 + F - J1) / (T + F)] if T + F else None,
                    },
                }
            rows.append(row)
        result["models"][model] = {"frozen_not_reproduced": bad, "points": rows}

    Path(res_p).write_text(json.dumps(result, indent=1))
    for model, m in result["models"].items():
        print(model, "frozen not reproduced:", m["frozen_not_reproduced"])
        for r in m["points"]:
            rm = r.get("room", {})
            pr = [round(x, 3) for x in rm["p_room_unl"]] if rm else None
            p1 = [round(x, 3) for x in rm["one_to_one"]["p_room_unl"]] if rm else None
            print(
                f"  {r['key']:>9} {'*' if r['frozen'] else ' '} R {r['recall']:.4f} P {r['precision']:.4f} "
                f"F1d6 {r['mean_scene_f1']:.4f} (defined-only {r['mean_scene_f1_defined_only']:.4f}) | room {pr} cov "
                f"{rm.get('coverage', 0):.3f} | 1:1 {p1} cov {rm['one_to_one']['coverage'] if rm else None}"
            )


if __name__ == "__main__":
    main()
