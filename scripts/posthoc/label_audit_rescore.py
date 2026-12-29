"""Apply the label audit's final verdicts to the GT graphs and rescore the stored predictions (post hoc).

The final verdict is the Opus one on every field (where the two judges agree it is theirs). For each scene the
script derives corrections (units that leave the denominator, scorer classes, on/in edges, merge/split flags),
rescores the stored runs of both models under several variants, and checks that the `original` variant reproduces
the stored score.json exactly. Serves report section 4.11 ("rescoring") and notebook 13 (part A).

Usage (CPU, one process per few scenes):
    python label_audit_rescore.py <scene> [<scene>...]

Reads a13/rescore2/{meta.json,gt_both.json} (label_audit_prep.py makes the first; gt_both.json holds the
judges' answers and is not in the repository, see label_audit_table.py for how it was made), the a12/runs of the
pipeline outputs and their GT graphs, and the GT class map. Writes a13/rescore2/out/<scene>.json and
a13/gt_audit/corrections/<scene>.json. The frozen GT and gt_corrections/ of the repository are not touched.
"""

from __future__ import annotations

import os

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"

import copy  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
from paths import OUTPUTS, POSTHOC, recorded  # noqa: E402

from scene_graph_c import benchmark as B  # noqa: E402
from scene_graph_c.benchmark import score  # noqa: E402
from scene_graph_c.classes import gt_class, load_gt_class_map, normalise_label  # noqa: E402

W = POSTHOC / "a13/rescore2"
CD = POSTHOC / "a13/gt_audit/corrections"
TAU = "0.25"
CUT = 0.5
FIELDS = ["real", "label_ok", "small_thing", "merge_split", "edge_ok"]
# set by load_inputs(): the GT class map, its keys and classes, and the two judges' answers per thing
cmap: dict = {}
VOCAB: set = set()
VCLS: set = set()
BOTH: list = []


def jl(p):
    with p.open() as fh:
        return json.load(fh)


def load_inputs():
    (W / "out").mkdir(parents=True, exist_ok=True)
    CD.mkdir(parents=True, exist_ok=True)
    _n, class_map = load_gt_class_map()
    cmap.update(class_map)
    VOCAB.update(cmap)
    VCLS.update(cmap.values())
    BOTH.extend(jl(W / "gt_both.json"))


def final_of(r):
    s, o = r["sonnet"], r["opus"]
    f = {k: o[k] for k in FIELDS}
    f["agree"] = {k: s[k] == o[k] for k in FIELDS}
    for k, dep in (("correct_class", "label_ok"), ("correct_parent", "edge_ok"), ("correct_relation", "edge_ok")):
        f[k] = o[k] if o[k] else (s[k] if s[dep] == o[dep] else None)
    return f


def resolve_class(cc):
    s = cc.strip().lower()
    if s.startswith("out_of_vocabulary"):
        return ("oov", None)
    first = re.split(r" \(| / ", s)[0].strip()
    n = normalise_label(first)
    if n in cmap:
        return ("vocab", cmap[n], first)
    if n in VCLS:
        return ("vocab", n, first)
    return ("unresolved", None, first)


def parse_parent(cp):
    c = cp.strip().lower()
    if c.startswith("none") or c.startswith("no edge"):
        return "none"
    m = re.search(r"obj_\d+", cp)
    if m:
        return m.group(0)
    m = re.search(r"#(\d+)", cp)
    if m:
        return "obj_" + m.group(1)
    return None


