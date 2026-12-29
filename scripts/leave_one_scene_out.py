"""Notebook 16: leave-one-scene-out check of the two operating points (post hoc). CPU only, read-only on the grids.

    python scripts/leave_one_scene_out.py --outputs <outputs root> --out docs/tables/n16_loso.json
    python scripts/leave_one_scene_out.py --check docs/tables/n16_loso.json   # no server needed

Declared in docs/notebook/16-leave-one-scene-out.md before it ran. The grid files of the final regrid (``grid_files`` of
``configs/frozen/<model>.json``; paths under ``/outputs`` are read under ``--outputs``) hold one min_score and
containment setting each and are joined into one grid per scene in the declared cell order. The D-6 rule
(``select_cells.select``) then picks a cell on two scenes, and that cell is read off on the third, for the three folds
of each model. Before that, the rule on all three scenes must return the frozen cell; otherwise the script stops.
``--check`` repeats everything but ``left_out_counts`` from the per-cell F1 stored in the table and compares.

``near_top_on_two`` and ``left_out_counts`` were added after the folds were read, to explain them.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from select_cells import WITHIN, select  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
MODELS = ("sam3", "gdino_sam2")
AXES = ("segdet.min_score", "segdet.containment_keep", "fusion.fuse_overlap", "support.min_support", "fusion.k", "gate")
CONTAINMENT = ("off", "larger", "higher_score")  # declared order; the numeric axes are ascending


def order_key(settings: dict[str, Any]) -> tuple:
    """Sort key of the declared cell order (first axis slowest)."""
    return tuple(CONTAINMENT.index(settings[a]) if a == "segdet.containment_keep" else settings[a] for a in AXES)


def split_config(config: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The values of the six axes in a run config, and the config without them."""
    rest = json.loads(json.dumps(config))
    values = {}
    for axis in AXES:
        section, _, key = axis.rpartition(".")
        values[axis] = (rest[section] if section else rest).pop(key)
    return values, rest


def with_all_axes(part: dict, frozen_config: dict[str, Any]) -> dict:
    """A partial grid file with all six values in every row: the axes it does not vary come from its base config.
    Everything outside the six axes must equal the frozen config."""
    base, rest = split_config(part["base_config"])
    if rest != split_config(frozen_config)[1]:
        raise ValueError(f"{part['scene']}: a grid file differs from the frozen config outside the six axes")
    return part | {"rows": [r | {"settings": {a: r["settings"].get(a, base[a]) for a in AXES}} for r in part["rows"]]}


def join_grids(parts: list[dict]) -> dict:
    """One grid of a scene from its partial grid files, in the declared cell order; every combination exactly once."""
    scenes = {p["scene"] for p in parts}
    if len(scenes) != 1:
        raise ValueError(f"grid files of several scenes: {sorted(scenes)}")
    rows = sorted((r for p in parts for r in p["rows"]), key=lambda r: order_key(r["settings"]))
    keys = [order_key(r["settings"]) for r in rows]
    values = [sorted({k[i] for k in keys}) for i in range(len(AXES))]
    if keys != list(itertools.product(*values)):
        raise ValueError(f"{scenes}: the files are not a full grid with every cell once")
    return {"scene": scenes.pop(), "rows": rows}


def folds(grids: list[dict], frozen: dict[str, Any]) -> dict:
    """The check on all scenes, the folds and their means. ``grids``: one full grid per scene, same cells and order."""
    everything = select(grids)
    if everything["pick"]["settings"] != frozen:
        raise ValueError(f"the rule on all scenes picks {everything['pick']['settings']}, not the frozen {frozen}")
    i_frozen = everything["pick"]["index"]
    out = []
    for left_out in grids:
        res = select([g for g in grids if g is not left_out])
        f1 = [float(r["f1"] or 0.0) for r in left_out["rows"]]
        pick = res["pick"]
        i_best = f1.index(max(f1))
        near = [f1[c["index"]] for c in res["cells"] if c["mean"] >= res["top_mean"] - WITHIN - 1e-12]
        out.append(
            {
                "left_out": left_out["scene"],
                "picked_on": res["scenes"],
                "chosen": pick["settings"],
                "differs_from_frozen": [a for a in AXES if pick["settings"][a] != frozen[a]],
                "top_mean_on_two": res["top_mean"],
                "f1_chosen_on_two": pick["f1_per_scene"],
                "mean_f1_chosen_on_two": pick["mean"],
                "f1_chosen_left_out": f1[pick["index"]],
                "f1_frozen_left_out": f1[i_frozen],
                "f1_best_left_out": f1[i_best],
                "best_left_out": left_out["rows"][i_best]["settings"],
                "near_top_on_two": {
                    "n_cells": len(near),
                    "f1_left_out_min": min(near),
                    "f1_left_out_median": statistics.median(near),
                    "f1_left_out_max": max(near),
                },
            }
        )
    keys = ("mean_f1_chosen_on_two", "f1_chosen_left_out", "f1_frozen_left_out", "f1_best_left_out")
    return {
        "all_scenes": {
            "chosen": everything["pick"]["settings"],
            "f1_per_scene": everything["pick"]["f1_per_scene"],
            "mean": everything["pick"]["mean"],
            "top_mean": everything["top_mean"],
        },
        "folds": out,
        "means": {k: sum(f[k] for f in out) / len(out) for k in keys},
    }


