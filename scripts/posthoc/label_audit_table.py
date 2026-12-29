"""Tables of the label audit: judge agreement, error types, rule vs audit, and rescoring pooled over scenes.

Serves report section 4.11 ("label audit of the removed things", "rescoring the same predictions against the
corrected labels") and notebook 13 (part A).

Usage (after label_audit_prep.py and label_audit_rescore.py):
    python label_audit_table.py

Reads a13/rescore2/{gt_both.json,meta.json,out/<scene>.json}, a13/gt_audit/corrections/<scene>.json and
configs/held_out_b3.json. Writes a13/rescore2/analysis.json. The order of the `flips` lists comes from a Python set and
changes between runs unless PYTHONHASHSEED is set; no count depends on it.

How gt_both.json was made. No script for this step is stored; the description follows from the file and its inputs.
It has one row per audited thing (674), in two halves of the large set (`diagnosis`: scenes 1-20 of the order,
`confirmation`: 21-40), with the thing's GT label and:
  `sonnet`  the first judge's answer. 67 things of scene 09c1414f1b come from a first round; the other 607 were
            judged in the remaining batches and kept as text lines
            "@scene / ids: real label small merge edge | class | parent | relation".
            (one letter per field: y/n/u = yes/no/unsure; merge 0 = none, m = merged_with_neighbour, s = split_part;
            edge c = no_edge_correct, x = no_edge_missing).
  `opus`    the second, independent judge's answer for all 674 things (a13/opus2/gt_opus.json), and `opus_note`.
  `final`, `overridden_fields`  the final verdict (the Opus one wherever the two differ) and the fields where
            they differ. Rows of the 67 first-round things also carry `round1_final_09c`, the first answer with
            the first-round Opus verifier's overrides.
The judges' answers are not in the repository.
"""

from __future__ import annotations

import json
import math
from collections import Counter

from paths import POSTHOC, REPO

W = POSTHOC / "a13/rescore2"
CD = POSTHOC / "a13/gt_audit/corrections"
FIELDS = ["real", "label_ok", "small_thing", "merge_split", "edge_ok"]


def jl(p):
    with p.open() as fh:
        return json.load(fh)


def wil(k, n, z=1.959963984540054):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def fmt(k, n):
    return f"{k}/{n} = {k / n:.3f} [{wil(k, n)[0]:.3f}, {wil(k, n)[1]:.3f}]" if n else f"{k}/0"


