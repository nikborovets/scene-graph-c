"""The D-6 three-scene selection rule over grid files of ``run_pipeline.py --grid`` (one file per scene).

    python scripts/select_cells.py outputs/runs/{cc5237fd77,acd95847c5,f9f95681fd}_grid_<name>.json

Every file must have the same axes and cells in the same order. For each cell, F1 is the seed-mean class-aware F1 at
tau 0.25 of that scene (``rows[i].f1``; undefined counts as 0). Rule (D-6): the highest mean over the scenes; among
cells within 0.01 of it, the smallest worst-case shortfall from each scene's own best cell; remaining ties go to the
earlier cell. Prints a table and writes JSON (``--out``) with every cell and the pick.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

WITHIN = 0.01


def select(grids: list[dict]) -> dict:
    """The rule's pick over ``grids`` (loaded grid files) and the per-cell table."""
    settings = [r["settings"] for r in grids[0]["rows"]]
    for g in grids[1:]:
        if [r["settings"] for r in g["rows"]] != settings:
            raise ValueError("the grid files do not have the same cells in the same order")
    f1 = [[float(r["f1"] or 0.0) for r in g["rows"]] for g in grids]  # scene x cell
    best = [max(row) for row in f1]
    cells = []
    for i, s in enumerate(settings):
        per = [f1[k][i] for k in range(len(grids))]
        cells.append(
            {
                "index": i,
                "settings": s,
                "f1_per_scene": per,
                "mean": sum(per) / len(per),
                "worst_shortfall": max(b - v for b, v in zip(best, per, strict=True)),
            }
        )
    top = max(c["mean"] for c in cells)
    near = [c for c in cells if c["mean"] >= top - WITHIN - 1e-12]
    pick = min(near, key=lambda c: (round(c["worst_shortfall"], 12), c["index"]))
    return {"scenes": [g["scene"] for g in grids], "cells": cells, "top_mean": top, "pick": pick}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("grids", nargs="+", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    res = select([json.loads(f.read_text()) for f in args.grids])
    for c in res["cells"]:
        mark = "  <- pick" if c["index"] == res["pick"]["index"] else ""
        per = " ".join(f"{v:.3f}" for v in c["f1_per_scene"])
        print(f"{c['index']:2d} {c['settings']}  mean {c['mean']:.3f}  per scene {per}  "
              f"shortfall {c['worst_shortfall']:.3f}{mark}")  # fmt: skip
    if args.out:
        args.out.write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