def from_grid_files(model: str, outputs: Path) -> dict:
    """The result of ``model`` from its grid files, with the F1 of every cell."""
    frozen = json.loads((REPO / "configs" / "frozen" / f"{model}.json").read_text())
    parts: dict[str, list[dict]] = {s: [] for s in frozen["scenes"]}
    digest = {s: hashlib.sha1() for s in frozen["scenes"]}
    for name in sorted(frozen["grid_files"]):
        data = (outputs / Path(name).relative_to("/outputs")).read_bytes()
        part = with_all_axes(json.loads(data), frozen["config"])
        parts[part["scene"]].append(part)
        digest[part["scene"]].update(data)
    grids = [join_grids(parts[s]) for s in frozen["scenes"]]
    settings = [r["settings"] for r in grids[0]["rows"]]
    result = folds(grids, frozen["chosen_cell"])
    counts = {
        g["scene"]: {k: pooled_counts(g, c) for k, c in (("chosen", f["chosen"]), ("frozen", frozen["chosen_cell"]))}
        for g, f in zip(grids, result["folds"], strict=True)
    }
    return {
        "frozen": frozen["chosen_cell"],
        "n_cells": len(settings),
        "axes": {a: list(dict.fromkeys(s[a] for s in settings)) for a in AXES},
        "grid_files_sha1": {s: d.hexdigest() for s, d in digest.items()},
        **result,
        "left_out_counts": counts,
        "f1_per_cell": {g["scene"]: [r["f1"] for r in g["rows"]] for g in grids},
    }


def from_table(entry: dict) -> dict:
    """The same result from a table entry: the cells are the product of ``axes`` in order."""
    cells = [dict(zip(AXES, v, strict=True)) for v in itertools.product(*(entry["axes"][a] for a in AXES))]
    grids = [
        {"scene": s, "rows": [{"settings": c, "f1": v} for c, v in zip(cells, f1, strict=True)]}
        for s, f1 in entry["f1_per_cell"].items()
    ]
    return folds(grids, entry["frozen"])


def pooled_counts(grid: dict, settings: dict[str, Any]) -> dict[str, int]:
    """TP, FP and FN of a cell summed over the three seeds (the grid rows hold the seed means)."""
    row = next(r for r in grid["rows"] if r["settings"] == settings)
    return {k: round(3 * row[k]) for k in ("tp", "fp", "fn")}


def show(model: str, entry: dict) -> None:
    print(f"{model}: {entry['n_cells']} cells; all three scenes -> frozen cell, mean {entry['all_scenes']['mean']:.3f}")
    for f in entry["folds"]:
        cell = ", ".join(str(f["chosen"][a]) for a in AXES)
        print(
            f"  left out {f['left_out']}: ({cell})  on two {f['mean_f1_chosen_on_two']:.3f}  "
            f"left out {f['f1_chosen_left_out']:.3f}  frozen {f['f1_frozen_left_out']:.3f}  "
            f"best {f['f1_best_left_out']:.3f}  differs: {', '.join(f['differs_from_frozen']) or 'nothing'}"
        )
    print("  means: " + "  ".join(f"{k} {v:.3f}" for k, v in entry["means"].items()))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--outputs", type=Path, help="the outputs root that holds v5_scratch/")
    src.add_argument("--check", type=Path, metavar="TABLE", help="recompute a written table from its own F1 values")
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    if args.check:
        table = json.loads(args.check.read_text())
        for model in MODELS:
            again = from_table(table[model])
            if again != {k: table[model][k] for k in again}:
                print(f"{model}: the table does not follow from its F1 values", file=sys.stderr)
                return 1
            show(model, table[model])
        return 0
    table = {"note": "notebook 16; post hoc, after the talk; F1 = seed-mean class-aware F1 at tau 0.25 m (D-6)"}
    table |= {model: from_grid_files(model, args.outputs) for model in MODELS}
    for model in MODELS:
        show(model, table[model])
    if args.out:
        text = json.dumps(table, indent=1)
        # number lists on one line: the per-cell F1 values would otherwise take 7,920 lines
        text = re.sub(r"\[\s+([-\d.eE,\s]|null)+\]", lambda m: re.sub(r"\s+", " ", m[0]), text)
        args.out.write_text(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
