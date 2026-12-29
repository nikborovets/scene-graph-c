"""Tables of the false-negative causes: ceilings, causes of the missed units, support ratios and threshold what-ifs.

usage: python audit_causes.py
reads: POSTHOC/a13/fn/out/*.json (written by audit_run.py), REPO/configs/held_out_b3.json
writes: POSTHOC/a13/fn/agg.md (and prints it)
serves: report section 4.11 (ceilings, causes of the large-set misses, threshold what-ifs), notebook 13
"""

from __future__ import annotations

import json
import math
import statistics as st
from collections import Counter, defaultdict

from paths import POSTHOC, REPO

SELECTION = ["cc5237fd77", "acd95847c5", "f9f95681fd"]
BLOCKS = ["selection", "evaluation", "extended", "large"]
MODELS = ["sam3", "gdino_sam2"]
NAME = {"sam3": "SAM 3", "gdino_sam2": "GDINO+SAM2.1"}
K = 3
# filled by load_jobs()
B3: list[str] = []
DIAG: list[str] = []
R: dict[tuple[str, str], dict] = {}


def load_jobs():
    """Read the scene order and the per-scene job outputs into B3, DIAG and R."""
    B3[:] = json.loads((REPO / "configs/held_out_b3.json").read_text())["order"]
    DIAG[:] = B3[:20]
    R.clear()
    for p in sorted((POSTHOC / "a13/fn/out").glob("*.json")):
        r = json.loads(p.read_text())
        R[(r["scene"], r["model"])] = r
    return R


def wilson(s, n, z=1.96):
    if n == 0:
        return None
    p = s / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0, c - h), min(1, c + h))


def fm(s, n):
    if n == 0:
        return "n/a"
    w = wilson(s, n)
    return f"{s}/{n} = {s / n:.3f} [{w[0]:.2f}, {w[1]:.2f}]"


def units_of(block, model, scenes=None, exclude=()):
    out = []
    for (sc, m), r in R.items():
        if m != model or r["block"] != block or sc in exclude:
            continue
        if scenes is not None and sc not in scenes:
            continue
        for u in r["units"]:
            u = dict(u)
            u["scene"] = sc
            out.append(u)
    return out


def cause(u, th, inst, k=K):
    if not th["in_vocab"]:
        return "out_of_vocabulary", ""
    if th["frames_vis"] == 0:
        return "never_visible", ""
    if th["n_same50"] == 0:
        return "no_mask_any_score", "other-class mask IoU>=0.5 exists" if th[
            "other_cls"
        ] else "no mask of any class at IoU>=0.5"
    if th["n_same50_above"] == 0:
        return "masks_only_below_threshold", ""
    bt = th["best_track"]
    if bt is None or bt["n_u_views"] < k:
        if th["n_kept50"] == 0:
            sub = "all above-threshold masks removed by NMS/min-size/lifting"
        elif bt is None or th["n_lifted_frames"] < k:
            sub = f"<{k} frames with a kept mask"
        else:
            sub = f">={k} frames with a kept mask, but split over tracks (best track <{k})"
        return "lost_at_k", sub
    if not bt["kept"]:
        return "lost_at_support_ratio", ""
    if bt["dominant"] != inst:
        return "merged_into_neighbour", "dominant GT instance " + ("none" if bt["dominant"] < 0 else "a GT thing")
    if u["agnostic_tp"]:
        return "wrong_class", ""
    if u["stage"] == "association_centroid_off":
        return "centroid_beyond_tau", ""
    if u["stage"] == "association_absorbed_by_remaining":
        return "other", "absorbed by a remaining same-class G' node"
    return "other", "stage=" + u["stage"]


CAUSES = [
    "out_of_vocabulary",
    "never_visible",
    "no_mask_any_score",
    "masks_only_below_threshold",
    "lost_at_k",
    "lost_at_support_ratio",
    "merged_into_neighbour",
    "wrong_class",
    "centroid_beyond_tau",
    "other",
]


