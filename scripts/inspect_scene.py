"""Inspect one ScanNet++ scene: frame counts, intrinsics, a pose, depth stats and RGB decoding.

    just server-run 0 python scripts/inspect_scene.py --scene a24f64f7fb

Defaults to the container mounts (/data/data). Prints plain numbers; checks that every COLMAP frame
index exists in the video and in the depth file.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.lifting import depth_to_metres  # noqa: E402
from scene_graph_c.scannetpp import (  # noqa: E402
    depth_frame_count,
    depth_intrinsics,
    frame_index,
    load_colmap,
    read_depth_frames,
    read_rgb_frames,
    rgb_frame_count,
    scene_paths,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene", required=True)
    ap.add_argument("--root", default="/data/data", help="directory with one folder per scene")
    args = ap.parse_args()

    p = scene_paths(args.root, args.scene)
    cam, poses = load_colmap(p.colmap)
    names = sorted(poses)
    idx = [frame_index(n) for n in names]
    print(f"scene {args.scene}")
    print(
        f"COLMAP frames: {len(names)}  (index {min(idx)}..{max(idx)}, multiples of 10: {all(i % 10 == 0 for i in idx)})"
    )
    print(f"camera: {cam.model} {cam.width}x{cam.height}, distortion {cam.distortion}")
    print("K_rgb =\n", np.array2string(cam.K, precision=3, suppress_small=True))
    Kd = depth_intrinsics(cam.K, (cam.width, cam.height))
    print("K_depth (256x192) =\n", np.array2string(Kd, precision=3, suppress_small=True))
    print(f"pose T_cam2world of {names[0]} =\n", np.array2string(poses[names[0]], precision=4, suppress_small=True))

    n_video = rgb_frame_count(p.rgb)
    n_depth = depth_frame_count(p.depth)
    print(f"video frames (container): {n_video}, depth frames (chunks): {n_depth}")
    print(f"max COLMAP index {max(idx)} < video: {max(idx) < n_video}, < depth: {max(idx) < n_depth}")

    sample = [idx[0], idx[len(idx) // 2], idx[-1]]
    t0 = time.perf_counter()
    depth = read_depth_frames(p.depth, sample)
    print(f"depth decode of {len(sample)} frames: {time.perf_counter() - t0:.2f} s")
    for i in sample:
        d = depth_to_metres(depth[i])
        valid = d > 0
        print(
            f"depth frame {i}: {depth[i].dtype} {depth[i].shape}, zeros {100 * (~valid).mean():.2f}%, "
            f"valid min/median/max {d[valid].min():.3f}/{np.median(d[valid]):.3f}/{d[valid].max():.3f} m"
        )

    t0 = time.perf_counter()
    rgb = read_rgb_frames(p.rgb, sample)
    dt = time.perf_counter() - t0
    for i in sample:
        print(f"rgb frame {i}: {rgb[i].dtype} {rgb[i].shape}, mean {rgb[i].mean():.1f}")
    print(f"rgb sequential decode up to frame {sample[-1]}: {dt:.1f} s ({1000 * dt / (sample[-1] + 1):.1f} ms/frame)")

    t0 = time.perf_counter()
    allrgb = read_rgb_frames(p.rgb, set(idx))
    dt = time.perf_counter() - t0
    print(
        f"rgb all {len(idx)} COLMAP frames: {dt:.1f} s, {len(allrgb)} decoded, shapes ok: "
        f"{all(a.shape == (cam.height, cam.width, 3) for a in allrgb.values())}"
    )

    t0 = time.perf_counter()
    alld = read_depth_frames(p.depth, set(idx))
    print(f"depth all {len(idx)} COLMAP frames: {time.perf_counter() - t0:.1f} s, {len(alld)} decoded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