def derive(sc, meta):
    th = meta["things"]
    nodes = set(meta["node_ids"])
    corr = []
    flags = []
    excl = set()
    split = set()
    unsure = set()
    cls_new = {}
    edge_new = {}
    kinds = {}
    for r in BOTH:
        if r["scene"] != sc:
            continue
        t = r["thing"]
        f = final_of(r)
        m = th[t]
        cur = m["cls"]
        inv = m["in_vocab"]
        if f["real"] == "no" or f["small_thing"] == "no":
            excl.add(t)
            why = "not_real" if f["real"] == "no" else "not_small_thing"
            corr.append(
                dict(
                    thing=t,
                    field="in_benchmark",
                    old=True,
                    new=False,
                    kind=why,
                    reason=(
                        f"audit: {why}; label {m['label']!r}; judges real={r['sonnet']['real']}/{r['opus']['real']} "
                        f"small={r['sonnet']['small_thing']}/{r['opus']['small_thing']}"
                    ),
                )
            )
        cc = f["correct_class"]
        if cc:
            rc = resolve_class(cc)
            if f["label_ok"] == "no" or (f["label_ok"] == "yes" and rc[0] == "vocab" and not inv):
                if rc[0] == "oov":
                    if inv:
                        cls_new[t] = "__OOV__"
                        kinds[t] = "vocab_to_oov"
                        corr.append(
                            dict(
                                thing=t,
                                field="scored_class",
                                old=cur,
                                new=None,
                                kind="vocab_to_oov",
                                reason=f"audit: {cc}; label {m['label']!r}",
                            )
                        )
                    else:
                        flags.append(
                            dict(
                                thing=t,
                                field="scored_class",
                                status="oov label wrong but stays oov; no effect",
                                proposed=cc,
                            )
                        )
                elif rc[0] == "vocab":
                    if inv and rc[1] != cur:
                        cls_new[t] = rc[2]
                        kinds[t] = "vocab_to_vocab"
                        corr.append(
                            dict(
                                thing=t,
                                field="scored_class",
                                old=cur,
                                new=rc[1],
                                kind="vocab_to_vocab",
                                reason=f"audit: {cc}; label {m['label']!r}",
                            )
                        )
                    elif not inv:
                        cls_new[t] = rc[2]
                        kinds[t] = "oov_to_vocab"
                        corr.append(
                            dict(
                                thing=t,
                                field="scored_class",
                                old=None,
                                new=rc[1],
                                kind="oov_to_vocab",
                                reason=f"audit: {cc}; label {m['label']!r} is out of vocabulary in the scorer",
                            )
                        )
                else:
                    flags.append(
                        dict(
                            thing=t, field="scored_class", status="class text not resolvable, not applied", proposed=cc
                        )
                    )
            elif f["label_ok"] == "unsure":
                flags.append(dict(thing=t, field="scored_class", status="label_ok unsure, not applied", proposed=cc))
        ed = f["edge_ok"]
        if ed in ("no", "no_edge_missing"):
            cp = f["correct_parent"]
            rel = f["correct_relation"] or ""
            pp = parse_parent(cp) if cp else None
            old = m["parents"]
            if pp is None:
                flags.append(
                    dict(
                        thing=t,
                        field="parent",
                        status="edge wrong/missing but no parseable correct parent, not applied",
                        gt_now=old,
                        proposed=cp,
                    )
                )
            elif pp == "none":
                if ed == "no":
                    edge_new[t] = None
                    corr.append(
                        dict(
                            thing=t,
                            field="parent",
                            old=old or None,
                            new=None,
                            kind="edge_removed",
                            reason="audit: edge wrong, no supported anchor; " + cp,
                        )
                    )
                else:
                    flags.append(
                        dict(
                            thing=t,
                            field="parent",
                            status="contradictory verdict (missing edge, parent none), not applied",
                            proposed=cp,
                        )
                    )
            elif pp not in nodes or pp == t:
                flags.append(
                    dict(
                        thing=t,
                        field="parent",
                        status=f"proposed anchor {pp} is not a node of the GT graph, not applied",
                        gt_now=old,
                        proposed=cp,
                        edge_ok=ed,
                    )
                )
            else:
                nv = [pp, "in" if rel.lower().startswith("in") else "on"]
                edge_new[t] = nv
                corr.append(
                    dict(
                        thing=t,
                        field="parent",
                        old=old or None,
                        new=nv,
                        kind="edge_replaced" if old else "edge_added",
                        reason=f"audit: edge_ok={ed}; {cp}",
                    )
                )
        elif ed == "unsure":
            flags.append(
                dict(
                    thing=t,
                    field="parent",
                    status="edge unsure, not applied",
                    proposed=f["correct_parent"],
                    gt_now=m["parents"],
                )
            )
        if f["merge_split"] in ("split_part", "merged_with_neighbour"):
            split.add(t)
            flags.append(
                dict(
                    thing=t,
                    field="merge_split",
                    value=f["merge_split"],
                    status="flag only; GT instances unchanged in the main corrected variant",
                )
            )
        if f["merge_split"] == "unsure":
            unsure.add(t)
        if f["real"] == "unsure":
            unsure.add(t)
            flags.append(dict(thing=t, field="real", value="unsure", status="flag only"))
        if f["small_thing"] == "unsure":
            flags.append(dict(thing=t, field="small_thing", value="unsure", status="flag only"))
    out = dict(
        scene=sc,
        source="outputs/a13/rescore2/gt_both.json: final verdict = Sonnet where Sonnet==Opus, else Opus (i.e. Opus)",
        note=(
            "Proposed post-hoc corrections; the frozen GT and gt_corrections/ of the repo are untouched. "
            "Fields: in_benchmark (unit leaves the denominator), scored_class (null = out of vocabulary), "
            "parent ([anchor,type]; null = no edge)."
        ),
        corrections=corr,
        flags=flags,
    )
    with (CD / f"{sc}.json").open("w") as fh:
        json.dump(out, fh, indent=1)
    return dict(
        excl=excl,
        split=split,
        unsure=unsure,
        cls_new=cls_new,
        edge_new=edge_new,
        kinds=kinds,
        n_corr=len(corr),
        n_flags=len(flags),
    )


