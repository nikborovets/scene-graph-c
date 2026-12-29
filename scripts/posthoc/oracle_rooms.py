"""Per-room summary of the oracle-mask runs (GT masks) in the four new rooms, pooled over the 3 removal seeds.

The runs themselves were made with the pipeline, one per scene and downstream, for the scenes 09c1414f1b, 5942004064,
578511c8a9 and c50d2d1d42 and <downstream> sam3dn and gdinodn:

  python scripts/run_pipeline.py --outputs <outputs>/a13/oracle --scene <scene> \\
      --frozen-config configs/frozen/analysis/oracle_<downstream>.json --evaluation-run

With that --outputs the pipeline looks for its inputs (gt_graphs/, visibility/) under <outputs>/a13/oracle; for the
stored runs these were links to the folders of the same names in the outputs root.

usage: python oracle_rooms.py <scene> [<scene> ...]
reads: POSTHOC/a13/oracle/runs/<scene>_oracle_iphone_<hash>/removal/<seed>/{score,failures}.json
       (another folder of run folders can be given in the environment variable RR)
writes: standard output, one line per scene (stored as POSTHOC/a13/oracle/pooled_diag.txt)
serves: report section 4.11 (oracle masks in new rooms), notebook 13
"""

from __future__ import annotations

import glob
import json
import os
import sys
from pathlib import Path

from paths import POSTHOC


def load(p):
    return json.loads(Path(p).read_text())


def agg(runroot, scene):
    """Counts and metrics of one scene, per config hash (class-aware, tau 0.25)."""
    out = {}
    for d in sorted(glob.glob(f"{runroot}/{scene}_oracle_iphone_*")):  # noqa: PTH207
        h = d.rsplit("_", 1)[1]
        tp = fp = fn = 0
        f1s = []
        an = 0
        nrem = 0
        tpv = 0
        nrv = 0
        lost = {}
        for s in (0, 1, 2):
            sc = load(f"{d}/removal/{s}/score.json")["by_tau"]["0.25"]["class_aware"]
            tp += sc["tp"]
            fp += sc["fp"]
            fn += sc["fn"]
            f1s.append(sc["f1"])
            a = sc["anchor_accuracy"]
            nr = sc["tp"] + sc["fn"]
            an += a["type_aware_over_removed"] * nr
            nrem += nr
            tpv += sc["tp_in_vocab"]
            nrv += sc["n_removed_in_vocab"]
            fl = load(f"{d}/removal/{s}/failures.json")["by_tau"]["0.25"]
            for k, v in fl["counts"].items():
                lost[k] = lost.get(k, 0) + v
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn)
        out[h] = dict(
            units=nrem,
            tp=tp,
            fp=fp,
            fn=fn,
            R=round(recall, 3),
            P=round(precision, 3),
            F1pool=round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0,
            F1seedmean=round(sum(f1s) / 3, 3),
            anchor=round(an / nrem, 3),
            Rvocab=round(tpv / nrv, 3),
            lost=lost,
        )
    return out


def main() -> None:
    runroot = os.environ.get("RR", str(POSTHOC / "a13/oracle/runs"))
    for sc in sys.argv[1:]:
        print(sc, json.dumps(agg(runroot, sc), indent=None))


if __name__ == "__main__":
    main()
