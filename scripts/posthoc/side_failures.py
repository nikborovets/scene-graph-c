"""Failure details of the side experiment with bigger objects: large-object runs against the small-object runs.

Pooled recall decomposition (sub-causes) and false-positive breakdown at tau 0.25, class-aware, over 7 scenes, taken
from the summary.json of the runs.

Usage: python side_failures.py <out.json>
       (the stored file is SGC_POSTHOC/a13/large_side/analysis/failures_detail.json)
Reads: SGC_POSTHOC/a13/large_side/a14/root/runs (large-object runs; their builder is not in this repo) and
SGC_OUTPUTS/a9, a12/runs (frozen small-object runs). Writes: <out.json>, also prints a summary. Standard library only.
Serves: report section 4.11 (side experiment: bigger objects), notebook 13.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from paths import OUTPUTS, POSTHOC

SEL = ["cc5237fd77", "acd95847c5", "f9f95681fd"]
ALL = SEL + ["bde1e479ad", "21d970d8de", "c4c04e6d6c", "ac48a9b736"]


def main() -> None:
    runs = {
        "large": lambda s: POSTHOC / "a13/large_side/a14/root/runs" / f"{s}_sam3_iphone_d6dcbbcf",
        "small": lambda s: OUTPUTS / ("a9" if s in SEL else "a12") / "runs" / f"{s}_sam3_iphone_d6dcbbcf",
    }
    out = {}
    for k, f in runs.items():
        tot, fpo, fps, per = {}, {}, {}, {}
        for s in ALL:
            d = json.loads((f(s) / "summary.json").read_text())["failures"]["0.25"]
            rd = d["recall_decomposition"]["total_over_seeds"]
            per[s] = rd
            for a, b in rd.items():
                tot[a] = tot.get(a, 0) + b
            for a, b in d["fp_origin_total_over_seeds"].items():
                fpo[a] = fpo.get(a, 0) + b
            for a, b in d["fp_scorer_total_over_seeds"].items():
                fps[a] = fps.get(a, 0) + b
        out[k] = {"recall_decomposition_total": tot, "fp_origin": fpo, "fp_scorer": fps, "per_scene": per}
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))
    keys = ("recall_decomposition_total", "fp_origin", "fp_scorer")
    print(json.dumps({k: {a: v[a] for a in keys} for k, v in out.items()}, indent=1))
    for s in ALL:
        print(s, {a: b for a, b in out["large"]["per_scene"][s].items() if b})


if __name__ == "__main__":
    main()