def build_gt(gt0, cls_new, edge_new, do_cls, do_edge):
    g = copy.deepcopy(gt0)
    nd = {n["id"]: n for n in g["nodes"]}
    if do_cls:
        for t, c in cls_new.items():
            nd[t]["label"] = ("zz_oov_" + nd[t]["label"].replace(" ", "_")) if c == "__OOV__" else c
    if do_edge:
        g["edges"] = [e for e in g["edges"] if not (e["target"] in edge_new and e["type"] in ("on", "in"))]
        for t, v in edge_new.items():
            if v:
                g["edges"].append(dict(source=v[0], target=t, type=v[1]))
    return g


def drop_big(g_out, g_prime):
    prime = {n["id"] for n in g_prime["nodes"]}
    drop = {
        n["id"]
        for n in g_out["nodes"]
        if n["id"] not in prime and n["level"] == "thing" and max(n["bbox_3d"]["size"]) >= CUT
    }
    return drop


def remove_nodes(g, drop):
    if not drop:
        return g
    g = copy.deepcopy(g)
    g["nodes"] = [n for n in g["nodes"] if n["id"] not in drop]
    g["edges"] = [e for e in g["edges"] if e["source"] not in drop and e["target"] not in drop]
    return g


def pairs_ca(gt, rem_ids, gp, go, a, tau=0.25):
    mapping = B._normalised_label_map(a["label_map"], gt)
    gtn = {n["id"]: n for n in gt["nodes"]}
    removed = [gtn[i] for i in sorted(set(rem_ids))]
    prime = {n["id"] for n in gp["nodes"]}
    ins = sorted((n for n in go["nodes"] if n["level"] == "thing" and n["id"] not in prime), key=lambda n: n["id"])
    if not removed or not ins:
        return []
    gc = [gt_class(n["label"], a["gt_class_map"]) for n in removed]
    pc = [mapping.get(c, c) for c in (B.scored_class(n["label"], None) for n in ins)]
    rc = np.array([n["centroid"] for n in removed], float)
    ic = np.array([n["centroid"] for n in ins], float)
    dist = np.linalg.norm(rc[:, None, :] - ic[None, :, :], axis=2)
    same = np.array([[g == p for p in pc] for g in gc], bool).reshape(len(removed), len(ins))
    allowed = (dist <= tau + B._EPS) & same
    return [(removed[i]["id"], ins[j]["id"]) for i, j in B.assign(dist, allowed)]


def cell(sc_):
    o = {}
    for mode in ("class_aware", "class_agnostic"):
        a = sc_["by_tau"][TAU][mode]
        ac = a["anchor_accuracy"]
        n = sc_["n_removed"]
        o[mode] = dict(
            tp=a["tp"],
            fp=a["fp"],
            fn=a["fn"],
            n_removed=n,
            n_inserted=sc_["n_inserted"],
            anch_aware=round((ac["type_aware_over_removed"] or 0) * n),
            anch_agn=round((ac["type_agnostic_over_removed"] or 0) * n),
            tp_in_vocab=a["tp_in_vocab"],
            n_in_vocab=a["n_removed_in_vocab"],
        )
    return o


