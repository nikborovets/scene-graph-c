"""Collect, per large-set scene, the removed things and their ground-truth facts for the rescoring of the label audit.

For each of the 40 scenes: GT label, scorer class, on/in parents, box size and removal seeds of every thing
removed in at least one of seeds 0-2, and the GT nodes. 674 things, 858 units in total. Serves report section 4.11
("label audit of the removed things") and notebook 13 (part A).

This is the input of label_audit_rescore.py and label_audit_table.py, not of the judges. The script that rendered the
crops and facts for the judges is not in the repository.

Usage:
    python label_audit_prep.py

Reads configs/held_out_b3.json, the GT class map and the a12/runs of the pipeline outputs (manifest, GT graph,
removed.json). Writes a13/rescore2/meta.json, which holds ScanNet++ labels and stays outside the repository.
"""

from __future__ import annotations

import json

from paths import OUTPUTS, POSTHOC, REPO, recorded

from scene_graph_c.classes import gt_class, load_gt_class_map, normalise_label


def jl(p):
    with p.open() as fh:
        return json.load(fh)


def main():
    order = jl(REPO / "configs/held_out_b3.json")["order"]
    _n, cmap = load_gt_class_map()
    vocab = set(cmap)
    meta = {}
    for sc in order:
        rd = OUTPUTS / "a12/runs" / f"{sc}_sam3_iphone_d6dcbbcf"
        man = jl(rd / "manifest.json")
        gtp = [i["path"] for i in man["inputs"] if i["role"] == "gt_graph"][0]
        gt = jl(recorded(gtp))
        nodes = {n["id"]: n for n in gt["nodes"]}
        par = {}
        for e in gt["edges"]:
            if e["type"] in ("on", "in"):
                par.setdefault(e["target"], []).append([e["source"], e["type"]])
        units = {}
        for s in (0, 1, 2):
            for t in jl(rd / "removal" / str(s) / "removed.json")["removed_ids"]:
                units.setdefault(t, []).append(s)
        # same removal in the Grounding DINO run?
        rd2 = OUTPUTS / "a12/runs" / f"{sc}_gdino_sam2_iphone_3c2bf3a5"
        same = all(
            jl(rd / "removal" / str(s) / "removed.json")["removed_ids"]
            == jl(rd2 / "removal" / str(s) / "removed.json")["removed_ids"]
            for s in (0, 1, 2)
        )
        meta[sc] = dict(
            gt_path=gtp,
            gt_class_map_applied=man.get("gt_class_map_applied"),
            same_removal=same,
            n_things=sum(n["level"] == "thing" for n in gt["nodes"]),
            things={
                t: dict(
                    label=nodes[t]["label"],
                    cls=gt_class(nodes[t]["label"], cmap),
                    in_vocab=normalise_label(nodes[t]["label"]) in vocab,
                    parents=par.get(t, []),
                    seeds=s,
                    size=(nodes[t]["bbox_3d"] or {}).get("size"),
                )
                for t, s in units.items()
            },
            node_ids=sorted(nodes),
            node_levels={k: v["level"] for k, v in nodes.items()},
            node_labels={k: v["label"] for k, v in nodes.items()},
        )
        print(
            sc,
            len(units),
            sum(len(v["seeds"]) for v in meta[sc]["things"].values()),
            same,
            meta[sc]["gt_class_map_applied"],
            flush=True,
        )
    out = POSTHOC / "a13/rescore2/meta.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        json.dump(dict(meta=meta, vocab_classes=sorted(set(cmap.values())), n_vocab_keys=len(vocab)), fh)


if __name__ == "__main__":
    main()
