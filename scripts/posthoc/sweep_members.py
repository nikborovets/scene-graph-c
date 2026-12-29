"""Member table of the adjudicated false-positive items of the large set, for the room precision of the sweep.

One row per (scene, model, seed, node) with class, centroid, max side and the final category of the item's verdict,
taken from the frozen runs' g_out.json. The final category is the verdict of the Opus judge ("Opus-final" in the note
of the output). sweep_table.py matches these nodes to the false positives of the swept points. Reads JSON only (standard
library).

usage: python sweep_members.py
reads: POSTHOC/a13/fp_full/verdicts_final.json, OUTPUTS/a12/runs/<run>/removal/<seed>/g_out.json
writes: POSTHOC/n15/adjudicated_members.json
serves: report section 4.12, notebook 15
"""

from __future__ import annotations

import json

from paths import OUTPUTS, POSTHOC

HASH = {"sam3": "d6dcbbcf", "gdino_sam2": "3c2bf3a5"}


def main() -> None:
    items = json.loads((POSTHOC / "a13/fp_full/verdicts_final.json").read_text())["items"]
    rows, cache = [], {}
    for it in items:
        if it["block"] != "large":
            continue
        run = OUTPUTS / "a12/runs" / f"{it['scene']}_{it['model']}_iphone_{HASH[it['model']]}"
        for seed, node in it["members"]:
            key = (run, seed)
            if key not in cache:
                g = json.loads((run / "removal" / str(seed) / "g_out.json").read_text())
                cache = {key: {n["id"]: n for n in g["nodes"]}}
            n = cache[key][node]
            assert n["label"] == it["pred_class"], (it["id"], n["label"], it["pred_class"])
            rows.append(
                {
                    "item": it["id"],
                    "scene": it["scene"],
                    "model": it["model"],
                    "seed": int(seed),
                    "node": node,
                    "label": n["label"],
                    "centroid": n["centroid"],
                    "max_side": max(n["bbox_3d"]["size"]),
                    "category": it["final_category"],
                }
            )
    out = POSTHOC / "n15/adjudicated_members.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"note": "large-set members of the Opus-final verdicts", "rows": rows}))
    print(len(rows), "members from", sum(it["block"] == "large" for it in items), "items")


if __name__ == "__main__":
    main()