def kappa(a, b):
    n = len(a)
    cats = sorted(set(a) | set(b))
    po = sum(x == y for x, y in zip(a, b, strict=False)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def main():
    order = jl(REPO / "configs/held_out_b3.json")["order"]
    DIAG, CONF = order[:20], order[20:]
    BOTH = jl(W / "gt_both.json")
    META = jl(W / "meta.json")["meta"]
    OUTS = {sc: jl(W / f"out/{sc}.json") for sc in order}
    res = {}
    # ---- agreement of the two judges
    agr = {}
    for name, sel in (
        ("all", lambda r: True),
        ("diagnosis", lambda r: r["half"] == "diagnosis"),
        ("confirmation", lambda r: r["half"] == "confirmation"),
    ):
        rs = [r for r in BOTH if sel(r)]
        agr[name] = {}
        for f in FIELDS:
            a = [r["sonnet"][f] for r in rs]
            b = [r["opus"][f] for r in rs]
            agr[name][f] = dict(
                n=len(rs),
                agree=sum(x == y for x, y in zip(a, b, strict=False)),
                raw=round(sum(x == y for x, y in zip(a, b, strict=False)) / len(rs), 3),
                kappa=round(kappa(a, b), 3),
            )
    res["agreement"] = agr
    # confusion for each field (sonnet rows, opus cols), all
    conf = {}
    for f in FIELDS:
        c = Counter((r["sonnet"][f], r["opus"][f]) for r in BOTH if r["sonnet"][f] != r["opus"][f])
        conf[f] = {f"{a}->{b}": n for (a, b), n in c.most_common()}
    res["disagreement_pairs"] = conf
    res["overrides"] = {f: sum(r["sonnet"][f] != r["opus"][f] for r in BOTH) for f in FIELDS}
    res["things_with_any_override"] = sum(any(r["sonnet"][f] != r["opus"][f] for f in FIELDS) for r in BOTH)
    res["overrides_by_scene_09c_vs_others"] = {
        "09c1414f1b": {
            f: sum(r["sonnet"][f] != r["opus"][f] for r in BOTH if r["scene"] == "09c1414f1b") for f in FIELDS
        }
    }
    # first-round final verdicts against the second judge, scene 09c1414f1b
    r1 = [r for r in BOTH if "round1_final_09c" in r]
    res["round1_final_vs_opus2_09c"] = {
        f: dict(n=len(r1), agree=sum(r["round1_final_09c"][f] == r["opus"][f] for r in r1)) for f in FIELDS
    }
    res["round1_sonnet_vs_opus2_09c"] = {
        f: dict(n=len(r1), agree=sum(r["sonnet"][f] == r["opus"][f] for r in r1)) for f in FIELDS
    }
    res["sonnet_only_vs_opus_others"] = {
        f: dict(
            n=len(BOTH) - len(r1),
            agree=sum(r["sonnet"][f] == r["opus"][f] for r in BOTH if "round1_final_09c" not in r),
        )
        for f in FIELDS
    }
    # ---- error types
    units = {(sc, t): len(m["seeds"]) for sc in order for t, m in META[sc]["things"].items()}
    F = [
        dict(scene=r["scene"], thing=r["thing"], half=r["half"], u=units[(r["scene"], r["thing"])], **r["opus"])
        for r in BOTH
    ]
    kinds = {}
    for sc in order:
        for t, k in OUTS[sc]["derived"]["kinds"].items():
            kinds[(sc, t)] = k
    flags_oov = set()
    for sc in order:
        for c in jl(CD / f"{sc}.json")["flags"]:
            if c["field"] == "scored_class" and "stays oov" in c["status"]:
                flags_oov.add((sc, c["thing"]))
    N = len(F)
    U = sum(f["u"] for f in F)
    res["n_things"] = N
    res["n_units"] = U

    def cnt(pred):
        s = [f for f in F if pred(f)]
        return dict(
            things=len(s),
            units=sum(f["u"] for f in s),
            things_ci=wil(len(s), N),
            units_ci=wil(sum(f["u"] for f in s), U),
        )

    def ck(f):
        return kinds.get((f["scene"], f["thing"]))

    types = {
        "not real": lambda f: f["real"] == "no",
        "real unsure": lambda f: f["real"] == "unsure",
        "wrong class (label_ok=no), all": lambda f: f["label_ok"] == "no",
        "  vocabulary class -> other vocabulary class": lambda f: f["label_ok"] == "no" and ck(f) == "vocab_to_vocab",
        "  vocabulary class -> out of vocabulary": lambda f: f["label_ok"] == "no" and ck(f) == "vocab_to_oov",
        "  out of vocabulary -> vocabulary class": lambda f: f["label_ok"] == "no" and ck(f) == "oov_to_vocab",
        "  out of vocabulary -> other out of vocabulary (no scoring effect)": lambda f: (
            f["label_ok"] == "no" and (f["scene"], f["thing"]) in flags_oov
        ),
        "  other (no class given / unresolved)": lambda f: (
            f["label_ok"] == "no" and ck(f) is None and (f["scene"], f["thing"]) not in flags_oov
        ),
        "label right but class_d2 out of vocabulary (OOV -> vocabulary mapping error)": lambda f: (
            f["label_ok"] != "no" and ck(f) == "oov_to_vocab"
        ),
        "label unsure": lambda f: f["label_ok"] == "unsure",
        "not a small thing (D-2)": lambda f: f["small_thing"] == "no",
        "small unsure": lambda f: f["small_thing"] == "unsure",
        "merged with neighbour": lambda f: f["merge_split"] == "merged_with_neighbour",
        "split part": lambda f: f["merge_split"] == "split_part",
        "merge/split unsure": lambda f: f["merge_split"] == "unsure",
        "wrong edge": lambda f: f["edge_ok"] == "no",
        "missing edge": lambda f: f["edge_ok"] == "no_edge_missing",
        "edge unsure": lambda f: f["edge_ok"] == "unsure",
    }
    res["error_types"] = {k: cnt(p) for k, p in types.items()}

    def anyerr(f):
        return (
            f["real"] == "no"
            or f["label_ok"] == "no"
            or f["small_thing"] == "no"
            or f["merge_split"] in ("merged_with_neighbour", "split_part")
            or f["edge_ok"] in ("no", "no_edge_missing")
        )

    res["error_types"]["any of the seven error types"] = cnt(anyerr)
    res["error_types"]["any error excluding edge (real/class/small/merge/split)"] = cnt(
        lambda f: (
            f["real"] == "no"
            or f["label_ok"] == "no"
            or f["small_thing"] == "no"
            or f["merge_split"] in ("merged_with_neighbour", "split_part")
        )
    )
    # by half
    res["error_types_by_half"] = {}
    for h in ("diagnosis", "confirmation"):
        Fh = [f for f in F if f["half"] == h]
        n = len(Fh)
        u = sum(f["u"] for f in Fh)
        res["error_types_by_half"][h] = {
            k: dict(things=sum(1 for f in Fh if p(f)), n=n, units=sum(f["u"] for f in Fh if p(f)), n_units=u)
            for k, p in types.items()
        }
    # top scenes
    sc_tab = []
    for sc in order:
        s = [f for f in F if f["scene"] == sc]
        if not s:
            continue
        sc_tab.append(
            dict(
                scene=sc,
                half="diag" if sc in DIAG else "conf",
                things=len(s),
                units=sum(f["u"] for f in s),
                any_error=sum(1 for f in s if anyerr(f)),
                any_error_units=sum(f["u"] for f in s if anyerr(f)),
                not_small=sum(f["small_thing"] == "no" for f in s),
                wrong_class=sum(f["label_ok"] == "no" for f in s),
                merged=sum(f["merge_split"] == "merged_with_neighbour" for f in s),
                split=sum(f["merge_split"] == "split_part" for f in s),
                merge_split_unsure=sum(f["merge_split"] == "unsure" for f in s),
                wrong_edge=sum(f["edge_ok"] == "no" for f in s),
                missing_edge=sum(f["edge_ok"] == "no_edge_missing" for f in s),
            )
        )
    res["scenes"] = sorted(sc_tab, key=lambda d: -d["any_error"])

    # rule vs audit
    def agree(field, yes, no, unsure_val, sel=lambda f: True):
        s = [f for f in F if sel(f)]
        a = sum(f[field] in yes for f in s)
        d = sum(f[field] in yes + no for f in s)
        n = len(s)
        return dict(
            agree=a,
            decided=d,
            n=n,
            rate_decided=round(a / d, 3) if d else None,
            ci_decided=wil(a, d),
            rate_all=round(a / n, 3) if n else None,
            ci_all=wil(a, n),
            unsure=sum(f[field] == unsure_val for f in s),
        )

    RV = {}
    for name, sel in (
        ("all", lambda f: True),
        ("diagnosis", lambda f: f["half"] == "diagnosis"),
        ("confirmation", lambda f: f["half"] == "confirmation"),
        ("all but 3f15a9266d", lambda f: f["scene"] != "3f15a9266d"),
    ):
        RV[name] = {
            "real": agree("real", ["yes"], ["no"], "unsure", sel),
            "label right": agree("label_ok", ["yes"], ["no"], "unsure", sel),
            "small thing": agree("small_thing", ["yes"], ["no"], "unsure", sel),
            "no merge/split": agree("merge_split", ["none"], ["merged_with_neighbour", "split_part"], "unsure", sel),
            "edge (all)": agree("edge_ok", ["yes", "no_edge_correct"], ["no", "no_edge_missing"], "unsure", sel),
            "edge where GT has one": agree(
                "edge_ok", ["yes"], ["no"], "unsure", lambda f, sel=sel: sel(f) and f["edge_ok"] in ("yes", "no")
            ),
            "no edge where GT has none": agree(
                "edge_ok",
                ["no_edge_correct"],
                ["no_edge_missing"],
                "unsure",
                lambda f, sel=sel: sel(f) and f["edge_ok"] in ("no_edge_correct", "no_edge_missing"),
            ),
        }

    # edge-with-GT-edge unsure: assign by GT graph
    def has_edge(f):
        return bool(META[f["scene"]]["things"][f["thing"]]["parents"])

    for name, _sel in (("all", lambda f: True),):
        RV[name]["edge where GT has one (by GT graph, unsure counted)"] = agree(
            "edge_ok", ["yes"], ["no"], "unsure", lambda f: has_edge(f)
        )
        RV[name]["no edge where GT has none (by GT graph, unsure counted)"] = agree(
            "edge_ok", ["no_edge_correct"], ["no_edge_missing"], "unsure", lambda f: not has_edge(f)
        )
    res["rule_vs_audit"] = RV
    res["gt_has_edge"] = dict(with_edge=sum(has_edge(f) for f in F), without=sum(not has_edge(f) for f in F))
    # 3f15
    s = [f for f in F if f["scene"] == "3f15a9266d"]
    res["books_3f15"] = dict(
        things=len(s),
        units=sum(f["u"] for f in s),
        merged=sum(f["merge_split"] == "merged_with_neighbour" for f in s),
        split=sum(f["merge_split"] == "split_part" for f in s),
        unsure=sum(f["merge_split"] == "unsure" for f in s),
        none=sum(f["merge_split"] == "none" for f in s),
        wrong_class=sum(f["label_ok"] == "no" for f in s),
        wrong_edge=sum(f["edge_ok"] == "no" for f in s),
        missing_edge=sum(f["edge_ok"] == "no_edge_missing" for f in s),
        not_small=sum(f["small_thing"] == "no" for f in s),
        real_unsure=sum(f["real"] == "unsure" for f in s),
        gt_label=dict(Counter(META["3f15a9266d"]["things"][f["thing"]]["label"] for f in s).most_common(6)),
        merged_or_split_share=wil(sum(f["merge_split"] in ("merged_with_neighbour", "split_part") for f in s), len(s)),
        merged_split_or_unsure_share=wil(sum(f["merge_split"] != "none" for f in s), len(s)),
    )

    # ---- rescoring, pooled over scenes
    def add(a, b):
        return {k: a.get(k, 0) + b[k] for k in b}

    VARS = [
        "original",
        "original_size",
        "excl_only",
        "class_only",
        "edge_only",
        "corrected",
        "corrected_size",
        "corrected_dropsplit",
        "corrected_dropsplit_size",
        "corrected_strict",
    ]

    def pool(model, scenes, var, mode="class_aware"):
        t = {}
        for sc in scenes:
            for _seed, c in OUTS[sc]["models"][model]["cells"][var].items():
                t = add(t, {k: v for k, v in c[mode].items()})
        return t

    def met(t):
        tp, fp, fn, n = t["tp"], t["fp"], t["fn"], t["n_removed"]
        return dict(
            tp=tp,
            fp=fp,
            fn=fn,
            units=n,
            recall=round(tp / (tp + fn), 4),
            recall_ci=wil(tp, tp + fn),
            precision=round(tp / (tp + fp), 4),
            precision_ci=wil(tp, tp + fp),
            f1=round(2 * tp / (2 * tp + fp + fn), 4),
            anchor=round(t["anch_aware"] / n, 4),
            anchor_ci=wil(t["anch_aware"], n),
            anchor_over_tp=round(t["anch_aware"] / tp, 4) if tp else None,
            recall_in_vocab=round(t["tp_in_vocab"] / t["n_in_vocab"], 4),
            recall_in_vocab_ci=wil(t["tp_in_vocab"], t["n_in_vocab"]),
            tp_in_vocab=t["tp_in_vocab"],
            n_in_vocab=t["n_in_vocab"],
        )

    POOL = {}
    sets = {
        "large40": order,
        "diagnosis": DIAG,
        "confirmation": CONF,
        "large40 w/o 3f15a9266d": [s for s in order if s != "3f15a9266d"],
    }
    for m in ("sam3", "gdino_sam2"):
        for sn, scs in sets.items():
            for v in VARS:
                POOL.setdefault(m, {}).setdefault(sn, {})[v] = met(pool(m, scs, v))
                POOL[m][sn][v + "__agnostic"] = met(pool(m, scs, v, "class_agnostic"))
    res["pooled"] = POOL
    # the `original` variant against the stored totals
    res["check_original"] = {
        m: (
            POOL[m]["large40"]["original"]["tp"],
            POOL[m]["large40"]["original"]["fp"],
            POOL[m]["large40"]["original"]["fn"],
        )
        for m in POOL
    }
    # flips: units gained/lost TP
    flip = {}
    for m in ("sam3", "gdino_sam2"):
        g = Counter()
        lost = Counter()
        gl = []
        ll = []
        for sc in order:
            M = OUTS[sc]["models"][m]["matched"]
            for seed in M["original"]:
                o = set(M["original"][seed])
                c = set(M["corrected"][seed])
                for t in c - o:
                    g[sc] += 1
                    gl.append((sc, seed, t))
                for t in o - c:
                    if t in OUTS[sc]["derived"]["excl"]:
                        continue
                    lost[sc] += 1
                    ll.append((sc, seed, t))
        nexcl = sum(
            1
            for sc in order
            for seed in OUTS[sc]["models"][m]["matched"]["original"]
            for t in set(OUTS[sc]["models"][m]["matched"]["original"][seed])
            if t in OUTS[sc]["derived"]["excl"]
        )
        flip[m] = dict(
            gained=len(gl),
            lost_nonexcluded=len(ll),
            gained_items=gl,
            lost_items=ll,
            tp_on_excluded_units=nexcl,
            gained_kinds=dict(Counter(kinds.get((sc, t), "?") for sc, _, t in gl)),
        )
    res["flips"] = flip
    # preds removed because matched to excluded units
    res["preds_dropped_matched_to_excluded"] = {
        m: sum(
            c["n_pred_dropped_matched_to_excluded"]
            for sc in order
            for c in OUTS[sc]["models"][m]["cells"]["corrected"].values()
        )
        for m in ("sam3", "gdino_sam2")
    }
    res["big_dropped_corrected_size"] = {
        m: sum(c["n_big_dropped"] for sc in order for c in OUTS[sc]["models"][m]["cells"]["corrected_size"].values())
        for m in ("sam3", "gdino_sam2")
    }
    # applied-correction counts
    res["applied"] = dict(
        n_excl_things=sum(len(OUTS[sc]["derived"]["excl"]) for sc in order),
        n_excl_units=sum(units[(sc, t)] for sc in order for t in OUTS[sc]["derived"]["excl"]),
        n_cls=sum(len(OUTS[sc]["derived"]["cls_new"]) for sc in order),
        n_edge=sum(len(OUTS[sc]["derived"]["edge_new"]) for sc in order),
        n_split_things=sum(len(OUTS[sc]["derived"]["split"]) for sc in order),
        n_split_units=sum(units[(sc, t)] for sc in order for t in OUTS[sc]["derived"]["split"]),
        cls_units=sum(units[(sc, t)] for sc in order for t in OUTS[sc]["derived"]["cls_new"]),
        edge_units=sum(units[(sc, t)] for sc in order for t in OUTS[sc]["derived"]["edge_new"]),
    )
    with (W / "analysis.json").open("w") as fh:
        json.dump(res, fh, indent=1, default=list)
    print(json.dumps(res["check_original"]), res["applied"], res["overrides"], res["things_with_any_override"])


if __name__ == "__main__":
    main()
