"""CLIP ViT-L/14 embeddings of detection crops (D-9 R-5), precomputed from stored segmentation frames.

    just server-run 0 python scripts/embed_crops.py --config sam3 --scene cc5237fd77 --resume

For every frame npz under /outputs/seg/<config>/<scene>/ (format 2, see scene_graph_c.segment) and every detection
with ``score >= --min-score``, the crop is the detection box padded by 20 px (clipped to the image, ConceptGraphs).
The CLIP image embedding of the crop (L2-normalised, float16) is written to
/outputs/emb/<config>/<scene>/frame_<index>.npz with ``det_index`` (int32, index into the segmentation frame's
detections), ``embeddings`` (float16, (K, 768)), ``model`` and ``pad_px``; plus a manifest.json. The run refuses a
scene whose segmentation manifest is not marked complete. With --resume, frames already embedded are skipped.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.scannetpp import iter_rgb_frames, scene_paths  # noqa: E402
from scene_graph_c.segment import frame_file  # noqa: E402

PAD_PX = 20
MODEL = "clip-vit-large-patch14"


def padded_crop_box(box: np.ndarray, h: int, w: int, pad: int = PAD_PX) -> tuple[int, int, int, int]:
    """Integer crop rectangle x0, y0, x1, y1 (exclusive) of an xyxy box padded by ``pad`` px, clipped to the image;
    at least one pixel wide and high."""
    x0 = int(np.clip(np.floor(box[0]) - pad, 0, w - 1))
    y0 = int(np.clip(np.floor(box[1]) - pad, 0, h - 1))
    x1 = int(np.clip(np.ceil(box[2]) + pad, x0 + 1, w))
    y1 = int(np.clip(np.ceil(box[3]) + pad, y0 + 1, h))
    return x0, y0, x1, y1


def main() -> int:
    import torch
    from PIL import Image
    from transformers import CLIPModel, CLIPProcessor

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True, choices=["sam3", "gdino_sam2"])
    ap.add_argument("--scene", required=True)
    ap.add_argument("--root", default="/data/data")
    ap.add_argument("--seg", default="/outputs/seg")
    ap.add_argument("--out", default="/outputs/emb")
    ap.add_argument("--weights", default=f"/weights/{MODEL}")
    ap.add_argument("--min-score", type=float, default=0.1)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument(
        "--allow-incomplete", action="store_true", help="embed the frames on disk of a running segmentation"
    )
    ap.add_argument("--max-frames", type=int, default=0, help="stop after this many frames (testing)")
    args = ap.parse_args()

    seg_dir = Path(args.seg) / args.config / args.scene
    seg_manifest = json.loads((seg_dir / "manifest.json").read_text())
    if not seg_manifest.get("complete") and not args.allow_incomplete:
        raise SystemExit(f"segmentation of {seg_dir} is not complete")
    frames = seg_manifest["frames"] if seg_manifest.get("complete") else seg_manifest["frames_on_disk"]
    out_dir = Path(args.out) / args.config / args.scene
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [f for f in frames if not (args.resume and frame_file(out_dir, f).exists())]
    if args.max_frames:
        todo = todo[: args.max_frames]
    print(f"{len(frames)} frames, {len(todo)} to embed", flush=True)

    processor = CLIPProcessor.from_pretrained(args.weights, local_files_only=True)
    model = CLIPModel.from_pretrained(args.weights, local_files_only=True, dtype=torch.float16).to("cuda").eval()
    t_start, n_crops = time.monotonic(), 0
    for k, (f, rgb) in enumerate(iter_rgb_frames(scene_paths(args.root, args.scene).rgb, todo)):
        with np.load(frame_file(seg_dir, f), allow_pickle=False) as z:
            scores, boxes = z["scores"], z["boxes"]
        keep = np.flatnonzero(scores >= args.min_score).astype(np.int32)
        h, w = rgb.shape[:2]
        crops = []
        for i in keep:
            x0, y0, x1, y1 = padded_crop_box(boxes[i], h, w)
            crops.append(Image.fromarray(rgb[y0:y1, x0:x1]))
        emb = np.zeros((len(keep), model.config.projection_dim), dtype=np.float16)
        with torch.inference_mode():
            for s in range(0, len(crops), args.batch):
                pix = processor(images=crops[s : s + args.batch], return_tensors="pt")["pixel_values"]
                # vision tower + projection explicitly: get_image_features' return type differs across versions
                pooled = model.vision_model(pixel_values=pix.to("cuda", torch.float16)).pooler_output
                e = model.visual_projection(pooled)
                emb[s : s + args.batch] = torch.nn.functional.normalize(e.float(), dim=-1).cpu().numpy()
        tmp = out_dir / f"frame_{f:06d}.npz.tmp.npz"
        np.savez(tmp, det_index=keep, embeddings=emb, model=np.str_(MODEL), pad_px=np.int64(PAD_PX))
        tmp.replace(frame_file(out_dir, f))
        n_crops += len(keep)
        if (k + 1) % 50 == 0:
            print(f"[{k + 1}/{len(todo)}] {n_crops} crops, {time.monotonic() - t_start:.0f} s", flush=True)
    manifest = {
        "config": args.config,
        "scene": args.scene,
        "model": MODEL,
        "pad_px": PAD_PX,
        "min_score": args.min_score,
        "frames": frames,
        "complete": all(frame_file(out_dir, f).exists() for f in frames),
        "segmentation_revision": seg_manifest.get("revision"),
        "revision": (Path(__file__).resolve().parents[1] / "REVISION").read_text().strip()
        if (Path(__file__).resolve().parents[1] / "REVISION").exists()
        else "unknown",
        "crops_this_run": n_crops,
        "seconds_this_run": round(time.monotonic() - t_start, 1),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"done: {n_crops} crops in {manifest['seconds_this_run']} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
