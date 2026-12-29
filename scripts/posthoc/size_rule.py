"""The prediction-side size rule applied post hoc to stored runs, and the corrected stage table.

Size rule: an inserted node whose fused box has a max side of 0.5 m or more is dropped from g_out, and the seed is
re-scored (the stored g_out is also re-scored unchanged, to check that it reproduces the stored score). Stage table:
a removed thing counted as lost in fusion but with detections in fewer than k = 3 frames is moved to never_segmented.

usage: python size_rule.py <group> <folder of run folders, relative to the outputs root> [pattern]
  The stored groups:
    sel    a8/o/runs  '*_iphone_d6dcbbcf' and '*_iphone_3c2bf3a5'
    eval   runs       '*_iphone_d6dcbbcf' and '*_iphone_3c2bf3a5'
    ext    a11/runs
    large  a12/runs
    orc    a8/o/runs  '*_oracle_iphone_*', and a13/oracle/runs
reads: the run folders (under POSTHOC for a13/, n14/, n15/, else under OUTPUTS) and the GT graph each manifest names
writes: POSTHOC/a13/fix_size/runs/<group>__<run>.json (size_rule_table.py pools them)
serves: report section 4.11 (fixes 1 and 3), notebook 13
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import copy  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from paths import OUTPUTS, POSTHOC, recorded  # noqa: E402

from scene_graph_c.benchmark import score  # noqa: E402
from scene_graph_c.classes import load_gt_class_map  # noqa: E402

W = POSTHOC / "a13/fix_size"
TAU = "0.25"
CUT = 0.5
K = 3
POSTHOC_DIRS = ("a13", "n14", "n15")


def input_path(path):
    """A path recorded in a run manifest; the post hoc folders are looked up under POSTHOC."""
    p = Path(path)
    if p.is_relative_to("/outputs"):
        rel = p.relative_to("/outputs")
        if rel.parts and rel.parts[0] in POSTHOC_DIRS:
            return POSTHOC / rel
    return recorded(p)


def cell(sc):
    out = {}
    for mode in ("class_aware", "class_agnostic"):
        a = sc["by_tau"][TAU][mode]
        ac = a["anchor_accuracy"]
        n = sc["n_removed"]
        out[mode] = dict(
            tp=a["tp"],
            fp=a["fp"],
            fn=a["fn"],
            n_removed=n,
            n_inserted=sc["n_inserted"],
            anch_aware_removed=round((ac["type_aware_over_removed"] or 0) * n),
            anch_agn_removed=round((ac["type_agnostic_over_removed"] or 0) * n),
            tp_in_vocab=a["tp_in_vocab"],
            n_in_vocab=a["n_removed_in_vocab"],
        )
    return out


def drop_big(g_out, g_prime):
    prime = {n["id"] for n in g_prime["nodes"]}
    drop = {
        n["id"]
        for n in g_out["nodes"]
        if n["id"] not in prime and n["level"] == "thing" and max(n["bbox_3d"]["size"]) >= CUT
    }
    g = copy.deepcopy(g_out)
    g["nodes"] = [n for n in g["nodes"] if n["id"] not in drop]
    g["edges"] = [e for e in g["edges"] if e["source"] not in drop and e["target"] not in drop]
    return g, drop


def job(group, run, base):
    """One run folder ``base / run``; ``run`` is relative to the outputs root and is stored in the result."""
    _names, cmap = load_gt_class_map()
    vocab = set(cmap)
    rd = base / run
    man = json.loads((rd / "manifest.json").read_text())
    cfg = man["config"]
    gtp = [i["path"] for i in man["inputs"] if i["role"] == "gt_graph"][0]
    gt = json.loads(input_path(gtp).read_text())
    b = cfg["benchmark"]
    args = dict(
        size_edges=tuple(b["size_edges"]),
        taus=tuple(b["taus"]),
        gate_g=b["duplicate_gate"],
        label_map=cfg.get("synonyms") or {},
        gt_class_map=cmap if man.get("gt_class_map_applied") else None,
        in_vocab_labels=vocab,
    )
    res = dict(
        group=group,
        run=run,
        scene=man["scene"],
        segmenter=cfg["segmenter"],
        config_hash=man["config_hash"],
        seeds={},
    )
    frames = None
    dn = rd / "detections.npz"
    if dn.exists():
        with np.load(dn) as z:
            fr, inst = z["frame"], z["instance_id"]
        frames = {}
        for f, i in zip(fr.tolist(), inst.tolist(), strict=False):
            if i >= 0:
                frames.setdefault(i, set()).add(f)
    for seed in b["seeds"]:
        d = rd / "removal" / str(seed)
        gp = json.loads((d / "g_prime.json").read_text())
        go = json.loads((d / "g_out.json").read_text())
        rem = json.loads((d / "removed.json").read_text())["removed_ids"]
        stored = json.loads((d / "score.json").read_text())
        sc0 = score(gt, rem, gp, go, **args)
        exact = sc0 == stored
        go2, drop = drop_big(go, gp)
        sc1 = score(gt, rem, gp, go2, **args)
        m = json.loads((d / "matches.json").read_text())[TAU]["class_aware"]
        nodes = {n["id"]: n for n in go["nodes"]}
        tps = m["tp"]
        fps = m["fp"]
        tp_lost = [
            dict(
                removed=t["removed_id"],
                pred=t["pred_id"],
                label=nodes[t["pred_id"]]["label"],
                size=nodes[t["pred_id"]]["bbox_3d"]["size"],
            )
            for t in tps
            if t["pred_id"] in drop
        ]
        fp_ids = [f["pred_id"] for f in fps]
        r = dict(
            exact_reproduction=exact,
            before=cell(stored),
            before_rescored=cell(sc0),
            after=cell(sc1),
            n_dropped=len(drop),
            n_dropped_fp=sum(p in drop for p in fp_ids),
            n_tp_lost=len(tp_lost),
            tp_lost=tp_lost,
            n_inserted=sc0["n_inserted"],
            n_in_vocab=sc0["by_tau"][TAU]["class_aware"]["n_removed_in_vocab"],
        )
        # stage decomposition
        fpath = d / "failures.json"
        if fpath.exists():
            fl = json.loads(fpath.read_text())["by_tau"][TAU]["recall_decomposition"]
            per = fl["per_removed"]
            st = {}
            st_c = {}
            for t, s in per.items():
                st[s] = st.get(s, 0) + 1
                s2 = s
                if frames is not None and s.startswith("fusion_") and len(frames.get(int(t.split("_")[1]), ())) < K:
                    s2 = "never_segmented"
                    r.setdefault("moved", []).append(t)
                st_c[s2] = st_c.get(s2, 0) + 1
            r["stage"] = st
            r["stage_corrected"] = st_c
            r["stage_counts_file"] = fl["counts"]
            r["n_moved"] = len(r.get("moved", []))
        res["seeds"][str(seed)] = r
    return res


def main() -> None:
    group, root = sys.argv[1], sys.argv[2]
    pat = sys.argv[3] if len(sys.argv) > 3 else "*"
    base = POSTHOC if Path(root).parts[0] in POSTHOC_DIRS else OUTPUTS
    (W / "runs").mkdir(parents=True, exist_ok=True)
    for rd in sorted(glob.glob(str(base / root / pat))):  # noqa: PTH207
        run = os.path.relpath(rd, base)
        r = job(group, run, base)
        (W / "runs" / f"{group}__{Path(rd).name}.json").write_text(json.dumps(r))
        ex = all(s["exact_reproduction"] for s in r["seeds"].values())
        print(run, "exact" if ex else "MISMATCH", flush=True)


if __name__ == "__main__":
    main()
