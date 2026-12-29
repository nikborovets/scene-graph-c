"""Write docs/tables/n13_verdicts.json: the verdicts on the 767 false-positive items (section 4.11, notebook 13).

    python scripts/posthoc/fp_verdicts.py --out docs/tables/n13_verdicts.json

Reads the full verdict file ``a13/fp_full/verdicts_final.json`` and the item manifests ``a13/fp_full/manifests/`` under
``SGC_POSTHOC`` and keeps only what ``FIELDS`` names. Everything else stays out: pictures, coordinates, box geometry and
the judges' free text. Predicted classes are given only as counts summed over scenes (``class_counts``).
fp_table.py recomputes the numbers of the report from this file.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

from paths import POSTHOC, REPO

SMALL_THING_M = 0.5  # the thing definition (D-2): max box side below this
FIELDS = {
    "id": "<sam3 or gdino>_<scene>_<number>. One item = the false positives of one scene, model and predicted class "
    "over the three removal seeds, joined when their centroids are at most 5 cm apart (single linkage)",
    "scene": "ScanNet++ scene id",
    "model": "sam3 or gdino_sam2",
    "sonnet": "category given by the first judge (Claude Sonnet), every item",
    "sonnet_second": "category given by a second Sonnet judge, every 5th batch; null elsewhere",
    "opus": "category given by the independent Opus judge, every item",
    "final": "the category used in the report; equals opus (amendment 2 of notebook 13)",
    "n_fps": "how many seed-level false positives the item stands for; they add up to 2,336",
    "size": f"longest box side of the item's highest-scoring node: small = below {SMALL_THING_M} m, large = the rest",
}
CATEGORIES = {  # the rubric the judges were given
    "real_unlabelled_object": "a real object of the predicted kind (or a close synonym) is there, and none of the "
    "ground-truth things within 0.5 m is it",
    "real_object_other_label": "a real object is there and it is one of those ground-truth things (removed or still in "
    "the graph), under another label",
    "duplicate_or_fragment": "a second node or a fragment of an object that already has a matched prediction, or that "
    "is a remaining ground-truth thing of the same kind",
    "furniture_or_structure_part": "a part of furniture, of the building, of an appliance or of a fixture, not a "
    "separate small object",
    "nothing_there": "texture, print, reflection, shadow, screen content or an empty region",
    "right_object_wrong_place": "the removed thing itself, but the predicted centroid is more than 0.25 m from it",
    "unsure": "the crops do not let the judge decide",
}


CLASS_COUNTS = (
    "seed-level false positives by model, scene set (large = the 40 scenes of configs/held_out_b3.json, other = the 7 "
    "evaluation and extended scenes), final category, size and predicted class, summed over the scenes"
)


def build(verdicts: list[dict], max_side: dict[str, float], large_set: set[str]) -> dict:
    items = []
    counts: collections.Counter = collections.Counter()
    for v in sorted(verdicts, key=lambda v: v["id"]):
        if v["final_category"] != v["opus"]:
            raise ValueError(f"{v['id']}: the final category is not the Opus verdict")
        given = [v["sonnet_a"], v["opus"], *([v["sonnet_b"]] if v["sonnet_b"] else [])]
        if not set(given) <= set(CATEGORIES):
            raise ValueError(f"{v['id']}: unknown category in {given}")
        items.append(
            {
                "id": v["id"],
                "scene": v["scene"],
                "model": v["model"],
                "sonnet": v["sonnet_a"],
                "sonnet_second": v["sonnet_b"],
                "opus": v["opus"],
                "final": v["final_category"],
                "n_fps": len(v["members"]),
                "size": "small" if max_side[v["id"]] < SMALL_THING_M else "large",
            }
        )
        group = "large" if v["scene"] in large_set else "other"
        counts[v["model"], group, v["final_category"], items[-1]["size"], v["pred_class"]] += len(v["members"])
    if len({i["id"] for i in items}) != len(items) or any(set(i) != set(FIELDS) for i in items):
        raise ValueError("ids are not unique or a field is not described")
    return {
        "note": "Notebook 13, full adjudication: every false positive of both frozen models on the 47 held-out scenes "
        "(3 removal seeds, tau 0.25 m, class-aware). The verdicts were given by language-model agents from rendered "
        "crops, not by people.",
        "fields": FIELDS,
        "categories": CATEGORIES,
        "class_counts": {
            "note": CLASS_COUNTS,
            "columns": ["model", "set", "final", "size", "predicted_class", "n_fps"],
            "rows": [[*k, n] for k, n in sorted(counts.items(), key=lambda kv: (*kv[0][:4], -kv[1], kv[0][4]))],
        },
        "items": items,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    src = POSTHOC / "a13" / "fp_full"
    verdicts = json.loads((src / "verdicts_final.json").read_text())["items"]
    manifests = [json.loads(f.read_text())["items"] for f in sorted((src / "manifests").glob("batch_*.json"))]
    large_set = set(json.loads((REPO / "configs" / "held_out_b3.json").read_text())["order"])
    table = build(verdicts, {i["fp_id"]: max(i["bbox_size"]) for items in manifests for i in items}, large_set)
    counted = table["class_counts"]
    text = json.dumps(table | {"class_counts": counted | {"rows": ["ROWS"]}, "items": ["ITEMS"]}, indent=1)
    for mark, rows in (("ROWS", counted["rows"]), ("ITEMS", table["items"])):  # one row or item per line
        indent = text[: text.index(f'"{mark}"')].rsplit("\n", 1)[1]
        text = text.replace(f'"{mark}"', f",\n{indent}".join(json.dumps(x) for x in rows))
    args.out.write_text(text + "\n")
    print(f"{len(table['items'])} items written to {args.out}")


if __name__ == "__main__":
    main()
