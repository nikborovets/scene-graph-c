"""Run the pipeline (oracle masks or a real segmenter's stored detections) on one scene; print the summary (D-26).

Writes ``<outputs>/runs/<run_id>/`` (layout: docs/run_outputs.md). Benchmark settings (fraction, seeds, taus,
size edges, duplicate gate) come from ``configs/benchmark.json``; everything else has the defaults of
``pipeline.PipelineConfig`` unless overridden.

    just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene cc5237fd77 --depth iphone --fusion greedy"
    just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene cc5237fd77 --frames-policy-eval pose_rule"

Segmenter: ``--segmenter oracle`` (default), ``sam3`` or ``gdino_sam2``. A real segmenter reads the stored detections
``<outputs>/seg/<segmenter>/<scene>/frame_*.npz`` (``segdet.py``: ``--min-score``, ``--same-class-nms-iou``,
``--cross-class-nms-iou``, ``--min-mask-px``, ``--containment-keep``, ``--containment-frac``); the segmentation
manifest must say ``complete`` (or give ``--allow-incomplete-seg``). Real masks are lifted like oracle masks; the
frames are all frames with a stored npz, a pose and a depth map; ``--frames-policy-eval pose_rule`` (it uses the mesh,
D-33) is for the depth-source analysis variants only and is never part of an operating point.

    just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene cc5237fd77 --segmenter sam3 --min-score 0.3"

Held-out scenes (the evaluation scenes 0d2ee665be and 9071e139d9, and the part B sets EXTENDED_EVALUATION_SCENES and
HELD_OUT_B3_SCENES) are guarded: a run on them needs
``--frozen-config configs/frozen/<file>.json`` (the file must exist) AND ``--evaluation-run``; otherwise the script
prints an error and exits with code 4 before reading any input.

Frame policy (D-33): ``--frames-policy-eval pose_rule`` drops the frames with depth_med_cm > 6 (analysis only,
needs ``<outputs>/pose_quality/<scene>.csv``); ``--frames-policy-infer pose_flag`` excludes the frames flagged by the
GT-free pose flag from fusion (needs ``<outputs>/pose_flags/<scene>.csv``). A missing CSV is an error (exit 3).

``--grid '<json>'`` runs a grid. The JSON maps config paths to value lists; a path is a top-level field of
``PipelineConfig`` or ``<group>.<field>`` of fusion / cleaning / relation / benchmark / segdet:

    --grid '{"fusion.k": [2, 3, 4], "gate": [0.15, 0.25]}' --grid-name tune1
    --segmenter sam3 --grid '{"segdet.min_score": [0.2, 0.3, 0.5], "fusion.k": [3, 4]}' --grid-name seg1

Cells are the product of the axes in listed order (the last axis changes fastest). Detections are lifted once per
(scene, segmenter, depth source, offset, cleaning, frames_policy_eval, segdet settings) and shared; the shared
``detections.npz`` is written once into ``<outputs>/runs/<scene>_grid_<name>_detections/`` and referenced from each
cell's manifest. Fusion and the support ratios are memoised per detection config (``pipeline.GridMemo``): the fusion
runs once per set of fusion parameters other than ``k`` (``k`` is the last step and is applied afterwards), and every
support ratio is computed once; association, relation, insertion and scoring run per cell. The result of each cell is
identical to a plain run of that config. The chosen cell is the one with the max mean class-aware F1 at tau 0.25;
ties go to the earlier cell. The grid is written to ``<outputs>/runs/<scene>_grid_<name>.json``.
Exit codes: 0 ok, 2 bad arguments, 3 missing input file, 4 evaluation scene without frozen config and evaluation flag.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c import pipeline  # noqa: E402
from scene_graph_c.detections import save_detections  # noqa: E402
from scene_graph_c.pipeline import Dirs, PipelineConfig, Prepared  # noqa: E402

EXIT_OK, EXIT_BAD_ARGS, EXIT_MISSING_INPUT, EXIT_EVALUATION_GUARD = 0, 2, 3, 4
GRID_TAU = "0.25"
GRID_RULE = "max mean class-aware F1 at tau 0.25; ties: the earlier cell in the listed axis order"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scene", required=True)
    p.add_argument("--segmenter", choices=list(pipeline.SEGMENTERS), default=pipeline.SEGMENTER)
    p.add_argument("--min-score", type=float, help="real segmenters: keep stored detections with score >= this")
    p.add_argument(
        "--same-class-nms-iou", type=float, help="mask IoU above which the lower score of a class is dropped"
    )
    p.add_argument(
        "--cross-class-nms-iou", type=float, help="mask IoU above which the lower score is dropped (1 = off)"
    )
    p.add_argument("--min-mask-px", type=int, help="drop masks smaller than this many depth pixels")
    p.add_argument(
        "--containment-keep",
        choices=list(pipeline.segdet.CONTAINMENT_KEEP),
        help="same-class nested masks: off (default) | larger (keep the big mask) | higher_score (keep the better one)",
    )
    p.add_argument("--containment-frac", type=float, help="share of the smaller mask inside the larger that is nested")
    p.add_argument(
        "--allow-incomplete-seg", action="store_true", help="accept a segmentation whose manifest is not complete"
    )
    p.add_argument(
        "--frozen-config",
        help="frozen config file under configs/frozen/ (an operating point or a declared analysis variant); required"
        " on evaluation scenes, optional elsewhere; no config flags may be given with it",
    )
    p.add_argument("--evaluation-run", action="store_true", help="evaluation scenes only: confirm an evaluation run")
    p.add_argument("--depth", choices=["iphone", "mesh"], default="iphone")
    p.add_argument("--depth-offset", type=int, default=0, help="iPhone depth frame = COLMAP frame + offset")
    p.add_argument("--fusion", choices=list(pipeline.FUSION_MODES), default="greedy")
    p.add_argument("--k", type=int, help="minimum detections of a kept object (default: FusionParams)")
    p.add_argument("--fuse-overlap", type=float)
    p.add_argument("--fuse-dist", type=float)
    p.add_argument("--merge-iou", type=float, help="fusion post-merge: 3D IoU of the robust boxes that merges objects")
    p.add_argument("--min-support", type=float, help="greedy fusion: keep objects with support ratio >= this (0 = off)")
    p.add_argument("--gate", type=float, help="association gate g in metres (the duplicate gate is separate)")
    p.add_argument("--max-range", type=float, help="cleaning range gate in metres")
    p.add_argument("--frames-policy-eval", choices=list(pipeline.FRAMES_POLICIES_EVAL), help="D-33, oracle masks only")
    p.add_argument("--frames-policy-infer", choices=list(pipeline.FRAMES_POLICIES_INFER), help="D-33 GT-free flag")
    p.add_argument("--seeds", type=int, nargs="+", help="override the benchmark seeds (quick tests only)")
    p.add_argument("--config", default=str(pipeline.DEFAULT_CONFIG_PATH), help="benchmark settings JSON")
    p.add_argument("--grid", metavar="JSON", help='axes as JSON, e.g. \'{"fusion.k": [2, 3], "gate": [0.15, 0.25]}\'')
    p.add_argument("--grid-name", help="name of the grid file (default: <depth>_<fusion>)")
    p.add_argument(
        "--grid-base",
        metavar="FROZEN_FILE",
        help="non-evaluation scenes, with --grid only: start the grid from this frozen operating point (no other "
        "config flag); e.g. the embedding-term grid of notebook 09",
    )
    p.add_argument("--data", default="/data", help="ScanNet++ root (holds data/<scene>)")
    p.add_argument("--outputs", default="/outputs")
    p.add_argument("--repo", default="/repo", help="where REVISION lives")
    return p


CONFIG_FLAGS = (
    "segmenter", "min_score", "same_class_nms_iou", "cross_class_nms_iou", "min_mask_px", "containment_keep",
    "containment_frac", "depth", "depth_offset",
    "fusion", "k", "fuse_overlap", "fuse_dist", "merge_iou", "min_support", "gate", "max_range",
    "frames_policy_eval", "frames_policy_infer", "seeds", "config", "allow_incomplete_seg",
)  # fmt: skip


def config_flags_given(args: argparse.Namespace) -> list[str]:
    """The config-changing flags whose value differs from the parser default (an evaluation run allows none)."""
    defaults = build_parser().parse_args(["--scene", "x"])
    return [
        "--" + name.replace("_", "-")
        for name in CONFIG_FLAGS
        if hasattr(defaults, name) and getattr(args, name, None) != getattr(defaults, name)
    ]


def config_from_args(args: argparse.Namespace) -> PipelineConfig:
    """The pipeline config for the command line (benchmark file, then the overrides)."""
    overrides = {
        "segmenter": args.segmenter,
        "depth_source": args.depth,
        "depth_offset": args.depth_offset,
        "fusion_mode": args.fusion,
    }
    for field, value in (
        ("frames_policy_eval", args.frames_policy_eval),
        ("frames_policy_infer", args.frames_policy_infer),
    ):
        if value is not None:
            overrides[field] = value
    config = pipeline.load_config(args.config, **overrides)
    settings: dict[str, Any] = {
        "fusion.k": args.k,
        "fusion.fuse_overlap": args.fuse_overlap,
        "fusion.fuse_dist": args.fuse_dist,
        "fusion.merge_iou": args.merge_iou,
        "support.min_support": args.min_support,
        "segdet.min_score": args.min_score,
        "segdet.same_class_nms_iou": args.same_class_nms_iou,
        "segdet.cross_class_nms_iou": args.cross_class_nms_iou,
        "segdet.min_mask_px": args.min_mask_px,
        "segdet.containment_keep": args.containment_keep,
        "segdet.containment_frac": args.containment_frac,
        "gate": args.gate,
        "cleaning.max_range": args.max_range,
    }
    config = pipeline.apply_settings(config, {k: v for k, v in settings.items() if v is not None})
    if args.seeds:
        config = pipeline.apply_setting(config, "benchmark.seeds", tuple(args.seeds))
    return config


def parse_axes(text: str) -> dict[str, list]:
    """The ``--grid`` JSON as ``{path: [values]}``; raises ``ValueError`` if it is not an object of non-empty lists."""
    try:
        axes = json.loads(text)
    except json.JSONDecodeError as err:
        raise ValueError(f"--grid is not valid JSON: {err}") from err
    if not isinstance(axes, dict) or not all(isinstance(v, list) for v in axes.values()):
        raise ValueError("--grid must be a JSON object that maps config paths to lists of values")
    pipeline.grid_settings(axes)  # rejects an empty grid or an empty axis
    return axes


def grid_row(summary: dict, settings: dict[str, Any], run_dir: Path) -> dict:
    """One row of the grid table from a run summary (class-aware numbers at tau 0.25)."""
    m = summary["by_tau"][GRID_TAU]["class_aware"]
    return {
        "settings": settings,
        "f1": m["f1"]["mean"],
        "precision": m["precision"]["mean"],
        "recall": m["recall"]["mean"],
        "tp": m["tp"]["mean"],
        "fp": m["fp"]["mean"],
        "fn": m["fn"]["mean"],
        "fp_duplicate": m["fp_duplicate"]["mean"],
        "recall_in_vocab": m.get("recall_in_vocab", {}).get("mean"),
        "f1_per_seed": m["f1"]["per_seed"],
        "n_objects": summary["n_objects"],
        "n_detections": summary["n_detections"],
        "run_dir": str(run_dir),
    }


def choose_best(rows: list[dict]) -> dict:
    """The development rule: max class-aware F1 at tau 0.25 (undefined = lowest); ties go to the earlier row."""
    best = rows[0]
    for row in rows[1:]:
        if (row["f1"] if row["f1"] is not None else -1.0) > (best["f1"] if best["f1"] is not None else -1.0):
            best = row
    return best


def shared_detections_file(shared_dir: Path, prepared: Prepared) -> Path:
    """Write the detections of ``prepared`` once into ``shared_dir`` (named by the detection key); return the file."""
    path = shared_dir / f"{hashlib.sha1(prepared.key.encode()).hexdigest()[:8]}.npz"
    if not path.exists():
        shared_dir.mkdir(parents=True, exist_ok=True)
        save_detections(path, prepared.detections)
    return path


def print_grid_table(rows: list[dict], best: dict, axes: list[str]) -> None:
    """One line per cell: the axis values, then F1 / P / R at tau 0.25 (class-aware), duplicate FPs and objects."""
    widths = [max(len(a), 6) for a in axes]
    print(" ".join(f"{a:>{w}}" for a, w in zip(axes, widths, strict=True)) + "      F1       P       R  dupFP objects")
    for r in rows:
        cells = " ".join(f"{r['settings'][a]!s:>{w}}" for a, w in zip(axes, widths, strict=True))
        f1, p, rec = (0.0 if r[k] is None else r[k] for k in ("f1", "precision", "recall"))
        mark = "  <- chosen" if r is best else ""
        print(f"{cells} {f1:7.4f} {p:7.4f} {rec:7.4f} {r['fp_duplicate']:6.2f} {r['n_objects']:>7}{mark}")


def run_grid(
    args: argparse.Namespace, config: PipelineConfig, dirs: Dirs, clearance: pipeline.EvaluationClearance | None = None
) -> int:
    """Run all cells of ``--grid``; detections are lifted once per detection config. Prints the table."""
    axes = parse_axes(args.grid)
    name = args.grid_name or (
        f"{config.depth_source}_{config.fusion_mode}"
        if not config.real_segmenter
        else f"{config.segmenter}_{config.depth_source}_{config.fusion_mode}"
    )
    shared_dir = dirs.runs / f"{args.scene}_grid_{name}_detections"
    cache: dict[str, Prepared] = {}
    memos: dict[str, pipeline.GridMemo] = {}
    rows, mesh = [], None
    for settings in pipeline.grid_settings(axes):
        cell = pipeline.apply_settings(config, settings)
        key = pipeline.detection_key(cell)
        if key not in cache:
            cache[key] = pipeline.prepare(
                args.scene, cell, dirs, mesh, clearance=clearance, allow_incomplete_seg=args.allow_incomplete_seg
            )
            mesh = cache[key].mesh
            memos[key] = pipeline.GridMemo(cache[key])
        det_file = shared_detections_file(shared_dir, cache[key])
        run_dir = pipeline.run(
            args.scene, cell, dirs, cache[key], detections_file=det_file, clearance=clearance, memo=memos[key]
        )
        summary = json.loads((run_dir / "summary.json").read_text())
        rows.append(grid_row(summary, settings, run_dir))
        print(f"{settings}: F1(0.25, class-aware) = {rows[-1]['f1']}  -> {run_dir.name}", flush=True)
    best = choose_best(rows)
    out = dirs.runs / f"{args.scene}_grid_{name}.json"
    record = {
        "rule": GRID_RULE,
        "scene": args.scene,
        "kind": config.kind,
        "axes": axes,
        "base_config": pipeline.config_to_dict(config),
        "detections_dir": str(shared_dir),
        "n_detection_configs": len(cache),
        "memo": {"n_fusions": sum(m.n_fusions for m in memos.values()), "n_cells": len(rows)},
        "rows": rows,
        "chosen": best,
    }
    pipeline.write_json(out, record)
    print()
    print_grid_table(rows, best, list(axes))
    print(f"\nchosen: {best['settings']}; grid written to {out}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:  # first thing: nothing of an evaluation scene is read before this check
        clearance = pipeline.check_evaluation_access(args.scene, args.frozen_config, args.evaluation_run)
    except pipeline.EvaluationGuardError as err:
        print(f"evaluation guard: {err}", file=sys.stderr)
        return EXIT_EVALUATION_GUARD
    dirs = Dirs(data=Path(args.data), outputs=Path(args.outputs), repo=Path(args.repo))
    if clearance is None and args.frozen_config:  # a frozen file on another scene: same checks, same config
        try:
            path = pipeline.resolve_frozen_path(args.frozen_config)
            if path is None:
                raise pipeline.EvaluationGuardError(f"frozen config {args.frozen_config!r} does not exist")
            clearance = pipeline.validate_frozen_file(path)
        except pipeline.EvaluationGuardError as err:
            print(f"evaluation guard: {err}", file=sys.stderr)
            return EXIT_EVALUATION_GUARD
    if clearance is not None:  # a run from a frozen file takes its config from that file only
        overridden = config_flags_given(args)
        if overridden or args.grid:
            print(
                "evaluation guard: an evaluation run takes its config from the frozen file only; remove "
                + ", ".join(overridden + (["--grid"] if args.grid else [])),
                file=sys.stderr,
            )
            return EXIT_EVALUATION_GUARD
    if args.grid_base:  # a grid on top of a frozen operating point (non-evaluation scenes: the guard ran above)
        overridden = config_flags_given(args)
        if not args.grid or args.frozen_config or overridden:
            print("bad arguments: --grid-base needs --grid and no --frozen-config or config flag", file=sys.stderr)
            return EXIT_BAD_ARGS
        try:
            path = pipeline.resolve_frozen_path(args.grid_base)
            if path is None or path.parent != pipeline.FROZEN_CONFIG_DIR.resolve():
                raise pipeline.EvaluationGuardError(f"--grid-base {args.grid_base!r} is not a frozen operating point")
            if pipeline.validate_frozen_file(path).analysis_changes:
                raise pipeline.EvaluationGuardError(f"--grid-base {args.grid_base!r} is an analysis variant")
        except pipeline.EvaluationGuardError as err:
            print(f"evaluation guard: {err}", file=sys.stderr)
            return EXIT_EVALUATION_GUARD
        return run_grid(args, pipeline.load_frozen_config(path), dirs, None)
    try:
        config = pipeline.load_frozen_config(clearance.frozen_config) if clearance else config_from_args(args)
        if args.grid:
            return run_grid(args, config, dirs, clearance)
        run_dir = pipeline.run(
            args.scene, config, dirs, clearance=clearance, allow_incomplete_seg=args.allow_incomplete_seg
        )
    except pipeline.EvaluationGuardError as err:
        print(f"evaluation guard: {err}", file=sys.stderr)
        return EXIT_EVALUATION_GUARD
    except ValueError as err:
        print(f"bad arguments: {err}", file=sys.stderr)
        return EXIT_BAD_ARGS
    except FileNotFoundError as err:
        print(f"missing input: {err}", file=sys.stderr)
        return EXIT_MISSING_INPUT
    summary = json.loads((run_dir / "summary.json").read_text())
    print(pipeline.format_summary(summary))
    print(f"\nrun directory: {run_dir}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
