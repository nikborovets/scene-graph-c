"""Pools the per-run size-rule files of size_rule.py into blocks, before and after the rule, and prints the tables.

The rule: drop inserted nodes with a bbox_3d max side of 0.5 m or more, then re-score (tau 0.25 m, class-aware).
Also pools the original and the corrected stage tables, and the oracle-mask runs.

usage: python size_rule_table.py
reads: POSTHOC/a13/fix_size/runs/*.json, REPO/configs/held_out_b3.json
writes: POSTHOC/a13/fix_size/results.json (and prints the tables)
serves: report section 4.11 (fixes 1 and 3, pooled oracle-mask F1), notebook 13
"""

from __future__ import annotations

import json
import math
from collections import Counter

from paths import POSTHOC, REPO

W = POSTHOC / "a13/fix_size"
# filled by main()
DIAG: list[str] = []
CONF: list[str] = []
runs: list[dict] = []


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def model(r):
    return r["segmenter"]


def pool(rs, when, mode="class_aware"):
    t = Counter()
    for r in rs:
        for s in r["seeds"].values():
            c = s[when][mode]
            for k in ("tp", "fp", "fn", "n_removed", "anch_aware_removed", "tp_in_vocab", "n_in_vocab"):
                t[k] += c[k]
    return t


def metrics(t):
    tp, fp, fn, n = t["tp"], t["fp"], t["fn"], t["n_removed"]
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        units=n,
        recall=round(tp / (tp + fn), 4) if tp + fn else None,
        recall_ci=wilson(tp, tp + fn),
        precision=round(tp / (tp + fp), 4) if tp + fp else None,
        precision_ci=wilson(tp, tp + fp),
        f1=round(2 * tp / (2 * tp + fp + fn), 4) if 2 * tp + fp + fn else None,
        anchor_over_removed=round(t["anch_aware_removed"] / n, 4) if n else None,
        anchor_ci=wilson(t["anch_aware_removed"], n),
        anchor_over_tp=round(t["anch_aware_removed"] / tp, 4) if tp else None,
        recall_in_vocab=round(t["tp_in_vocab"] / t["n_in_vocab"], 4) if t["n_in_vocab"] else None,
    )


def seedmean_f1(rs, when):
    # mean over scenes of the mean over seeds of per-seed F1 (D-6 rule form)
    per = []
    for r in rs:
        f = []
        for s in r["seeds"].values():
            c = s[when]["class_aware"]
            d = 2 * c["tp"] + c["fp"] + c["fn"]
            f.append(2 * c["tp"] / d if d else 0.0)
        per.append(sum(f) / len(f))
    return round(sum(per) / len(per), 4), [round(x, 3) for x in per]


def lost(rs):
    n = Counter()
    labs = Counter()
    items = []
    for r in rs:
        for sd, s in r["seeds"].items():
            n["tp_lost"] += s["n_tp_lost"]
            n["dropped"] += s["n_dropped"]
            n["dropped_fp"] += s["n_dropped_fp"]
            n["inserted"] += s["n_inserted"]
            for t in s["tp_lost"]:
                labs[t["label"]] += 1
                items.append(
                    dict(
                        scene=r["scene"],
                        seed=int(sd),
                        thing=t["removed"],
                        pred=t["pred"],
                        label=t["label"],
                        size=[round(x, 3) for x in t["size"]],
                    )
                )
    return dict(n), dict(labs), items


def stage_tables(rs):
    o = Counter()
    c = Counter()
    units = 0
    moved = 0
    for r in rs:
        for s in r["seeds"].values():
            if "stage" not in s:
                continue
            units += s["n_removed"] if "n_removed" in s else sum(s["stage"].values())
            for k, v in s["stage"].items():
                o[k] += v
            for k, v in s["stage_corrected"].items():
                c[k] += v
            moved += s["n_moved"]

    def grp(x):
        return dict(
            never_segmented=x["never_segmented"],
            lost_in_lifting=x["lost_in_lifting"],
            fusion=sum(v for k, v in x.items() if k.startswith("fusion_")),
            association=sum(v for k, v in x.items() if k.startswith("association_")),
            matched=x["matched"],
        )

    go, gc = grp(o), grp(c)
    assert sum(go.values()) == units == sum(gc.values()), (go, units)

    def sh(g):
        return {k: round(v / units, 3) for k, v in g.items()}

    return dict(
        units=units,
        moved=moved,
        original=go,
        corrected=gc,
        original_share=sh(go),
        corrected_share=sh(gc),
        original_detail=dict(o),
        corrected_detail=dict(c),
    )


def sel(group, scenes=None, hashes=None):
    out = []
    for r in runs:
        if r["group"] != group:
            continue
        if scenes is not None and r["scene"] not in scenes:
            continue
        if hashes is not None and r["config_hash"] not in hashes:
            continue
        out.append(r)
    return out


