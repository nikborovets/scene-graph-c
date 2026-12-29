"""Category shares of the declared 240-item false-positive sample, with the Opus judge as final.

Two judges (Sonnet, and Opus independently) gave each sampled FP one category; where they differ the Opus
verdict is final, so the final category is the Opus one. Serves report section 4.11 ("the declared sample") and
notebook 13 (part B2).

Usage:
    python fp_sample_table.py

Reads a13/rescore/{fp_verdicts.json,rescore_out.json}, a13/opus2/fp_sample_opus.json and a13/fp_prep/records.json
(fp_sample.py), and score.json of removal seed 0 of the frozen runs on the 40 scenes. The two verdict files are the
judges' answers and are not in the repository. From rescore_out.json only the TP and FP of the three seeds pooled are
used; label_audit_table.py gives the same counts. Writes a13/rescore/fp_sample_table.json:

  fp              per model, shares with Wilson intervals and precision against the room (`P_room`, seed 0). The table
                  of the report is the `opus2_file` block; `sonnet` holds the Sonnet categories and `final` the Sonnet
                  categories with the overrides of a first Opus check of a part of the sample.
  fp_verifier, fp_vs_opus2_file   agreement of Sonnet with that first check, and of `final` with the second judge.
  report          the other numbers of the section: agreement and kappa of the two judges, the unlabelled real objects
                  below 0.5 m and the precision that counts only them, and the sampled FPs of 0.5 m or more.
"""

from __future__ import annotations

import collections
import json
import math

from paths import OUTPUTS, POSTHOC, REPO

OUT = POSTHOC / "a13/rescore"
RUNS = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}  # frozen configurations
SMALL_THING_M = 0.5  # the thing definition (D-2): max box side below this
CATEGORIES = [
    "real_unlabelled_object",
    "real_object_other_label",
    "duplicate_or_fragment",
    "furniture_or_structure_part",
    "nothing_there",
    "right_object_wrong_place",
    "unsure",
]


def jl(p):
    with p.open() as fh:
        return json.load(fh)


def wil(k, n, z=1.959963984540054):
    """Wilson score interval."""
    if n == 0:
        return (float("nan"),) * 2
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def seed0_counts():
    """TP, FP and FN of removal seed 0, tau 0.25 m, class-aware, summed over the 40 scenes of the large set."""
    order = jl(REPO / "configs/held_out_b3.json")["order"]
    out = {}
    for model, config in RUNS.items():
        total = dict(tp=0, fp=0, fn=0)
        for scene in order:
            score = jl(OUTPUTS / "a12/runs" / f"{scene}_{model}_iphone_{config}" / "removal/0/score.json")
            counts = score["by_tau"]["0.25"]["class_aware"]
            for key in total:
                total[key] += counts[key]
        out[model] = dict(total=total)
    return out


def report_numbers(items, opus, max_side, seed0):
    """The numbers of the section that need the two judges side by side or the size of the box."""
    n = len(items)
    agree = sum(opus[o["id"]] == o["sonnet_category"] for o in items)
    first = collections.Counter(o["sonnet_category"] for o in items)
    second = collections.Counter(opus[o["id"]] for o in items)
    chance = sum(first[c] / n * second[c] / n for c in CATEGORIES)
    out = {"sonnet_opus": dict(agree=agree, n=n, kappa=(agree / n - chance) / (1 - chance))}
    for m in RUNS:
        ids = [o["id"] for o in items if o["model"] == m]
        small = sum(opus[i] == "real_unlabelled_object" and max_side[i] < SMALL_THING_M for i in ids)
        large = [i for i in ids if max_side[i] >= SMALL_THING_M]
        tp, fp = seed0[m]["total"]["tp"], seed0[m]["total"]["fp"]
        share, ci = small / len(ids), wil(small, len(ids))
        out[m] = dict(
            small_unlabelled=dict(n=small, share=share, ci=ci),
            P_small_unlabelled=dict(P=(tp + share * fp) / (tp + fp), P_ci=[(tp + f * fp) / (tp + fp) for f in ci]),
            large=len(large),
            large_real=sum(opus[i] in ("real_unlabelled_object", "real_object_other_label") for i in large),
        )
    return out