def run_scene(sc, meta):
    d = derive(sc, meta["meta"][sc])
    excl, split, unsure = d["excl"], d["split"], d["unsure"]
    VAR = {
        "original": (set(), False, False, False),
        "original_size": (set(), False, False, True),
        "excl_only": (excl, False, False, False),
        "class_only": (set(), True, False, False),
        "edge_only": (set(), False, True, False),
        "corrected": (excl, True, True, False),
        "corrected_size": (excl, True, True, True),
        "corrected_dropsplit": (excl | split, True, True, False),
        "corrected_dropsplit_size": (excl | split, True, True, True),
        "corrected_strict": (excl | split | unsure, True, True, False),
    }
    res = dict(
        scene=sc,
        derived=dict(
            excl=sorted(excl),
            split=sorted(split),
            unsure=sorted(unsure),
            cls_new=d["cls_new"],
            edge_new=d["edge_new"],
            kinds=d["kinds"],
            n_corr=d["n_corr"],
            n_flags=d["n_flags"],
        ),
        models={},
    )
    for m, h in (("sam3", "d6dcbbcf"), ("gdino_sam2", "3c2bf3a5")):
        rd = OUTPUTS / "a12/runs" / f"{sc}_{m}_iphone_{h}"
        man = jl(rd / "manifest.json")
        cfg = man["config"]
        b = cfg["benchmark"]
        gt0 = jl(recorded([i["path"] for i in man["inputs"] if i["role"] == "gt_graph"][0]))
        a = dict(
            size_edges=tuple(b["size_edges"]),
            taus=tuple(b["taus"]),
            gate_g=b["duplicate_gate"],
            label_map=cfg.get("synonyms") or {},
            gt_class_map=cmap if man.get("gt_class_map_applied") else None,
            in_vocab_labels=VOCAB,
        )
        GTS = {k: build_gt(gt0, d["cls_new"], d["edge_new"], c, e) for k, (dr, c, e, s) in VAR.items()}
        mres = {k: {} for k in VAR}
        matched = {}
        exact = True
        for seed in b["seeds"]:
            dd = rd / "removal" / str(seed)
            gp = jl(dd / "g_prime.json")
            go = jl(dd / "g_out.json")
            rem = jl(dd / "removed.json")["removed_ids"]
            stored = jl(dd / "score.json")
            bigset = drop_big(go, gp)
            go_big = remove_nodes(go, bigset)
            for k, (dr, _c, _e, s) in VAR.items():
                g_o = go_big if s else go
                full_pairs = pairs_ca(GTS[k], rem, gp, g_o, a)
                if k == "original":
                    mj = jl(dd / "matches.json")[TAU]["class_aware"]["tp"]
                    assert sorted((x["removed_id"], x["pred_id"]) for x in mj) == sorted(full_pairs), (sc, m, seed)
                dpred = {p for r_, p in full_pairs if r_ in dr}
                g_o2 = remove_nodes(g_o, dpred)
                ids = [r for r in rem if r not in dr]
                sc_ = score(GTS[k], ids, gp, g_o2, **a)
                if k == "original":
                    exact &= sc_ == stored
                mres[k][str(seed)] = cell(sc_)
                mres[k][str(seed)]["n_pred_dropped_matched_to_excluded"] = len(dpred)
                mres[k][str(seed)]["n_big_dropped"] = len(bigset) if s else 0
                if k in ("original", "corrected", "corrected_size", "original_size"):
                    kept = [(r_, p) for r_, p in full_pairs if r_ not in dr]
                    matched.setdefault(k, {})[str(seed)] = sorted(r_ for r_, _ in kept)
        assert exact, (sc, m, "original does not reproduce stored score.json")
        res["models"][m] = dict(cells=mres, matched=matched)
    with (W / "out" / f"{sc}.json").open("w") as fh:
        json.dump(res, fh)


def main():
    load_inputs()
    meta = jl(W / "meta.json")
    for sc in sys.argv[1:]:
        t = time.time()
        run_scene(sc, meta)
        print(sc, "ok", round(time.time() - t, 1), "s", flush=True)


if __name__ == "__main__":
    main()
