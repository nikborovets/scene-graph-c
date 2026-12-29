"""Merge the stored SAM 3 frames of the 24 base prompts with the frames of the 32 added prompts, frame by frame.

usage: python scripts/posthoc/vocab_merge.py <scene>

Reads OUTPUTS/seg/sam3/<scene>, OUTPUTS/seg/sam3_n14new/<scene> and configs/vocabulary_n14.json; writes
POSTHOC/n14/seg/sam3/<scene> (one npz per frame and manifest.json). Report section 4.13, notebook 14.

Checks: both manifests complete, equal frame sets, equal frame and image size per file, disjoint prompts, merged prompts
equal to the things of configs/vocabulary_n14.json in order, merged counts equal to the sums. Masks are not decoded: the
bit-packed arrays are concatenated and the offsets of the second file shifted.
"""

from __future__ import annotations

import json
import sys

import numpy as np
from paths import OUTPUTS, POSTHOC, REPO


def main() -> None:
    scene = sys.argv[1]
    old_dir = OUTPUTS / "seg/sam3" / scene
    new_dir = OUTPUTS / "seg/sam3_n14new" / scene
    out_dir = POSTHOC / "n14/seg/sam3" / scene
    vocab = json.loads((REPO / "configs/vocabulary_n14.json").read_text())
    want_prompts = [c["prompt"] for c in vocab["classes"]]

    mo, mn = (json.loads((d / "manifest.json").read_text()) for d in (old_dir, new_dir))
    assert mo["complete"] and mn["complete"], "segmentation not complete"
    assert mo["score_threshold"] == mn["score_threshold"] == 0.05
    fo, fn = sorted(mo["frames"]), sorted(mn["frames"])
    assert fo == fn, ("frame sets differ", len(fo), len(fn))
    po, pn = list(mo["prompts"]), list(mn["prompts"])
    assert not set(po) & set(pn)
    prompts = po + pn
    assert prompts == want_prompts, "merged prompts are not the n14 vocabulary order"
    out_dir.mkdir(parents=True, exist_ok=True)
    n_old = n_new = 0
    per_class: dict[str, int] = {}
    for f in fo:
        name = f"frame_{f:06d}.npz"
        dst = out_dir / name
        with np.load(old_dir / name, allow_pickle=False) as a, np.load(new_dir / name, allow_pickle=False) as b:
            assert int(a["format_version"]) == int(b["format_version"]) == 2
            assert int(a["frame"]) == int(b["frame"]) == f
            assert list(a["image_size"]) == list(b["image_size"])
            assert list(a["prompts"]) == po and list(b["prompts"]) == pn
            na, nb = len(a["scores"]), len(b["scores"])
            crops = [a["mask_crops"].reshape(-1, 4), b["mask_crops"].reshape(-1, 4)]
            offsets = [a["mask_offsets"], b["mask_offsets"][1:] + a["mask_offsets"][-1]]
            boxes = [a["boxes"].reshape(-1, 4), b["boxes"].reshape(-1, 4)]
            merged = {
                "mask_bits": np.concatenate([a["mask_bits"], b["mask_bits"]]),
                "mask_crops": np.concatenate(crops).astype(np.int32),
                "mask_offsets": np.concatenate(offsets).astype(np.int64),
                "image_size": a["image_size"],
                "labels": np.concatenate([a["labels"].astype(str), b["labels"].astype(str)]),
                "scores": np.concatenate([a["scores"], b["scores"]]).astype(np.float32),
                "mask_scores": np.concatenate([a["mask_scores"], b["mask_scores"]]).astype(np.float32),
                "boxes": np.concatenate(boxes).astype(np.float32),
                "frame": np.int64(f),
                "config": np.str_("sam3"),
                "prompts": np.asarray(prompts, dtype=str),
                "format_version": np.int64(2),
            }
        n = len(merged["scores"])
        assert n == na + nb and len(merged["mask_offsets"]) == n + 1
        assert merged["mask_offsets"][-1] == len(merged["mask_bits"])
        assert len(merged["labels"]) == len(merged["boxes"]) == len(merged["mask_crops"]) == n
        tmp = dst.with_name(dst.name + ".tmp.npz")
        np.savez_compressed(tmp, **merged)
        tmp.replace(dst)
        n_old += na
        n_new += nb
        for lab in merged["labels"]:
            per_class[str(lab)] = per_class.get(str(lab), 0) + 1
    keys = ("format_version", "config", "scene", "frames", "frames_on_disk", "model", "score_threshold",
            "mask_threshold")  # fmt: skip
    man = {k: mo[k] for k in keys}
    merged_from = {
        "old": {
            "dir": str(old_dir),
            "revision": mo.get("revision"),
            "gpu_seconds_total": mo.get("gpu_seconds_total"),
            "n_detections": n_old,
        },
        "new": {
            "dir": str(new_dir),
            "revision": mn.get("revision"),
            "gpu_seconds_total": mn.get("gpu_seconds_total"),
            "n_detections": n_new,
        },
    }
    man.update(
        {
            "complete": True,
            "prompts": prompts,
            "note": "notebook 14 merge of the notebook-12 frames and the new-prompt frames",
            "merged_from": merged_from,
            "detections_per_class": per_class,
        }
    )
    (out_dir / "manifest.json").write_text(json.dumps(man))
    print(
        scene, "frames", len(fo), "old", n_old, "new", n_new, "merged", n_old + n_new,
        "gpu_s new", mn.get("gpu_seconds_total"),
    )  # fmt: skip


if __name__ == "__main__":
    main()