def main() -> None:
    order = json.loads((REPO / "configs/held_out_b3.json").read_text())["order"]
    DIAG[:] = order[:20]
    CONF[:] = order[20:]
    runs[:] = [json.loads(f.read_text()) for f in sorted((W / "runs").glob("*.json"))]
    for r in runs:
        assert all(s["exact_reproduction"] for s in r["seeds"].values()), r["run"]
    blocks = {
        "selection (3 scenes)": lambda m: [r for r in sel("sel") if model(r) == m],
        "evaluation (2 scenes)": lambda m: [r for r in sel("eval") if model(r) == m],
        "extended (5 scenes)": lambda m: [r for r in sel("ext") if model(r) == m],
        "large set (40)": lambda m: [r for r in sel("large") if model(r) == m],
        "large, diagnosis half (1-20)": lambda m: [r for r in sel("large", DIAG) if model(r) == m],
        "large, confirmation half (21-40)": lambda m: [r for r in sel("large", CONF) if model(r) == m],
        "large w/o 3f15a9266d": lambda m: [r for r in sel("large") if model(r) == m and r["scene"] != "3f15a9266d"],
    }
    res = dict(
        rule=(
            "drop inserted nodes with bbox_3d max side >= 0.5 m from g_out, "
            "rescore with benchmark.score, tau 0.25 class-aware"
        ),
        blocks={},
        oracle={},
    )
    for b, fn in blocks.items():
        for m in ("sam3", "gdino_sam2"):
            rs = fn(m)
            assert rs, (b, m)
            t0, t1 = pool(rs, "before"), pool(rs, "after")
            ent = dict(n_runs=len(rs), before=metrics(t0), after=metrics(t1))
            ent["before_agnostic"] = metrics(pool(rs, "before", "class_agnostic"))
            ent["after_agnostic"] = metrics(pool(rs, "after", "class_agnostic"))
            ent["lost"], ent["lost_by_label"], ent["lost_items"] = lost(rs)
            ent["stage"] = stage_tables(rs)
            if b.startswith("selection"):
                ent["seedmean_f1_before"] = seedmean_f1(rs, "before")
                ent["seedmean_f1_after"] = seedmean_f1(rs, "after")
                ent["scenes"] = [r["scene"] for r in rs]
            if b.startswith("large") or b.startswith("evaluation"):
                ent["seedmean_f1_before"] = seedmean_f1(rs, "before")[0]
                ent["seedmean_f1_after"] = seedmean_f1(rs, "after")[0]
            res["blocks"].setdefault(b, {})[m] = ent
    # oracle
    OV = {"ea931553": "oracle_sam3dn", "1f9831ee": "oracle_gdinodn"}
    for name, scenes in (
        ("a8: selection (cc5, acd, f9f)", ("cc5237fd77", "acd95847c5", "f9f95681fd")),
        ("a8: evaluation (0d2, 9071)", ("0d2ee665be", "9071e139d9")),
    ):
        for h, v in OV.items():
            rs = [
                r
                for r in runs
                if r["group"] == "orc" and r["run"].startswith("a8/") and r["scene"] in scenes and r["config_hash"] == h
            ]
            t0, t1 = pool(rs, "before"), pool(rs, "after")
            n_lost, lb, li = lost(rs)
            res["oracle"].setdefault(name, {})[v] = dict(
                n_runs=len(rs), before=metrics(t0), after=metrics(t1), lost=n_lost, lost_by_label=lb, lost_items=li
            )
            if name.startswith("a8: sel"):
                res["oracle"][name][v]["seedmean_f1_before"] = seedmean_f1(rs, "before")
                res["oracle"][name][v]["seedmean_f1_after"] = seedmean_f1(rs, "after")
    for h, v in OV.items():
        rs = [r for r in runs if r["group"] == "orc" and r["run"].startswith("a13/") and r["config_hash"] == h]
        t0, t1 = pool(rs, "before"), pool(rs, "after")
        n_lost, lb, li = lost(rs)
        res["oracle"].setdefault("a13: 4 diagnosis scenes", {})[v] = dict(
            n_runs=len(rs), before=metrics(t0), after=metrics(t1), lost=n_lost, lost_by_label=lb, lost_items=li
        )
        for r in rs:
            res["oracle"].setdefault("a13 per scene", {}).setdefault(v, {})[r["scene"]] = dict(
                before=metrics(pool([r], "before")), after=metrics(pool([r], "after"))
            )
    res["reproduction"] = dict(
        n_runs=len(runs),
        all_exact=True,
        note=(
            "score() on stored g_prime/g_out/removed/GT equals stored score.json "
            "(full dict equality) for every run and seed"
        ),
    )
    (W / "results.json").write_text(json.dumps(res, indent=1))

    # print markdown
    def row(b, m, e):
        a, z = e["before"], e["after"]

        def f(x):
            return f"{x['tp']}/{x['fp']}/{x['fn']}"

        return (
            f"| {b} | {m} | {f(a)} → {f(z)} | {a['recall']:.3f} → {z['recall']:.3f} | "
            f"{a['precision']:.3f} → {z['precision']:.3f} | {a['f1']:.3f} → {z['f1']:.3f} | "
            f"{a['anchor_over_removed']:.3f} → {z['anchor_over_removed']:.3f} |"
        )

    print("| block | model | TP/FP/FN | recall | precision | F1 | anchor/removed |\n|---|---|---|---|---|---|---|")
    for b in res["blocks"]:
        for m, e in res["blocks"][b].items():
            print(row(b, m, e))
    print()
    for b in res["blocks"]:
        for m, e in res["blocks"][b].items():
            print(
                b,
                m,
                "CI R",
                e["before"]["recall_ci"],
                e["after"]["recall_ci"],
                "P",
                e["before"]["precision_ci"],
                e["after"]["precision_ci"],
                "lost",
                e["lost"],
                dict(e["lost_by_label"]),
                "anchor_ci",
                e["before"]["anchor_ci"],
                e["after"]["anchor_ci"],
                "sm",
                e.get("seedmean_f1_before"),
                e.get("seedmean_f1_after"),
            )
    print()
    for n, d in res["oracle"].items():
        for v, e in d.items():
            if "before" in e and "tp" in e["before"]:
                print(
                    n,
                    v,
                    row("", "", e),
                    e["lost"],
                    e["lost_by_label"],
                    e.get("seedmean_f1_before"),
                    e.get("seedmean_f1_after"),
                )


if __name__ == "__main__":
    main()
