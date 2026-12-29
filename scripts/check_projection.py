"""Check mesh projection against the iPhone depth (V3, V4, V8): render the GT mesh at the COLMAP poses.

    just server-run 0 python scripts/check_projection.py --scene a24f64f7fb

For 3 COLMAP frames spread over the sequence: render z-depth at depth resolution (256x192, K rescaled
per D-20) and at full RGB resolution, compare with the iPhone depth (median / p90 of |diff| over pixels
valid in both, median signed diff = rendered - iPhone), write overlays to --out and print the floor normal.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.lifting import depth_to_metres, resize_nearest  # noqa: E402
from scene_graph_c.render import (  # noqa: E402
    build_render_scene,
    face_instance_ids,
    floor_up_axis,
    load_scene_mesh,
    render_depth_and_ids,
)
from scene_graph_c.scannetpp import (  # noqa: E402
    DEPTH_SIZE,
    depth_intrinsics,
    frame_index,
    load_colmap,
    read_depth_frames,
    read_rgb_frames,
    scene_paths,
)


def depth_stats(rendered: np.ndarray, measured: np.ndarray) -> dict[str, float]:
    """|diff| median / p90, signed median (rendered - measured) and pixel counts, over pixels valid in both."""
    valid = (rendered > 0) & (measured > 0)
    diff = (rendered - measured)[valid]
    return {
        "valid_frac": float(valid.mean()),
        "rendered_hit_frac": float((rendered > 0).mean()),
        "median_abs": float(np.median(np.abs(diff))) if diff.size else float("nan"),
        "p90_abs": float(np.percentile(np.abs(diff), 90)) if diff.size else float("nan"),
        "median_signed": float(np.median(diff)) if diff.size else float("nan"),
    }


def depth_edges(depth: np.ndarray, rel_jump: float = 0.05) -> np.ndarray:
    """Boolean map of depth discontinuities: neighbours differing by more than ``rel_jump`` (relative)."""
    d = depth.astype(np.float64)
    edge = np.zeros(d.shape, dtype=bool)
    for a, b, sl_a, sl_b in (
        (d[:, 1:], d[:, :-1], (slice(None), slice(1, None)), (slice(None), slice(None, -1))),
        (d[1:, :], d[:-1, :], (slice(1, None), slice(None)), (slice(None, -1), slice(None))),
    ):
        jump = np.abs(a - b) > rel_jump * np.maximum(a, b)
        edge[sl_a] |= jump
        edge[sl_b] |= jump
    return edge


def edge_distance(src: np.ndarray, dst: np.ndarray) -> tuple[float, float]:
    """Median and p90 distance (pixels) from every ``src`` edge pixel to the nearest ``dst`` edge pixel."""
    from scipy.ndimage import distance_transform_edt

    if not src.any() or not dst.any():
        return float("nan"), float("nan")
    d = distance_transform_edt(~dst)[src]
    return float(np.median(d)), float(np.percentile(d, 90))


def id_boundaries(ids: np.ndarray) -> np.ndarray:
    """Boolean map of pixels whose right or lower neighbour has a different instance id."""
    b = np.zeros(ids.shape, dtype=bool)
    b[:, :-1] |= ids[:, :-1] != ids[:, 1:]
    b[:-1, :] |= ids[:-1, :] != ids[1:, :]
    return b


def overlay(rgb: np.ndarray, red: np.ndarray, cyan: np.ndarray | None = None) -> np.ndarray:
    """RGB image with ``red`` pixels painted red and (optionally) ``cyan`` pixels painted cyan."""
    import cv2

    out = rgb.copy()
    k = np.ones((3, 3), np.uint8)
    out[cv2.dilate(red.astype(np.uint8), k).astype(bool)] = (255, 0, 0)
    if cyan is not None:
        out[cv2.dilate(cyan.astype(np.uint8), k).astype(bool)] = (0, 255, 255)
    return out


def colorize(depth: np.ndarray, vmax: float = 5.0) -> np.ndarray:
    """Depth (metres) -> RGB colour map (TURBO); 0 stays black."""
    import cv2

    c = cv2.applyColorMap((np.clip(depth / vmax, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_TURBO)[..., ::-1]
    c[depth <= 0] = 0
    return c


def save_rgb(path: Path, image: np.ndarray) -> None:
    import cv2

    if image.shape[1] > 1000:  # keep the PNGs small: half resolution for the full-size overlays
        image = cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), image[..., ::-1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene", required=True)
    ap.add_argument("--root", default="/data/data")
    ap.add_argument("--out", default="/outputs/check_projection")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    p = scene_paths(args.root, args.scene)
    cam, poses = load_colmap(p.colmap)
    names = sorted(poses)
    vertices, faces, vertex_ids, labels = load_scene_mesh(p.mesh, p.segments, p.segments_anno)
    print(f"mesh: {len(vertices)} vertices, {len(faces)} faces, {len(set(vertex_ids.tolist()) - {-1})} instances")
    is_floor = np.char.lower(labels.astype(str)) == "floor"
    up = floor_up_axis(vertices, is_floor)
    print(f"floor normal (up, V8) = {np.array2string(up, precision=5)}  ({is_floor.sum()} floor vertices)")
    scene = build_render_scene(vertices, faces, face_instance_ids(faces, vertex_ids))

    picks = [names[0], names[len(names) // 2], names[-1]]
    idx = [frame_index(n) for n in picks]
    rgbs = read_rgb_frames(p.rgb, idx)
    depths = read_depth_frames(p.depth, idx)
    K_full = cam.K
    K_d = depth_intrinsics(K_full, (cam.width, cam.height))
    dw, dh = DEPTH_SIZE
    for name, i in zip(picks, idx, strict=True):
        T = poses[name]
        measured = depth_to_metres(depths[i])
        rendered, ids_d = render_depth_and_ids(scene, K_d, T, dw, dh)
        s = depth_stats(rendered, measured)
        print(
            f"{name} @ depth res {dw}x{dh}: |diff| median {100 * s['median_abs']:.2f} cm, "
            f"p90 {100 * s['p90_abs']:.2f} cm, "
            f"signed median {100 * s['median_signed']:+.2f} cm, valid {100 * s['valid_frac']:.1f}%, "
            f"mesh hit {100 * s['rendered_hit_frac']:.1f}%"
        )
        rendered_f, ids_f = render_depth_and_ids(scene, K_full, T, cam.width, cam.height)
        s_f = depth_stats(resize_nearest(rendered_f, (dh, dw)), measured)
        print(
            f"{name} @ full res {cam.width}x{cam.height} (nearest-subsampled to depth res): |diff| median "
            f"{100 * s_f['median_abs']:.2f} cm, p90 {100 * s_f['p90_abs']:.2f} cm, "
            f"signed median {100 * s_f['median_signed']:+.2f} cm"
        )
        e_meas, e_rend = depth_edges(measured), depth_edges(rendered)
        m50, m90 = edge_distance(e_meas, e_rend)
        r50, r90 = edge_distance(e_rend, e_meas)
        print(
            f"{name} depth-edge distance at depth res (px): iPhone->mesh median {m50:.1f} p90 {m90:.1f}; "
            f"mesh->iPhone median {r50:.1f} p90 {r90:.1f}  ({e_meas.sum()} / {e_rend.sum()} edge px)"
        )
        measured_up = resize_nearest(measured, (cam.height, cam.width))
        base = out / f"{args.scene}_{i:06d}"
        save_rgb(Path(f"{base}_overlay_ids.png"), overlay(rgbs[i], id_boundaries(ids_f)))
        save_rgb(
            Path(f"{base}_overlay_depth_edges.png"), overlay(rgbs[i], depth_edges(rendered_f), depth_edges(measured_up))
        )
        diff = np.where((rendered > 0) & (measured > 0), rendered - measured, 0.0)
        panel = np.concatenate(
            [colorize(rendered), colorize(measured), colorize(np.abs(diff) * 10.0, vmax=1.0)], axis=1
        ).astype(np.uint8)
        save_rgb(Path(f"{base}_depth_rendered_measured_absdiffx10.png"), panel)
    print(f"wrote overlays to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