def main() -> None:
    load_jobs()
    out = []

    def P(s=""):
        out.append(s)

    missing = [(s, m) for s in SELECTION + ["0d2ee665be", "9071e139d9"] + B3 for m in MODELS if (s, m) not in R]
    P(f"jobs loaded: {len(R)}; missing: {missing}")
    bad = [(k, r["checks"]) for k, r in R.items() if not r["checks"]["fusion_equal_json"]]
    P(f"refusion != fused_objects.json for: {bad}")
    # Objects are looked up by their frames alone, so two objects seen in the same frames can be compared with each
    # other. Compared with the class as well, all re-fused support ratios equal the stored ones.
    P(f"max |support ratio diff| over all jobs: {max(r['checks']['max_ratio_diff'] for r in R.values()):.4f}")

    # ---------------- ceilings
    P("\n## Ceilings\n")
    P(
        "| Block | Model | units | recall overall | recall in-vocab | in-vocab share | "
        "best achievable (in-vocab and seen >=3 frames) | recall on in-vocab and seen>=3 |"
    )
    P("|---|---|---|---|---|---|---|---|")
    b1 = {}

    def b1row(name, model, us):
        n = len(us)
        tp = sum(u["matched"] for u in us)
        iv = [u for u in us if u["in_vocab"]]
        tpiv = sum(u["matched"] for u in iv)
        ach = [u for u in iv if u["frames_vis"] >= K]
        tpach = sum(u["matched"] for u in ach)
        assert all(u["in_vocab"] for u in us if u["matched"])
        P(
            f"| {name} | {NAME[model]} | {n} | {fm(tp, n)} | {fm(tpiv, len(iv))} | {len(iv)}/{n} = {len(iv) / n:.3f} | "
            f"{len(ach)}/{n} = {len(ach) / n:.3f} | {fm(tpach, len(ach))} |"
        )
        b1[f"{name}/{model}"] = {"n": n, "tp": tp, "n_iv": len(iv), "tp_iv": tpiv, "n_ach": len(ach), "tp_ach": tpach}

    for b in BLOCKS:
        for m in MODELS:
            b1row(b, m, units_of(b, m))
    for m in MODELS:
        b1row("large without 3f15a9266d", m, units_of("large", m, exclude=("3f15a9266d",)))
    for m in MODELS:
        b1row("large, diagnosis half", m, units_of("large", m, scenes=DIAG))
    for m in MODELS:
        b1row("large, 3f15a9266d only", m, units_of("large", m, scenes=["3f15a9266d"]))

    # ---------------- causes
    P("\n## Causes of the missed units (FN), all scene blocks\n")
    allcause = {}
    for m in MODELS:
        for b in BLOCKS:
            c = Counter()
            sub = defaultdict(Counter)
            nfn = 0
            for sc in [s for (s, mm), r in R.items() if mm == m and r["block"] == b]:
                r = R[(sc, m)]
                for u in r["units"]:
                    if u["matched"]:
                        continue
                    nfn += 1
                    th = r["things"][u["thing"]]
                    inst = int(u["thing"].removeprefix("obj_"))
                    cs, sb = cause(u, th, inst)
                    c[cs] += 1
                    sub[cs][sb] += 1
                    u["_cause"] = cs
            allcause[(m, b)] = (nfn, c, sub)
        # large without 3f15 and diag half
        for name, scs in (("large w/o 3f15a9266d", [s for s in B3 if s != "3f15a9266d"]), ("large diag half", DIAG)):
            c = Counter()
            sub = defaultdict(Counter)
            nfn = 0
            for sc in scs:
                r = R[(sc, m)]
                for u in r["units"]:
                    if u["matched"]:
                        continue
                    nfn += 1
                    th = r["things"][u["thing"]]
                    cs, sb = cause(u, th, int(u["thing"].removeprefix("obj_")))
                    c[cs] += 1
                    sub[cs][sb] += 1
            allcause[(m, name)] = (nfn, c, sub)

    cols = BLOCKS + ["large w/o 3f15a9266d", "large diag half"]
    for m in MODELS:
        P(f"\n### {NAME[m]}: FN units by cause (count, share of the block's FN)\n")
        P("| cause | " + " | ".join(cols) + " |")
        P("|---|" + "---|" * len(cols))
        P("| FN units | " + " | ".join(str(allcause[(m, b)][0]) for b in cols) + " |")
        for cs in CAUSES:
            P(
                f"| {cs} | "
                + " | ".join(
                    f"{allcause[(m, b)][1][cs]} ({allcause[(m, b)][1][cs] / max(allcause[(m, b)][0], 1):.0%})"
                    for b in cols
                )
                + " |"
            )
        P(f"\nSub-causes, {NAME[m]}, large set:")
        for cs in CAUSES:
            s = allcause[(m, "large")][2][cs]
            if len(s) > 1 or (len(s) == 1 and list(s)[0]):
                P(f"- {cs}: " + "; ".join(f"{k or '-'}: {v}" for k, v in s.most_common()))

    # ---------------- consistency with failures.json stage table
    P(
        "\n## Consistency with failures.json stage decomposition "
        "(large set + selection + evaluation + extended, FN units)\n"
    )
    for m in MODELS:
        ct = defaultdict(Counter)
        for (_sc, mm), r in R.items():
            if mm != m:
                continue
            for u in r["units"]:
                if u["matched"]:
                    continue
                th = r["things"][u["thing"]]
                cs, _ = cause(u, th, int(u["thing"].removeprefix("obj_")))
                ct[cs][u["stage"]] += 1
        P(f"\n### {NAME[m]}: cause (rows) vs failures.json stage (cols), FN units, all 50 scenes\n")
        stages = [
            "never_segmented",
            "lost_in_lifting",
            "fusion_filtered_by_k_support",
            "fusion_all_views_rejected",
            "fusion_merged_into_other_instance",
            "association_absorbed_by_remaining",
            "association_wrong_class",
            "association_centroid_off",
            "association_other",
        ]
        P(
            "| cause | "
            + " | ".join(s.replace("association_", "assoc_").replace("fusion_", "fus_") for s in stages)
            + " | total |"
        )
        P("|---|" + "---|" * (len(stages) + 1))
        for cs in CAUSES:
            P(f"| {cs} | " + " | ".join(str(ct[cs][s]) for s in stages) + f" | {sum(ct[cs].values())} |")

    # ---------------- wrong-class cross-tab (class-agnostic TP among FN)
    P("\n## Class-agnostic TP among FN units, by cause (all 50 scenes)\n")
    for m in MODELS:
        c = Counter()
        n = Counter()
        for (_sc, mm), r in R.items():
            if mm != m:
                continue
            for u in r["units"]:
                if u["matched"]:
                    continue
                cs, _ = cause(u, r["things"][u["thing"]], int(u["thing"].removeprefix("obj_")))
                n[cs] += 1
                c[cs] += u["agnostic_tp"]
        P(f"- {NAME[m]}: " + "; ".join(f"{cs} {c[cs]}/{n[cs]}" for cs in CAUSES if n[cs]))

    # ---------------- masks_only_below_threshold: best score distribution
    P(
        "\n## masks_only_below_threshold: best correct-class mask score per unit "
        "(IoU>=0.5; frozen threshold: SAM 3 0.7, GDINO 0.4)\n"
    )
    for m in MODELS:
        for b in ("selection", "evaluation", "extended", "large"):
            vals = []
            for (_sc, mm), r in R.items():
                if mm != m or r["block"] != b:
                    continue
                for u in r["units"]:
                    if u["matched"]:
                        continue
                    th = r["things"][u["thing"]]
                    cs, _ = cause(u, th, int(u["thing"].removeprefix("obj_")))
                    if cs == "masks_only_below_threshold":
                        vals.append(th["best_same_score"])
            if vals:
                q = st.quantiles(vals, n=4, method="inclusive") if len(vals) >= 2 else [vals[0]] * 3
                thr = 0.7 if m == "sam3" else 0.4
                bins = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]
                h = Counter(max(i for i, e in enumerate(bins) if v >= e) for v in vals)
                P(
                    f"- {NAME[m]} {b}: n={len(vals)}, min {min(vals):.2f}, p25 {q[0]:.2f}, median {q[1]:.2f}, "
                    f"p75 {q[2]:.2f}, max {max(vals):.2f}; "
                    + "bins "
                    + ", ".join(
                        f"[{bins[i]:.1f},{(bins[i + 1] if i + 1 < len(bins) else thr):.1f}): {h[i]}"
                        for i in range(len(bins) if m == "sam3" else 5)
                        if h[i]
                    )
                )

    # ---------------- best-track support ratio of lost real in-vocab things (SAM 3 and GDINO)
    P(
        "\n## Best-track support ratio of lost in-vocabulary things "
        "(FN units whose best track has >=3 frames and >=3 of the unit's kept masks)\n"
    )

    def ratio_set(m, scenes, only_support=False):
        vals = []
        for sc in scenes:
            r = R[(sc, m)]
            for u in r["units"]:
                if u["matched"] or not u["in_vocab"]:
                    continue
                th = r["things"][u["thing"]]
                bt = th["best_track"]
                if bt and bt["n_u_views"] >= K and bt["ratio"] is not None:
                    if (
                        only_support
                        and cause(u, th, int(u["thing"].removeprefix("obj_")))[0] != "lost_at_support_ratio"
                    ):
                        continue
                    vals.append((bt["ratio"], bt["kept"], u["agnostic_tp"]))
        return vals

    def dist_line(label, vals, ms):
        if not vals:
            return f"| {label} | 0 | | | | | | | |"
        rs = sorted(v[0] for v in vals)
        q = st.quantiles(rs, n=4, method="inclusive") if len(rs) >= 2 else [rs[0]] * 3
        n = len(rs)

        def c(lo, hi):
            return sum(lo <= r < hi for r in rs)

        return (
            f"| {label} | {n} | {rs[0]:.2f} | {q[0]:.2f} | {q[1]:.2f} | {q[2]:.2f} | {rs[-1]:.2f} | "
            f"{c(0, 0.3)} / {c(0.3, 0.5)} / {c(0.5, 0.6)} / {c(0.6, 0.7)} / {c(0.7, 0.8)} / {c(0.8, 1.01)} |"
        )

    for m, ms in (("sam3", 0.8), ("gdino_sam2", 0.2)):
        P(f"\n{NAME[m]} (frozen min_support {ms}); bins <0.3 / 0.3-0.5 / 0.5-0.6 / 0.6-0.7 / 0.7-0.8 / >=0.8\n")
        P("| set | n units | min | p25 | median | p75 | max | bin counts |")
        P("|---|---|---|---|---|---|---|---|")
        P(dist_line("selection (3 scenes)", ratio_set(m, SELECTION), ms))
        P(dist_line("large set, diagnosis half (20)", ratio_set(m, DIAG), ms))
        P(dist_line("large set, all 40 (descriptive)", ratio_set(m, B3), ms))
        P(dist_line("evaluation (2), descriptive", ratio_set(m, ["0d2ee665be", "9071e139d9"]), ms))
        P(f"\nSame, only units whose cause is lost_at_support_ratio (ratio below {ms}):\n")
        P("| set | n units | min | p25 | median | p75 | max | bin counts |")
        P("|---|---|---|---|---|---|---|---|")
        P(dist_line("selection (3 scenes)", ratio_set(m, SELECTION, True), ms))
        P(dist_line("large set, diagnosis half (20)", ratio_set(m, DIAG, True), ms))
        P(dist_line("large set, all 40 (descriptive)", ratio_set(m, B3, True), ms))
        P(dist_line("evaluation (2), descriptive", ratio_set(m, ["0d2ee665be", "9071e139d9"], True), ms))

    # ---------------- what-if
    P("\n## What-if (selection + diagnosis half only)\n")

    def whatif_table(m, keys, label):
        P(f"\n### {NAME[m]}: {label}\n")
        P("| setting | scenes | TP | FP | FN | recall | precision | F1 (pooled) | mean per-scene F1 (seed mean) |")
        P("|---|---|---|---|---|---|---|---|---|")
        for grp, scs in (
            ("selection (3)", SELECTION),
            ("diagnosis half (20)", DIAG),
            ("selection + diagnosis (23)", SELECTION + DIAG),
        ):
            for key in keys:
                tp = fp = fn = 0
                f1s = []
                for sc in scs:
                    r = R[(sc, m)]
                    w = r["whatif"][key]
                    sf = []
                    for sd in ("0", "1", "2"):
                        c = w[sd]
                        tp += c["tp"]
                        fp += c["fp"]
                        fn += c["fn"]
                        d = 2 * c["tp"] + c["fp"] + c["fn"]
                        if d:
                            sf.append(2 * c["tp"] / d)
                    if sf:
                        f1s.append(sum(sf) / len(sf))
                rc = tp / (tp + fn) if tp + fn else float("nan")
                pr = tp / (tp + fp) if tp + fp else float("nan")
                f1 = 2 * tp / (2 * tp + fp + fn)
                P(
                    f"| {key} | {grp} | {tp} | {fp} | {fn} | {rc:.3f} | {pr:.3f} | {f1:.3f} | "
                    f"{sum(f1s) / len(f1s):.3f} |"
                )

    def frozen_check(m, key):
        ok = True
        for sc in SELECTION + DIAG:
            r = R[(sc, m)]
            for sd in ("0", "1", "2"):
                a, b = r["whatif"][key][sd], r["frozen_counts"][sd]
                if (a["tp"], a["fp"], a["fn"]) != (b["tp"], b["fp"], b["fn"]):
                    ok = False
        return ok

    if all((s, "sam3") in R and "whatif" in R[(s, "sam3")] for s in SELECTION + DIAG):
        P(
            "reproduction check, SAM 3 ms0.8 == frozen TP/FP/FN in every scene and seed: "
            f"{frozen_check('sam3', 'ms0.8')}"
        )
        whatif_table("sam3", ["ms0.8", "ms0.7", "ms0.6", "ms0.5"], "min_support (frozen 0.8)")
    if all((s, "gdino_sam2") in R and "whatif" in R[(s, "gdino_sam2")] for s in SELECTION + DIAG):
        P(
            "reproduction check, GDINO thr0.4 == frozen TP/FP/FN in every scene and seed: "
            f"{frozen_check('gdino_sam2', 'thr0.4')}"
        )
        whatif_table("gdino_sam2", ["thr0.4", "thr0.35", "thr0.3"], "score threshold (frozen 0.4)")

    print("\n".join(out))
    (POSTHOC / "a13/fn/agg.md").write_text("\n".join(out))


if __name__ == "__main__":
    main()
