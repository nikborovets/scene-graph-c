"""CLIP ViT-L/14 embeddings of the GT thing nodes (D-9 R-5), for the embedding term of the association (notebook 09).

    just server-run 0 python scripts/embed_nodes.py --scene cc5237fd77

For every thing node ``obj_<id>`` of ``<outputs>/gt_graphs/<scene>.json``, the ``--views`` frames of the rendered GT
id map (``<outputs>/visibility/<scene>_ids_depthres.npz``) with the most pixels of the instance are taken (ties: the
earlier frame). In each, the crop is the box of the instance mask, scaled from depth to RGB resolution and padded by
20 px (``embed_crops.padded_crop_box``, the detection crop rule). The node embedding is the L2-normalised mean of the
L2-normalised crop embeddings. Nodes seen in no frame get none. Writes ``<outputs>/emb_nodes/<scene>.npz`` with
``node_ids``, ``embeddings`` (float32, (M, 768)), ``frames`` and ``pixels`` ((M, views), -1 / 0 padded),
``node_views``, ``model`` and ``pad_px``, and ``<scene>.json`` with the counts and the revision.

In a real update the nodes of the previous graph would carry the embedding of their last observation; here the GT
masks stand in for it (R-5). Only the nodes that remain in G' are read by the association, so removed things never
contribute an embedding.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from embed_crops import MODEL, PAD_PX, padded_crop_box  # noqa: E402

from scene_graph_c.oracle import thing_ids_from_graph  # noqa: E402
from scene_graph_c.scannetpp import iter_rgb_frames, scene_paths  # noqa: E402


def best_views(ids: np.ndarray, frames: np.ndarray, instance: int, views: int) -> list[tuple[int, int, int]]:
    """``[(frame, pixels, map index)]`` of the ``views`` id maps with the most pixels of ``instance`` (ties: earlier
    frame); only maps where it has at least one pixel."""
    counts = (ids == instance).sum(axis=(1, 2))
    order = sorted((i for i in range(len(frames)) if counts[i] > 0), key=lambda i: (-int(counts[i]), int(frames[i])))
    return [(int(frames[i]), int(counts[i]), i) for i in order[:views]]


def mask_box_rgb(mask: np.ndarray, rgb_hw: tuple[int, int]) -> np.ndarray:
    """xyxy box (RGB pixels, float) of a depth-resolution bool mask: pixel edges scaled by the resolution ratio."""
    ys, xs = np.nonzero(mask)
    sy, sx = rgb_hw[0] / mask.shape[0], rgb_hw[1] / mask.shape[1]
    return np.array([xs.min() * sx, ys.min() * sy, (xs.max() + 1) * sx, (ys.max() + 1) * sy], dtype=np.float64)


def main() -> int:
    import torch
    from PIL import Image
    from transformers import CLIPModel, CLIPProcessor

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene", required=True)
    ap.add_argument("--root", default="/data/data")
    ap.add_argument("--outputs", default="/outputs")
    ap.add_argument("--weights", default=f"/weights/{MODEL}")
    ap.add_argument("--views", type=int, default=3)
    args = ap.parse_args()

    out = Path(args.outputs)
    graph = json.loads((out / "gt_graphs" / f"{args.scene}.json").read_text())
    things = thing_ids_from_graph(graph)
    with np.load(out / "visibility" / f"{args.scene}_ids_depthres.npz") as z:
        frames, ids = z["frames"], z["ids"]
    plan = {obj: best_views(ids, frames, obj, args.views) for obj in sorted(things)}
    wanted: dict[int, list[tuple[int, int]]] = {}  # frame -> [(object, map index)]
    for obj, vs in plan.items():
        for f, _, i in vs:
            wanted.setdefault(f, []).append((obj, i))

    processor = CLIPProcessor.from_pretrained(args.weights, local_files_only=True)
    model = CLIPModel.from_pretrained(args.weights, local_files_only=True, dtype=torch.float16).to("cuda").eval()
    t0 = time.monotonic()
    crops: dict[int, list[np.ndarray]] = {}
    for f, rgb in iter_rgb_frames(scene_paths(args.root, args.scene).rgb, sorted(wanted)):
        h, w = rgb.shape[:2]
        images, owners = [], []
        for obj, i in wanted[f]:
            x0, y0, x1, y1 = padded_crop_box(mask_box_rgb(ids[i] == obj, (h, w)), h, w)
            images.append(Image.fromarray(rgb[y0:y1, x0:x1]))
            owners.append(obj)
        with torch.inference_mode():
            pix = processor(images=images, return_tensors="pt")["pixel_values"]
            pooled = model.vision_model(pixel_values=pix.to("cuda", torch.float16)).pooler_output
            e = torch.nn.functional.normalize(model.visual_projection(pooled).float(), dim=-1).cpu().numpy()
        for obj, v in zip(owners, e, strict=True):
            crops.setdefault(obj, []).append(v)

    node_ids, embs, fr, px = [], [], [], []
    for obj, vs in plan.items():
        if not vs:
            continue
        m = np.mean(crops[obj], axis=0)
        node_ids.append(f"obj_{obj}")
        embs.append((m / np.linalg.norm(m)).astype(np.float32))
        fr.append([f for f, _, _ in vs] + [-1] * (args.views - len(vs)))
        px.append([c for _, c, _ in vs] + [0] * (args.views - len(vs)))
    dst = out / "emb_nodes"
    dst.mkdir(parents=True, exist_ok=True)
    tmp = dst / f"{args.scene}.tmp.npz"
    np.savez(
        tmp,
        node_ids=np.array(node_ids, dtype=np.str_),
        embeddings=np.array(embs, dtype=np.float32).reshape(len(embs), -1),
        frames=np.array(fr, dtype=np.int64).reshape(len(fr), args.views),
        pixels=np.array(px, dtype=np.int64).reshape(len(px), args.views),
        node_views=np.int64(args.views),
        model=np.str_(MODEL),
        pad_px=np.int64(PAD_PX),
    )
    tmp.replace(dst / f"{args.scene}.npz")
    rev = Path(__file__).resolve().parents[1] / "REVISION"
    info = {
        "scene": args.scene,
        "n_things": len(things),
        "n_embedded": len(node_ids),
        "n_with_fewer_views": sum(0 < len(v) < args.views for v in plan.values()),
        "node_views": args.views,
        "model": MODEL,
        "pad_px": PAD_PX,
        "revision": rev.read_text().strip() if rev.exists() else "unknown",
        "seconds": round(time.monotonic() - t0, 1),
    }
    (dst / f"{args.scene}.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
