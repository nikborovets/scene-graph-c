"""Run one segmentation configuration (D-6) on COLMAP frames of one scene and write masks, manifest and overlays.

    just server-run 0 python scripts/run_segmentation.py --config sam3 --scene a24f64f7fb --num-frames 10
    just server-run 0 python scripts/run_segmentation.py --config gdino_sam2 --scene a24f64f7fb --num-frames 10
    just server-run 0 python scripts/run_segmentation.py --config gdino_sam2_c3 --scene a24f64f7fb --num-frames 10
        (chunked Grounding DINO prompts, 3 thing classes per pass; output dir /outputs/seg/gdino_sam2_c3/<scene>)

    just server-run 0 python scripts/run_segmentation.py --config sam3 --scene cc5237fd77 --all-frames --resume \
        --score-threshold 0.05 --overlays 0
    just server-run 0 python scripts/run_segmentation.py --config gdino_sam2 --scene cc5237fd77 --all-frames --resume \
        --box-threshold 0.05 --text-threshold 0.05 --overlays 0

The last two are the settings of the stored masks behind the report: both models keep everything above 0.05.
--score-threshold is for sam3 only and is ignored for the gdino_sam2 configurations, whose own thresholds default to
0.1.

Output: /outputs/seg/<config>/<scene>/frame_<index>.npz, manifest.json and overlays/*.png
(format: see scene_graph_c.segment). Frames are spread evenly over the COLMAP frames of the sequence, or all of
them with --all-frames. With --resume, frames whose npz already exists are skipped, so a crashed overnight run
continues where it stopped; the manifest is rewritten every few frames and lists every frame on disk.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.scannetpp import frame_index, iter_rgb_frames, load_colmap, scene_paths  # noqa: E402
from scene_graph_c.segment import (  # noqa: E402
    CONFIGS,
    FORMAT_VERSION,
    GDINO_BOX_THRESHOLD,
    GDINO_TEXT_THRESHOLD,
    LOW_SCORE,
    FrameDetections,
    GroundingDinoSam2Segmenter,
    Sam3Segmenter,
    frame_file,
    save_detections,
)


def spread_frames(indices: list[int], n: int) -> list[int]:
    """``n`` indices spread evenly over the sorted ``indices`` (first and last included when n >= 2)."""
    indices = sorted(indices)
    if n >= len(indices):
        return indices
    pos = np.linspace(0, len(indices) - 1, n).round().astype(int)
    return [indices[i] for i in dict.fromkeys(pos.tolist())]


def draw_overlay(rgb: np.ndarray, det: FrameDetections, min_score: float = 0.0) -> np.ndarray:
    """RGB image with coloured masks, boxes and ``label score`` captions (cv2 is imported here)."""
    import cv2

    out = rgb.copy()
    rng = np.random.default_rng(0)
    colours = {name: rng.integers(60, 256, 3).tolist() for name in det.prompts}
    for i in np.argsort(-det.scores):
        if det.scores[i] < min_score:
            continue
        colour = np.asarray(colours[str(det.labels[i])], dtype=np.float32)
        m = det.masks[i]
        out[m] = (0.5 * out[m] + 0.5 * colour).astype(np.uint8)
    for i in range(len(det)):
        if det.scores[i] < min_score:
            continue
        x0, y0, x1, y1 = (int(v) for v in det.boxes[i])
        colour = colours[str(det.labels[i])]
        cv2.rectangle(out, (x0, y0), (x1, y1), colour, 3)
        cv2.putText(
            out, f"{det.labels[i]} {det.scores[i]:.2f}", (x0, max(y0 - 6, 18)), cv2.FONT_HERSHEY_SIMPLEX, 1.0, colour, 2
        )
    return out


def read_revision() -> str:
    path = Path(__file__).resolve().parents[1] / "REVISION"
    return path.read_text().strip() if path.exists() else "unknown"


def main() -> int:
    import torch

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True, choices=list(CONFIGS))
    ap.add_argument("--scene", default="a24f64f7fb")
    ap.add_argument("--root", default="/data/data")
    ap.add_argument("--out", default="/outputs/seg")
    ap.add_argument("--num-frames", type=int, default=10)
    ap.add_argument("--overlays", type=int, default=3, help="number of overlay PNGs (evenly chosen among the frames)")
    ap.add_argument("--overlay-min-score", type=float, default=0.3)
    ap.add_argument("--multimask", action="store_true", help="gdino_sam2: take the best of SAM 2.1's 3 masks per box")
    ap.add_argument("--box-threshold", type=float, default=GDINO_BOX_THRESHOLD, help="gdino_sam2* only")
    ap.add_argument("--text-threshold", type=float, default=GDINO_TEXT_THRESHOLD, help="gdino_sam2* only")
    ap.add_argument("--tag", default="", help="suffix of the output config directory, to keep variants apart")
    ap.add_argument("--all-frames", action="store_true", help="every COLMAP frame (overrides --num-frames)")
    ap.add_argument("--resume", action="store_true", help="skip frames whose npz already exists")
    ap.add_argument("--score-threshold", type=float, default=LOW_SCORE, help="sam3 only: lowest score kept")
    ap.add_argument("--manifest-every", type=int, default=25, help="rewrite the manifest every N frames")
    ap.add_argument(
        "--things-json",
        help="sam3 only: JSON list of thing prompts that replaces the vocabulary's (notebook 14: the new classes only)",
    )
    args = ap.parse_args()

    paths = scene_paths(args.root, args.scene)
    _, poses = load_colmap(paths.colmap)
    all_frames = sorted(frame_index(name) for name in poses)
    frames = all_frames if args.all_frames else spread_frames(all_frames, args.num_frames)
    out_dir = Path(args.out) / (args.config + args.tag) / args.scene
    (out_dir / "overlays").mkdir(parents=True, exist_ok=True)
    todo = [f for f in frames if not (args.resume and frame_file(out_dir, f).exists())]
    print(f"{len(frames)} frames, {len(frames) - len(todo)} already done, {len(todo)} to run", flush=True)

    t0 = time.monotonic()
    if args.things_json and args.config != "sam3":
        ap.error("--things-json is for --config sam3 only")
    things = tuple(json.loads(Path(args.things_json).read_text())) if args.things_json else None
    seg = (
        (
            Sam3Segmenter(score_threshold=args.score_threshold, things=things)
            if things
            else Sam3Segmenter(score_threshold=args.score_threshold)
        )
        if args.config == "sam3"
        else GroundingDinoSam2Segmenter.for_config(
            args.config,
            box_threshold=args.box_threshold,
            text_threshold=args.text_threshold,
            multimask=args.multimask,
        )
    )
    load_s = time.monotonic() - t0
    print(f"loaded {args.config} in {load_s:.1f} s", flush=True)

    torch.cuda.reset_peak_memory_stats()
    manifest_path = out_dir / "manifest.json"
    old = json.loads(manifest_path.read_text()) if args.resume and manifest_path.exists() else {}
    per_frame = [r for r in old.get("per_frame", []) if frame_file(out_dir, r["frame"]).exists()]
    overlay_frames = set(spread_frames(frames, args.overlays)) if args.overlays > 0 else set()

    def write_manifest(done: bool) -> None:
        steady = [r["seconds"] for r in per_frame[1:]] or [r["seconds"] for r in per_frame] or [0.0]
        manifest = {
            "format_version": FORMAT_VERSION,
            "config": args.config,
            "scene": args.scene,
            "frames": frames,
            "frames_on_disk": sorted(r["frame"] for r in per_frame),
            "complete": done and all(frame_file(out_dir, f).exists() for f in frames),
            "revision": read_revision(),
            **seg.manifest(),
            "load_seconds": round(load_s, 2),
            "peak_gpu_memory_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
            "mean_seconds_per_frame_excluding_first": round(float(np.mean(steady)), 3),
            "gpu_seconds_total": round(float(sum(r["seconds"] for r in per_frame)), 1),
            "detections_per_class": dict(sorted(counts.items())),
            "per_frame": per_frame,
        }
        tmp = manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(manifest, indent=1))
        tmp.replace(manifest_path)  # atomic: a crash never leaves a half-written manifest

    counts = Counter(old.get("detections_per_class", {}))
    for k, (f, rgb) in enumerate(iter_rgb_frames(paths.rgb, todo)):
        torch.cuda.synchronize()
        t = time.monotonic()
        det = seg(rgb, f)
        torch.cuda.synchronize()
        dt = time.monotonic() - t
        save_detections(frame_file(out_dir, f), det)
        counts.update(det.labels.tolist())
        per_frame.append({"frame": f, "seconds": round(dt, 3), "detections": len(det)})
        print(f"[{k + 1}/{len(todo)}] frame {f}: {len(det)} detections, {dt:.2f} s", flush=True)
        if f in overlay_frames:
            import cv2

            overlay = draw_overlay(rgb, det, args.overlay_min_score)
            cv2.imwrite(str(out_dir / "overlays" / f"frame_{f:06d}.png"), overlay[:, :, ::-1])
        if (k + 1) % args.manifest_every == 0:
            write_manifest(done=False)
    write_manifest(done=True)
    print(f"wrote {manifest_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