def main():
    R = jl(OUT / "rescore_out.json")
    items = jl(OUT / "fp_verdicts.json")["items"]
    seed0 = seed0_counts()
    cats = CATEGORIES
    op = {d["id"]: d["category"] for d in jl(POSTHOC / "a13/opus2/fp_sample_opus.json")}
    out = {}
    fp = {}
    for m in ("sam3", "gdino_sam2"):
        sample = [o for o in items if o["model"] == m]
        n = len(sample)
        tp0, fp0 = seed0[m]["total"]["tp"], seed0[m]["total"]["fp"]
        for key, get in (
            ("final", lambda o: o["final_category"]),
            ("sonnet", lambda o: o["sonnet_category"]),
            ("opus2_file", lambda o: op[o["id"]]),
        ):
            c = collections.Counter(get(o) for o in sample)
            t = {}
            for cat in cats:
                t[cat] = dict(n=c.get(cat, 0), share=c.get(cat, 0) / n, ci=wil(c.get(cat, 0), n))
            pr = {}
            for nm, cs in (
                ("labels_only", []),
                ("+real_unlabelled", ["real_unlabelled_object"]),
                ("+other_label", ["real_object_other_label"]),
                ("+both_real", ["real_unlabelled_object", "real_object_other_label"]),
            ):
                k = sum(c.get(x, 0) for x in cs)
                f = k / n
                lo, hi = wil(k, n)

                def precision(ff, tp0=tp0, fp0=fp0):
                    return (tp0 + ff * fp0) / (tp0 + fp0)

                pr[nm] = dict(f=f, f_ci=(lo, hi), P=precision(f), P_ci=(precision(lo), precision(hi)))
            t["P_room"] = pr
            t["n"] = n
            fp.setdefault(m, {})[key] = t
        fp[m]["seed0"] = dict(
            tp=tp0, fp=fp0, fn=seed0[m]["total"]["fn"], precision=tp0 / (tp0 + fp0), precision_ci=wil(tp0, tp0 + fp0)
        )
        x = collections.Counter((o["scorer_fp_type"], o["final_category"]) for o in sample)
        fp[m]["by_scorer_type"] = {f"{a}|{b}": v for (a, b), v in sorted(x.items())}
        pool = R["pooled"][m]["large40"]["original"]
        tp3, fp3 = pool["tp"], pool["fp"]
        for nm, cs in (
            ("+both_real", ["real_unlabelled_object", "real_object_other_label"]),
            ("+real_unlabelled", ["real_unlabelled_object"]),
            ("+other_label", ["real_object_other_label"]),
        ):
            c = collections.Counter(o["final_category"] for o in sample)
            k = sum(c.get(x, 0) for x in cs)
            f = k / len(sample)
            lo, hi = wil(k, len(sample))
            fp[m].setdefault("pooled3seeds_assuming_same_mix", {})[nm] = dict(
                P=(tp3 + f * fp3) / (tp3 + fp3),
                P_ci=((tp3 + lo * fp3) / (tp3 + fp3), (tp3 + hi * fp3) / (tp3 + fp3)),
                tp=tp3,
                fp=fp3,
            )
    out["fp"] = fp
    # agreement of Sonnet with the first Opus check, on the items that it judged again
    ver = [o for o in items if o["opus_checked"]]
    out["fp_verifier"] = dict(
        n=len(ver),
        exact_agree=sum(o["sonnet_category"] == o["final_category"] for o in ver),
        two_group_agree=sum((o["sonnet_category"] in cats[:2]) == (o["final_category"] in cats[:2]) for o in ver),
    )
    out["fp_vs_opus2_file"] = dict(
        exact=sum(op[o["id"]] == o["final_category"] for o in items),
        n=len(items),
        group2=sum((op[o["id"]] in cats[:2]) == (o["final_category"] in cats[:2]) for o in items),
    )
    records = jl(POSTHOC / "a13/fp_prep/records.json")
    out["report"] = report_numbers(items, op, {x["fp_id"]: max(x["bbox_size"]) for x in records}, seed0)
    with (OUT / "fp_sample_table.json").open("w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    main()
