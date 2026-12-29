"""Per-frame quality of the COLMAP poses against the GT mesh (evaluation side), see scene_graph_c.pose_quality.

``compute`` writes, per scene, ``<out>/<scene>.csv`` (frame, depth_med_cm, depth_share_5cm, shift_px, ncc0, ncc_best,
n_valid_px, dx_px, dy_px) and ``<out>/<scene>_things.csv`` (frame, objectId, n_px, depth_med_cm, n_valid_px; small
things only, one row per frame where the thing covers >= 1 pixel at depth resolution).

``summary`` reads those CSVs and prints distributions, counts over thresholds, clusters of bad frames, the agreement of
the two metrics, the share of (frame, small thing) observations on bad frames, and the effect of the proposed rule.

``pnp`` is a check, not a pipeline step: for the given frames it refits the pose from SIFT matches between the photo and
a vertex-colour render (2 passes, iPhone depth not used) and reports the pose change, reprojection errors, depth
agreement, image shift and object centroids at the COLMAP pose and at each refit.

    just server-run 0 sh -c "python /repo/scripts/pose_quality.py compute --scenes cc5237fd77 0d2ee665be --procs 8"
    just server-run 0 sh -c "python /repo/scripts/pose_quality.py summary --scenes cc5237fd77 0d2ee665be"
    just server-run 0 sh -c "python /repo/scripts/pose_quality.py pnp --scene cc5237fd77 --frames 1000 6940 \
        --objects 6940:85"
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import visibility_stats  # noqa: E402  (small-thing rule applied to a scene's annotation)

from scene_graph_c import pose_quality as pq  # noqa: E402
from scene_graph_c.lifting import depth_to_metres  # noqa: E402
from scene_graph_c.render import render_depth_and_ids  # noqa: E402
from scene_graph_c.scannetpp import (  # noqa: E402
    DEPTH_SIZE,
    frame_index,
    iter_rgb_frames,
    load_colmap,
    read_depth_frames,
    scene_paths,
)

MAX_PROCS = 8
# The proposed exclusion rule (dev scene cc5237fd77 only, see the report): drop frames whose median |iPhone - mesh|
# depth difference is above this.
RULE_DEPTH_CM = 6.0
# A PnP refit counts as usable with this many RANSAC inliers, and as a big pose error from these differences to COLMAP
# (the control frame 1000 differs by 0.7 deg / 3 cm: the method's own noise).
MIN_INLIERS = 20
BIG_ROT_DEG = 3.0
BIG_TRANS_CM = 10.0
# Candidate thresholds of the summary (depth in cm, shift in px at 1920x1440)
DEPTH_THRESHOLDS_CM = (3.0, 5.0, 6.0, 7.5, 10.0)
SHIFT_THRESHOLDS_PX = (15.0, 30.0, 60.0, 100.0)
RELIABLE_NCC = 0.1  # below this best NCC the shift is not trusted
CLUSTER_GAP_STRIDES = 3  # bad frames within this many median frame strides belong to one cluster

_WORKER: dict = {}


# ---- compute ------------------------------------------------------------------------------------------------------


def _init_worker(scene_dir: str, thing_ids: frozenset[int]) -> None:
    """Every process builds its own ray-casting scene (it cannot be pickled)."""
    paths = scene_paths(Path(scene_dir).parent, Path(scene_dir).name)
    camera, _ = load_colmap(paths.colmap)
    _WORKER["cs"] = pq.load_colour_scene(paths)
    _WORKER["geo"] = pq.make_geometry(camera.K, (camera.width, camera.height), DEPTH_SIZE)
    _WORKER["things"] = thing_ids


def _measure(
    task: tuple[int, np.ndarray, np.ndarray, np.ndarray],
) -> tuple[pq.FrameQuality, list[pq.ThingDepth], np.ndarray]:
    frame, T, photo_small, depth_m = task
    return pq.measure_frame(
        _WORKER["cs"], _WORKER["geo"], frame, T, photo_small.astype(np.float64), depth_m, _WORKER["things"]
    )


def _tasks(paths, poses: dict[int, np.ndarray]):
    """Lazily yield (frame, pose, photo at alignment size, iPhone depth in m); the video is decoded sequentially."""
    frames = sorted(poses)
    depth = read_depth_frames(paths.depth, frames)
    for frame, rgb in iter_rgb_frames(paths.rgb, frames):
        yield frame, poses[frame], pq.resize_photo(rgb), depth_to_metres(depth.pop(frame))


def compute_scene(data: Path, scene: str, out: Path, procs: int, pose_source: str = "colmap") -> None:
    """``pose_source`` "arkit_aligned" measures ARKit's ``aligned_pose`` at the COLMAP frames instead (notebook 10);
    its files get the suffix ``_arkit`` (``<scene>_arkit.csv``)."""
    import multiprocessing as mp

    from scene_graph_c.pose_flags import ALIGNED_KEY, load_arkit_poses

    paths = scene_paths(data / "data", scene)
    _, poses_by_name = load_colmap(paths.colmap)
    poses = {frame_index(name): T for name, T in poses_by_name.items()}
    tag = scene
    if pose_source == "arkit_aligned":
        arkit = load_arkit_poses(paths.root / "iphone" / "pose_intrinsic_imu.json", key=ALIGNED_KEY)
        poses = {f: arkit[f] for f in poses if f in arkit}
        tag = f"{scene}_arkit"
    elif pose_source != "colmap":
        raise ValueError(f"unknown pose source {pose_source!r}")
    things = frozenset(visibility_stats.small_things(data, scene))
    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(procs, _init_worker, (str(paths.root), things)) as pool:
        results = list(pool.imap(_measure, _tasks(paths, poses), chunksize=1))
    out.mkdir(parents=True, exist_ok=True)
    pq.write_frames_csv(out / f"{tag}.csv", [q for q, _, _ in results])
    pq.write_things_csv(out / f"{tag}_things.csv", [(q.frame, t) for q, ts, _ in results for t in ts])
    np.savez_compressed(
        out / f"{tag}_tiles.npz", frames=[q.frame for q, _, _ in results], tiles=np.stack([t for _, _, t in results])
    )
    print(
        f"{tag}: {len(results)} frames, {len(things)} small things, wall {time.perf_counter() - t0:.0f} s", flush=True
    )


def cmd_compute(args: argparse.Namespace) -> None:
    for scene in args.scenes:
        compute_scene(Path(args.data), scene, Path(args.out), min(max(args.procs, 1), MAX_PROCS), args.pose_source)


# ---- summary ------------------------------------------------------------------------------------------------------


def _dist(name: str, x: np.ndarray) -> str:
    p = pq.percentiles(x)
    return f"  {name:<16} p50 {p['p50']:7.2f}  p90 {p['p90']:7.2f}  max {p['max']:7.2f}"


def _count_over(x: np.ndarray, thresholds: tuple[float, ...]) -> str:
    return "  ".join(f">{t:g}: {int((x > t).sum())}" for t in thresholds)


def _fmt_clusters(rows: list[pq.FrameQuality], bad: set[int]) -> str:
    frames = [r.frame for r in rows]
    stride = int(np.median(np.diff(frames))) if len(frames) > 1 else 1
    clusters = pq.bad_clusters(frames, [f in bad for f in frames], CLUSTER_GAP_STRIDES * stride)
    return ", ".join(f"{a}-{b} ({n})" for a, b, n in clusters) or "none"


def _agreement(rows: list[pq.FrameQuality], depth_cm: float, shift_px: float) -> str:
    depth = np.array([r.depth_med_cm for r in rows])
    shift = np.array([r.shift_px for r in rows])
    reliable = np.array([r.ncc_best >= RELIABLE_NCC for r in rows])
    by_depth, by_shift = depth > depth_cm, shift > shift_px
    return (
        f"  Spearman(depth, shift): all {pq.spearman(depth, shift):.2f}, reliable-NCC frames "
        f"{pq.spearman(depth[reliable], shift[reliable]):.2f} ({int(reliable.sum())} of {len(rows)} frames)\n"
        f"  bad (depth > {depth_cm:g} cm / shift > {shift_px:g} px): both {int((by_depth & by_shift).sum())}, "
        f"depth only {int((by_depth & ~by_shift).sum())}, shift only {int((~by_depth & by_shift).sum())}, "
        f"neither {int((~by_depth & ~by_shift).sum())}"
    )


def _observation_lines(rows: list[pq.FrameQuality], things) -> list[str]:
    lines = []
    for min_px, label in ((1, "all observations"), (4, "observations with >= 4 px")):
        total, _ = pq.observation_share(things, set(), min_px)
        parts = []
        for name, bad in (
            *((f"depth > {t:g} cm", pq.bad_frame_set(rows, depth_cm=t)) for t in (5.0, 10.0)),
            *((f"shift > {t:g} px", pq.bad_frame_set(rows, shift_px=t)) for t in (30.0, 60.0)),
        ):
            n = pq.observation_share(things, bad, min_px)[1]
            parts.append(f"{name}: {n} ({100 * n / max(total, 1):.1f} %)")
        lines.append(f"  {label} ({total}): " + "; ".join(parts))
    return lines


def read_refit_csv(path: Path) -> dict[int, dict[str, float]]:
    """{frame: row of ``REFIT_COLUMNS`` as floats} of a ``<scene>_refit.csv``."""
    import csv

    with path.open(newline="") as f:
        return {int(r["frame"]): {k: float(v) for k, v in r.items()} for r in csv.DictReader(f)}


def _verification_lines(rows: list[pq.FrameQuality], refit: dict[int, dict[str, float]]) -> list[str]:
    """Per candidate threshold: flagged frames, split by what the PnP refit says (confirmed / refuted / unverified)."""
    fit = [refit[r.frame] for r in rows]
    usable = np.array([x["n_inliers"] >= MIN_INLIERS for x in fit])
    big = usable & np.array([x["rot_deg"] >= BIG_ROT_DEG or x["trans_cm"] >= BIG_TRANS_CM for x in fit])
    deg = np.array([x["rot_deg"] for x in fit])[usable]
    cm = np.array([x["trans_cm"] for x in fit])[usable]
    lines = [
        f"  PnP check (>= {MIN_INLIERS} inliers): usable {int(usable.sum())} of {len(rows)}; big pose error "
        f"(>= {BIG_ROT_DEG:g} deg or >= {BIG_TRANS_CM:g} cm) on {int(big.sum())}; "
        f"rot deg p50 {np.percentile(deg, 50):.2f} p90 {np.percentile(deg, 90):.2f} max {deg.max():.1f}, "
        f"trans cm p50 {np.percentile(cm, 50):.1f} p90 {np.percentile(cm, 90):.1f} max {cm.max():.1f}"
        if usable.any()
        else "  PnP check: no usable refit"
    ]
    metrics = (
        ("depth_med_cm", np.array([r.depth_med_cm for r in rows]), DEPTH_THRESHOLDS_CM),
        ("tile_shift_med_px", np.array([r.tile_shift_med_px for r in rows]), (15.0, 30.0, 60.0)),
        ("shift_px", np.array([r.shift_px for r in rows]), SHIFT_THRESHOLDS_PX[:3]),
    )
    for name, values, thresholds in metrics:
        for t in thresholds:
            v = pq.verification(values > t, usable, big)
            lines.append(
                f"    {name} > {t:g}: flagged {v.flagged}, PnP confirms {v.confirmed}, refutes {v.refuted}, "
                f"unverified {v.unverified}"
            )
    return lines


def scene_summary(out: Path, scene: str, rule_depth: float | None, rule_shift: float | None) -> str:
    rows = pq.read_frames_csv(out / f"{scene}.csv")
    things = pq.read_things_csv(out / f"{scene}_things.csv")
    depth = np.array([r.depth_med_cm for r in rows])
    shift = np.array([r.shift_px for r in rows])
    lines = [f"== {scene}: {len(rows)} frames, {len(things)} (frame, small thing) observations"]
    lines += [_dist("depth_med_cm", depth), _dist("depth_share_5cm", np.array([r.depth_share_5cm for r in rows]))]
    lines += [_dist("shift_px", shift), _dist("ncc0", np.array([r.ncc0 for r in rows]))]
    lines += [_dist("ncc_best", np.array([r.ncc_best for r in rows]))]
    lines += [f"  frames with depth_med_cm {_count_over(depth, DEPTH_THRESHOLDS_CM)}"]
    lines += [f"  frames with shift_px     {_count_over(shift, SHIFT_THRESHOLDS_PX)}"]
    lines += [f"  frames with ncc_best < {RELIABLE_NCC}: {sum(r.ncc_best < RELIABLE_NCC for r in rows)}"]
    lines += [f"  clusters depth > 5 cm: {_fmt_clusters(rows, pq.bad_frame_set(rows, depth_cm=5.0))}"]
    lines += [f"  clusters shift > 30 px: {_fmt_clusters(rows, pq.bad_frame_set(rows, shift_px=30.0))}"]
    lines += [_agreement(rows, 5.0, 30.0)] + _observation_lines(rows, things)
    if (out / f"{scene}_refit.csv").exists():
        lines += _verification_lines(rows, read_refit_csv(out / f"{scene}_refit.csv"))
    if rule_depth is not None or rule_shift is not None:
        bad = pq.bad_frame_set(rows, depth_cm=rule_depth, shift_px=rule_shift)
        n_obs, n_obs_bad = pq.observation_share(things, bad)
        lines += [
            f"  RULE (depth_med_cm > {rule_depth}, shift_px > {rule_shift}): drops {len(bad)} of {len(rows)} frames "
            f"({100 * len(bad) / len(rows):.1f} %), {n_obs_bad} of {n_obs} observations "
            f"({100 * n_obs_bad / max(n_obs, 1):.1f} %); clusters: {_fmt_clusters(rows, bad)}"
        ]
    return "\n".join(lines)


def cmd_summary(args: argparse.Namespace) -> None:
    for scene in args.scenes:
        print(scene_summary(Path(args.out), scene, args.rule_depth_cm, args.rule_shift_px))


# ---- pnp ----------------------------------------------------------------------------------------------------------


def _pose_report(label: str, cs, geo, frame: int, T, photo_small, depth_m, object_id, K_full, size_full) -> str:
    quality, things, _ = pq.measure_frame(cs, geo, frame, T, photo_small.astype(np.float64), depth_m, [object_id])
    local = pq.object_region_shift(cs, geo, T, photo_small.astype(np.float64), object_id)
    _, ids = render_depth_and_ids(cs.render, K_full, T, *size_full)
    centroid = pq.object_centroid(ids, object_id)
    thing = things[0] if things else None
    scale = geo.align_scale
    obj = f"object {object_id}: "
    obj += f"depth med {100 * thing.depth_med_m:.1f} cm on {thing.n_valid} px, " if thing else "not visible, "
    obj += f"centroid ({centroid[0]:.0f}, {centroid[1]:.0f}), " if centroid else "no centroid, "
    obj += (
        f"local shift ({scale * local.dx:.0f}, {scale * local.dy:.0f}) px, ncc {local.ncc0:.2f} -> {local.ncc_best:.2f}"
        if local
        else "no local shift"
    )
    return (
        f"    {label:<8} depth med {quality.depth_med_cm:5.2f} cm, share>5cm {quality.depth_share_5cm:.2f}; "
        f"global shift {quality.shift_px:5.1f} px (dx {quality.dx_px:5.1f}, dy {quality.dy_px:5.1f}), "
        f"ncc0 {quality.ncc0:.2f} -> {quality.ncc_best:.2f}; tile shift max {quality.tile_shift_max_px:5.1f} "
        f"med {quality.tile_shift_med_px:5.1f} ({quality.tile_n_ok} tiles); " + obj
    )


def pnp_frame(cs, camera, T0, frame: int, object_id: int, rgb, depth_m, passes: int = 2) -> list[str]:
    size_full = (camera.width, camera.height)
    geo = pq.make_geometry(camera.K, size_full, DEPTH_SIZE)
    small = pq.resize_photo(rgb)
    args = (cs, geo, frame)
    tail = (small, depth_m, object_id, camera.K, size_full)
    lines = [f"  frame {frame}", _pose_report("colmap", *args, T0, *tail)]
    T = T0
    for k in range(1, passes + 1):
        fit = pq.pnp_refit(cs, rgb, camera.K, size_full, camera.distortion, T)
        if fit is None:
            lines.append(f"    refit {k}: failed (too few matches / inliers)")
            break
        deg, cm = pq.pose_difference(T0, fit.T)
        lines.append(
            f"    refit {k}: {fit.n_inliers} inliers of {fit.n_matches} matches; vs COLMAP {deg:.2f} deg, {cm:.1f} cm; "
            f"median reprojection {fit.reproj_before_px:.1f} -> {fit.reproj_after_px:.1f} px (start pose of this pass)"
        )
        lines.append(_pose_report(f"refit {k}", *args, fit.T, *tail))
        T = fit.T
    return lines


def cmd_pnp(args: argparse.Namespace) -> None:
    paths = scene_paths(Path(args.data) / "data", args.scene)
    camera, poses_by_name = load_colmap(paths.colmap)
    poses = {frame_index(n): T for n, T in poses_by_name.items()}
    objects = {int(f): int(o) for f, o in (s.split(":") for s in args.objects)}
    cs = pq.load_colour_scene(paths)
    depth = read_depth_frames(paths.depth, args.frames)
    print(f"{args.scene}: distortion {camera.distortion}")
    for frame, rgb in iter_rgb_frames(paths.rgb, args.frames):
        print(
            "\n".join(
                pnp_frame(cs, camera, poses[frame], frame, objects.get(frame, -1), rgb, depth_to_metres(depth[frame]))
            )
        )


# ---- refit (batch PnP check) --------------------------------------------------------------------------------------

REFIT_COLUMNS = (
    "frame", "n_matches", "n_inliers", "rot_deg", "trans_cm", "reproj_before_px", "reproj_after_px",
    "depth_med_cm_before", "depth_med_cm_after",
)  # fmt: skip


def _init_refit_worker(scene_dir: str) -> None:
    paths = scene_paths(Path(scene_dir).parent, Path(scene_dir).name)
    camera, _ = load_colmap(paths.colmap)
    _WORKER["cs"] = pq.load_colour_scene(paths)
    _WORKER["camera"] = camera
    _WORKER["geo"] = pq.make_geometry(camera.K, (camera.width, camera.height), DEPTH_SIZE)


def _refit_one(task: tuple[int, np.ndarray, np.ndarray, np.ndarray]) -> list:
    """One refit row (``REFIT_COLUMNS``); NaN fields where the refit failed."""
    frame, T0, rgb, depth_m = task
    cs, camera, geo = _WORKER["cs"], _WORKER["camera"], _WORKER["geo"]
    nan = float("nan")
    before = pq.depth_agreement(render_depth_and_ids(cs.render, geo.K_depth, T0, *DEPTH_SIZE)[0], depth_m)
    fit = pq.pnp_refit_two_pass(cs, rgb, camera.K, (camera.width, camera.height), camera.distortion, T0)
    if fit is None:
        return [frame, 0, 0, nan, nan, nan, nan, 100 * before.median_abs_m, nan]
    after = pq.depth_agreement(render_depth_and_ids(cs.render, geo.K_depth, fit.T, *DEPTH_SIZE)[0], depth_m)
    deg, cm = pq.pose_difference(T0, fit.T)
    return [frame, fit.n_matches, fit.n_inliers, deg, cm, fit.reproj_before_px, fit.reproj_after_px,
            100 * before.median_abs_m, 100 * after.median_abs_m]  # fmt: skip


def select_frames(out: Path, scene: str, depth_over_cm: float, sample: int, seed: int) -> list[int]:
    """Frames with depth_med_cm above a threshold, plus ``sample`` random other frames."""
    rows = pq.read_frames_csv(out / f"{scene}.csv")
    flagged = [r.frame for r in rows if r.depth_med_cm > depth_over_cm]
    rest = [r.frame for r in rows if r.depth_med_cm <= depth_over_cm]
    rng = np.random.default_rng(seed)
    extra = rng.choice(rest, size=min(sample, len(rest)), replace=False).tolist()
    return sorted(set(flagged) | {int(f) for f in extra})


def cmd_refit(args: argparse.Namespace) -> None:
    import csv
    import multiprocessing as mp

    out = Path(args.out)
    paths = scene_paths(Path(args.data) / "data", args.scene)
    _, poses_by_name = load_colmap(paths.colmap)
    poses = {frame_index(n): T for n, T in poses_by_name.items()}
    frames = args.frames or select_frames(out, args.scene, args.depth_over_cm, args.sample, args.seed)
    depth = read_depth_frames(paths.depth, frames)
    tasks = ((f, poses[f], rgb, depth_to_metres(depth[f])) for f, rgb in iter_rgb_frames(paths.rgb, frames))
    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(min(args.procs, MAX_PROCS), _init_refit_worker, (str(paths.root),)) as pool:
        rows = list(pool.imap(_refit_one, tasks, chunksize=1))
    with (out / f"{args.scene}_refit.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(REFIT_COLUMNS)
        w.writerows([[r[0], r[1], r[2], *(f"{x:.3f}" for x in r[3:])] for r in rows])
    print(f"{args.scene}: refit of {len(rows)} frames, wall {time.perf_counter() - t0:.0f} s", flush=True)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, func in (("compute", cmd_compute), ("summary", cmd_summary), ("pnp", cmd_pnp), ("refit", cmd_refit)):
        s = sub.add_parser(name)
        s.add_argument("--data", default="/data", help="ScanNet++ root (holds data/<scene>)")
        s.add_argument("--out", default="/outputs/pose_quality")
        s.set_defaults(func=func)
        if name in ("pnp", "refit"):
            s.add_argument("--scene", required=True)
            s.add_argument("--frames", type=int, nargs="+", required=(name == "pnp"), default=[])
        else:
            s.add_argument("--scenes", nargs="+", required=True)
        if name == "pnp":
            s.add_argument("--objects", nargs="*", default=[], help="frame:objectId pairs whose centroid is tracked")
        if name == "refit":
            s.add_argument("--depth-over-cm", type=float, default=5.0, help="refit every frame above this depth_med_cm")
            s.add_argument("--sample", type=int, default=60, help="... plus this many random other frames")
            s.add_argument("--seed", type=int, default=0)
        if name in ("compute", "refit"):
            s.add_argument("--procs", type=int, default=4, help=f"render processes (at most {MAX_PROCS})")
        if name == "compute":
            s.add_argument("--pose-source", choices=("colmap", "arkit_aligned"), default="colmap")
        if name == "summary":
            s.add_argument("--rule-depth-cm", type=float, default=RULE_DEPTH_CM)
            s.add_argument("--rule-shift-px", type=float, default=None)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
