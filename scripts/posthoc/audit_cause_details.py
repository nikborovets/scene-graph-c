"""Which classes and scenes the three largest causes of misses come from, and how well those things were seen.

Large set only. Prints, per model, the top classes and scenes of the units lost at the support ratio, with masks only
below the score threshold, or lost at the k filter, and the median number of frames visible for the first two causes.

usage: python audit_cause_details.py > POSTHOC/a13/fn/extra.txt
reads: POSTHOC/a13/fn/out/*.json (written by audit_run.py), REPO/configs/held_out_b3.json
writes: standard output only
serves: report sections 4.11 and 5 (the medians of frames visible), notebook 13
"""

from __future__ import annotations

import statistics as st
from collections import Counter

import audit_causes as agg


def large_set_misses(results, model, cause_name):
    """(scene, unit, thing) of every missed large-set unit of ``model`` with that cause."""
    for (scene, m), r in results.items():
        if m != model or r["block"] != "large":
            continue
        for u in r["units"]:
            if u["matched"]:
                continue
            th = r["things"][u["thing"]]
            if agg.cause(u, th, int(u["thing"].removeprefix("obj_")))[0] == cause_name:
                yield scene, u, th


def main() -> None:
    results = agg.load_jobs()
    for m in agg.MODELS:
        for cs in ("lost_at_support_ratio", "masks_only_below_threshold", "lost_at_k"):
            classes = Counter()
            scenes = Counter()
            for scene, _u, th in large_set_misses(results, m, cs):
                classes[th["label"]] += 1
                scenes[scene] += 1
            print(
                m,
                cs,
                "top classes",
                classes.most_common(6),
                "top scenes",
                scenes.most_common(4),
                "n scenes",
                len(scenes),
            )
    # frames_vis among masks_only_below / lost_at_support for the large set
    for m in agg.MODELS:
        for cs in ("lost_at_support_ratio", "masks_only_below_threshold"):
            v = [th["frames_vis"] for _scene, _u, th in large_set_misses(results, m, cs)]
            print(m, cs, "median frames_vis", st.median(v), "share >25:", sum(x > 25 for x in v) / len(v), len(v))


if __name__ == "__main__":
    main()
