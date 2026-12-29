"""Notebook 14: build the wider, dataset-level vocabulary (post hoc experiment, not a frozen configuration).

    python scripts/build_vocabulary_n14.py \
        --top100-instance <scannetpp>/metadata/semantic_benchmark/top100_instance.txt \
        --map-benchmark <scannetpp>/metadata/semantic_benchmark/map_benchmark.csv --out configs/vocabulary_n14.json

Rule (declared in docs/notebook/14-wider-vocabulary.md before any segmentation):

* The base is the frozen vocabulary (``configs/vocabulary.json``, version 2). Its 24 classes, prompts, ``gt_labels``,
  ``class_merges`` and anchors are copied unchanged, so every formerly in-vocabulary GT thing keeps its class.
* Candidates are the classes of ScanNet++'s own instance benchmark list (``top100_instance.txt``, chosen by the dataset
  authors), in file order. No label of any scene we test on is read.
* A candidate is dropped if it is an anchor (``classes.anchor_class``), if the GT builder would never make it a thing
  by its label (``classes.is_excluded_from_small``: structure, fixtures, seats, junk), or if it is already covered by
  the base (its normalised name is a base class name or a base ``gt_labels`` entry).
* A kept class gets the prompt = its name, and as ``gt_labels`` its name plus every raw label that ScanNet++'s
  ``map_benchmark.csv`` maps to it (column ``instance_map_to``), minus labels that are already in the base map, that
  are anchors or excluded, or that an earlier kept class already took.
* New classes are appended after the base classes, so the prompt order of the base is unchanged.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.classes import (  # noqa: E402
    VOCABULARY_JSON,
    anchor_class,
    build_gt_class_map,
    is_excluded_from_small,
    normalise_label,
)


def build(base: dict, top100_instance: list[str], benchmark_map: dict[str, str]) -> tuple[dict, dict]:
    """(new vocabulary dict, report of what was kept and dropped and why)."""
    base_map = build_gt_class_map(base)
    covered = set(base_map) | {normalise_label(c["name"]) for c in base["classes"]}
    taken = set(covered)
    kept, dropped = [], []
    for name in top100_instance:
        key = normalise_label(name)
        if anchor_class(name) is not None:
            dropped.append([name, "anchor"])
        elif is_excluded_from_small(name):
            dropped.append([name, "excluded by label (structure, fixture, seat or junk)"])
        elif key in covered:
            dropped.append([name, "covered by the base vocabulary"])
        else:
            raws = [name] + sorted(r for r, dst in benchmark_map.items() if dst == name and r != name)
            labels = []
            for r in raws:
                k = normalise_label(r)
                if k in taken or anchor_class(r) is not None or is_excluded_from_small(r):
                    continue
                taken.add(k)
                labels.append(r)
            if not labels:
                dropped.append([name, "no free GT label"])
                continue
            kept.append({"name": name, "prompt": name, "gt_labels": labels})
    doc = dict(base)
    doc["version"] = "n14 (post hoc, notebook 14)"
    doc["frozen"] = "NOT a frozen vocabulary: post hoc experiment of notebook 14 (2026-12-15)"
    doc["source"] = (
        "base: configs/vocabulary.json version 2 (24 classes, unchanged); added: ScanNet++ top100_instance.txt classes"
        " that are not anchors, not excluded by label and not covered by the base, with gt_labels from"
        " map_benchmark.csv (instance_map_to); see scripts/build_vocabulary_n14.py"
    )
    doc["classes"] = list(base["classes"]) + kept
    doc["notes"] = list(base.get("notes", [])) + [
        "n14: classes after the 24 base classes are the dataset-level additions of notebook 14 (post hoc)."
    ]
    build_gt_class_map(doc)  # raises if a label belongs to two classes
    return doc, {"kept": [c["name"] for c in kept], "dropped": dropped, "n_base": len(base["classes"])}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--top100-instance", required=True)
    p.add_argument("--map-benchmark", required=True)
    p.add_argument("--base", default=str(VOCABULARY_JSON))
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)
    names = [ln.strip() for ln in Path(args.top100_instance).read_text().splitlines() if ln.strip()]
    with Path(args.map_benchmark).open(newline="") as f:
        bmap = {
            row["class"].strip(): row["instance_map_to"].strip() for row in csv.DictReader(f) if row["instance_map_to"]
        }
    doc, report = build(json.loads(Path(args.base).read_text()), names, bmap)
    Path(args.out).write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
