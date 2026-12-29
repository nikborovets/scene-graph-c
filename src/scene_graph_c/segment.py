"""Open-vocabulary instance segmentation, the two configurations of D-6 (pipeline stage [2]).

Configurations
--------------
* ``sam3``: SAM 3 (``transformers.Sam3Model``) with text prompts, one class per call (D-2). Every instance
  with a score above a LOW threshold is kept and its score is stored; the operating point is chosen later.
* ``gdino_sam2``: Grounding DINO base with ONE joint prompt (thing classes + anchor names, D-2), low box/text
  thresholds, our own per-class NMS, anchor detections discarded; then SAM 2.1 with the surviving boxes as
  prompts (one mask per box).
* ``gdino_sam2_c3`` (chunked prompting, round 5): the same, but the thing classes in vocabulary order are split
  into consecutive chunks of 3 and Grounding DINO runs once per chunk (the joint prompt dilutes the scores, see
  the C1 diagnosis); the per-class NMS runs inside every chunk and once more over the union. ``gdino_sam2_c3a`` is
  the same with the anchor names appended to every chunk (their detections are discarded as in the joint prompt).
  The stored ``config`` field and the output directory carry the variant name; ``gdino_sam2`` outputs are unchanged.

Output format (``FORMAT_VERSION`` 2), one ``frame_<index:06d>.npz`` per frame, written by :func:`save_detections`
with ``np.savez_compressed``. Masks are stored cropped to their pixel box and bit-packed (version 1 stored full
(N, H, W) bool masks; compressing ~500 of them per frame cost 5 s, more than SAM 3 itself). :func:`load_detections`
reads both versions and returns full-resolution masks.
-------------------------------------------------------------------------------------------------------------
``mask_bits``   uint8   (B,)       concatenated ``np.packbits`` of every cropped mask (row-major), in detection order
``mask_crops``  int32   (N, 4)     crop rectangle of each mask: x0, y0, x1, y1 (pixel columns x0..x1-1, rows y0..y1-1)
``mask_offsets`` int64  (N + 1,)   mask i is ``mask_bits[mask_offsets[i]:mask_offsets[i + 1]]``
``image_size``  int64   (2,)       H, W of the full-resolution image
``labels``      str     (N,)       class name, always an entry of ``prompts`` (a thing class)
``scores``      float32 (N,)       detector score of the instance (SAM 3 score, or Grounding DINO class score)
``mask_scores`` float32 (N,)       score of the mask itself (SAM 3: equal to ``scores``; SAM 2.1: predicted IoU)
``boxes``       float32 (N, 4)     xyxy in pixels, x right, y down, in the full-resolution image
``frame``       int                0-based frame index (the number in ``frame_%06d.jpg``)
``config``      str                ``"sam3"`` or ``"gdino_sam2"``
``prompts``     str     (P,)       the thing-class prompt list, in order (anchors are never stored)
``format_version`` int

The run manifest (``manifest.json`` next to the frames) is written by ``scripts/run_segmentation.py``.

After loading, ``masks`` is bool (N, H, W) at full RGB resolution, ``masks[i, v, u]`` is pixel row v, column u (D-18).
The vocabulary is frozen in ``configs/vocabulary.json`` (D-2).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

FORMAT_VERSION = 2
CHUNKED_CONFIGS: dict[str, tuple[int, bool]] = {  # variant -> (chunk size, anchors appended to every chunk)
    "gdino_sam2_c3": (3, False),
    "gdino_sam2_c3a": (3, True),
}
CONFIGS = ("sam3", "gdino_sam2", *CHUNKED_CONFIGS)

# Vocabulary (D-2): frozen in configs/vocabulary.json (2026-12-14) from the labels of all 50 scenes.
VOCABULARY_JSON = Path(__file__).resolve().parents[2] / "configs" / "vocabulary.json"


def load_vocabulary(path: str | Path = VOCABULARY_JSON) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(thing prompts, anchor prompts) from the frozen vocabulary file, in file order."""
    doc = json.loads(Path(path).read_text())
    return tuple(c["prompt"] for c in doc["classes"]), tuple(doc["anchors"])


THINGS, ANCHORS = load_vocabulary()

LOW_SCORE = 0.1  # SAM 3: keep everything above this, the operating point is chosen later (D-6)
GDINO_BOX_THRESHOLD = (
    0.1  # Grounding DINO: LOW on purpose (same reason); a 22-class joint prompt gives scores of 0.1-0.3
)
GDINO_TEXT_THRESHOLD = 0.1
NMS_IOU = 0.5


@dataclass
class FrameDetections:
    """All detections of one frame; see the module docstring for the conventions."""

    frame: int
    config: str
    prompts: tuple[str, ...]
    masks: np.ndarray  # (N, H, W) bool
    labels: np.ndarray  # (N,) str
    scores: np.ndarray  # (N,) float32
    mask_scores: np.ndarray  # (N,) float32
    boxes: np.ndarray  # (N, 4) float32 xyxy

    def __len__(self) -> int:
        return len(self.labels)


def frame_file(out_dir: str | Path, frame: int) -> Path:
    """Path of the npz of one frame."""
    return Path(out_dir) / f"frame_{frame:06d}.npz"


def save_detections(path: str | Path, det: FrameDetections) -> None:
    """Write one frame in the documented format (arrays are cast to the documented dtypes).

    The file is written under a temporary name and renamed, so a crash never leaves a truncated npz that a resumed
    run would take as done."""
    n = len(det)
    if (
        det.masks.shape[0] != n
        or det.scores.shape != (n,)
        or det.mask_scores.shape != (n,)
        or det.boxes.shape != (n, 4)
    ):
        raise ValueError("detection arrays have inconsistent lengths")
    h, w = det.masks.shape[1:]
    crops = np.zeros((n, 4), dtype=np.int32)
    chunks, offsets = [], [0]
    for k in range(n):
        m = np.asarray(det.masks[k], dtype=bool)
        rows, cols = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
        if len(rows):
            crops[k] = (cols[0], rows[0], cols[-1] + 1, rows[-1] + 1)
        x0, y0, x1, y1 = crops[k]
        bits = np.packbits(m[y0:y1, x0:x1].ravel())
        chunks.append(bits)
        offsets.append(offsets[-1] + len(bits))
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp.npz")
    np.savez_compressed(
        tmp,
        mask_bits=np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.uint8),
        mask_crops=crops,
        mask_offsets=np.asarray(offsets, dtype=np.int64),
        image_size=np.asarray([h, w], dtype=np.int64),
        labels=np.asarray(det.labels, dtype=str),
        scores=det.scores.astype(np.float32),
        mask_scores=det.mask_scores.astype(np.float32),
        boxes=det.boxes.astype(np.float32),
        frame=np.int64(det.frame),
        config=np.str_(det.config),
        prompts=np.asarray(det.prompts, dtype=str),
        format_version=np.int64(FORMAT_VERSION),
    )
    tmp.replace(path)


def load_detections(path: str | Path, min_score: float | None = None) -> FrameDetections:
    """Read one frame written by :func:`save_detections` (format 1 or 2).

    With ``min_score``, only detections with ``scores >= min_score`` are returned (and only their masks decoded)."""
    with np.load(path, allow_pickle=False) as z:
        version = int(z["format_version"])
        if version not in (1, 2):
            raise ValueError(f"unsupported format version {version}")
        scores = z["scores"]
        keep = np.arange(len(scores)) if min_score is None else np.flatnonzero(scores >= min_score)
        if version == 1:
            masks = z["masks"][keep]
        else:
            h, w = (int(v) for v in z["image_size"])
            bits, crops, offsets = z["mask_bits"], z["mask_crops"], z["mask_offsets"]
            masks = np.zeros((len(keep), h, w), dtype=bool)
            for out, k in enumerate(keep):
                x0, y0, x1, y1 = (int(v) for v in crops[k])
                size = (y1 - y0) * (x1 - x0)
                if size:
                    flat = np.unpackbits(bits[offsets[k] : offsets[k + 1]], count=size).astype(bool)
                    masks[out, y0:y1, x0:x1] = flat.reshape(y1 - y0, x1 - x0)
        return FrameDetections(
            frame=int(z["frame"]),
            config=str(z["config"]),
            prompts=tuple(str(p) for p in z["prompts"]),
            masks=masks,
            labels=z["labels"][keep],
            scores=scores[keep],
            mask_scores=z["mask_scores"][keep],
            boxes=z["boxes"][keep],
        )


def box_iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU of xyxy boxes ``a`` (N, 4) and ``b`` (M, 4) -> (N, M); zero-area boxes give 0."""
    a = np.asarray(a, dtype=np.float64).reshape(-1, 4)
    b = np.asarray(b, dtype=np.float64).reshape(-1, 4)
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.prod(np.clip(rb - lt, 0, None), axis=-1)
    area_a = np.prod(np.clip(a[:, 2:] - a[:, :2], 0, None), axis=-1)
    area_b = np.prod(np.clip(b[:, 2:] - b[:, :2], 0, None), axis=-1)
    union = area_a[:, None] + area_b[None, :] - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float = NMS_IOU) -> np.ndarray:
    """Greedy NMS: indices of the kept boxes, best score first. A box is dropped if IoU > threshold with a kept one."""
    boxes = np.asarray(boxes).reshape(-1, 4)
    order = np.argsort(-np.asarray(scores), kind="stable")
    iou = box_iou(boxes, boxes)
    keep: list[int] = []
    for i in order:
        if all(iou[i, j] <= iou_threshold for j in keep):
            keep.append(int(i))
    return np.asarray(keep, dtype=np.int64)


def per_class_nms(
    boxes: np.ndarray, scores: np.ndarray, labels: Sequence[str], iou_threshold: float = NMS_IOU
) -> np.ndarray:
    """NMS applied separately inside each class; returns kept indices sorted by descending score."""
    labels_arr = np.asarray(labels)
    scores = np.asarray(scores)
    keep: list[int] = []
    for name in dict.fromkeys(labels_arr.tolist()):
        idx = np.flatnonzero(labels_arr == name)
        keep.extend(idx[nms(np.asarray(boxes)[idx], scores[idx], iou_threshold)].tolist())
    keep.sort(key=lambda i: -scores[i])
    return np.asarray(keep, dtype=np.int64)


def joint_prompt(things: Sequence[str] = THINGS, anchors: Sequence[str] = ANCHORS) -> tuple[str, list[str]]:
    """Grounding DINO joint prompt ``"cup. mug. ... table. ..."`` (lower case, dot separated) and its class order."""
    classes = [*things, *anchors]
    if len(set(classes)) != len(classes):
        raise ValueError("a class appears twice in things + anchors")
    return ". ".join(classes) + ".", classes


def chunk_things(things: Sequence[str], chunk_size: int) -> list[tuple[str, ...]]:
    """Consecutive chunks of ``chunk_size`` thing classes in vocabulary order (the last one may be shorter)."""
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    return [tuple(things[i : i + chunk_size]) for i in range(0, len(things), chunk_size)]


def chunk_prompts(
    things: Sequence[str], anchors: Sequence[str], chunk_size: int, with_anchors: bool
) -> list[tuple[str, list[str], tuple[str, ...]]]:
    """Per chunk ``(prompt, class order, the chunk's thing classes)``; anchors are appended when ``with_anchors``."""
    out = []
    for chunk in chunk_things(things, chunk_size):
        prompt, classes = joint_prompt(chunk, anchors if with_anchors else ())
        out.append((prompt, classes, chunk))
    return out


def class_char_spans(prompt: str, classes: Sequence[str]) -> list[tuple[int, int]]:
    """Character span ``[start, end)`` of every class name inside a prompt built by :func:`joint_prompt`."""
    spans, pos = [], 0
    for name in classes:
        start = prompt.index(name, pos)
        spans.append((start, start + len(name)))
        pos = start + len(name)
    return spans


def class_scores_from_token_scores(
    token_scores: np.ndarray, token_chars: np.ndarray, spans: Sequence[tuple[int, int]]
) -> np.ndarray:
    """Collapse per-token scores (Q, T) to per-class scores (Q, C): the max over the tokens inside the class span.

    ``token_chars`` is (T, 2): character offsets of each token; special tokens have (0, 0) and are ignored.
    """
    out = np.zeros((token_scores.shape[0], len(spans)), dtype=token_scores.dtype)
    real = token_chars[:, 1] > token_chars[:, 0]
    for c, (start, end) in enumerate(spans):
        inside = real & (token_chars[:, 0] >= start) & (token_chars[:, 1] <= end)
        if inside.any():
            out[:, c] = token_scores[:, inside].max(axis=1)
    return out


def select_detections(
    boxes: np.ndarray,
    class_scores: np.ndarray,
    classes: Sequence[str],
    things: Sequence[str],
    box_threshold: float,
    text_threshold: float,
    iou_threshold: float = NMS_IOU,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """From per-query boxes (Q, 4) and per-class scores (Q, C) to the final thing detections.

    A query is kept when its best class score is >= ``box_threshold``; each of its classes with a score
    >= ``text_threshold`` becomes a candidate (query, class). Then per-class NMS, then anchor candidates are
    discarded (D-2). Returns ``(boxes (N, 4), scores (N,), labels (N,) str)``, best score first.
    """
    q_idx, c_idx = np.nonzero(
        (class_scores.max(axis=1, keepdims=True) >= box_threshold) & (class_scores >= text_threshold)
    )
    cand_boxes = np.asarray(boxes)[q_idx].reshape(-1, 4)
    cand_scores = class_scores[q_idx, c_idx]
    cand_labels = np.asarray(classes, dtype=str)[c_idx]
    keep = per_class_nms(cand_boxes, cand_scores, cand_labels, iou_threshold)
    keep = np.asarray([i for i in keep if cand_labels[i] in set(things)], dtype=np.int64)
    return cand_boxes[keep].astype(np.float32), cand_scores[keep].astype(np.float32), cand_labels[keep]


def merge_chunk_detections(
    boxes: Sequence[np.ndarray],
    scores: Sequence[np.ndarray],
    labels: Sequence[np.ndarray],
    iou_threshold: float = NMS_IOU,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Union of the per-chunk detections, one more per-class NMS over the union, best score first.

    A class belongs to one chunk only, so this changes nothing for the standard chunking; it keeps the result
    well defined (no duplicate boxes of one class) for any chunk list."""
    b = np.concatenate([np.asarray(x, dtype=np.float32).reshape(-1, 4) for x in boxes]) if boxes else np.zeros((0, 4))
    s = np.concatenate([np.asarray(x, dtype=np.float32) for x in scores]) if scores else np.zeros(0)
    lab = np.concatenate([np.asarray(x, dtype=str) for x in labels]) if labels else np.zeros(0, dtype=str)
    keep = per_class_nms(b, s, [str(x) for x in lab], iou_threshold) if len(lab) else np.zeros(0, dtype=np.int64)
    return b[keep].astype(np.float32), s[keep].astype(np.float32), lab[keep]


def empty_detections(frame: int, config: str, prompts: Sequence[str], shape: tuple[int, int]) -> FrameDetections:
    """A frame with no detections."""
    h, w = shape
    return FrameDetections(
        frame=frame,
        config=config,
        prompts=tuple(prompts),
        masks=np.zeros((0, h, w), dtype=bool),
        labels=np.zeros(0, dtype=str),
        scores=np.zeros(0, dtype=np.float32),
        mask_scores=np.zeros(0, dtype=np.float32),
        boxes=np.zeros((0, 4), dtype=np.float32),
    )


# ---------------------------------------------------------------------------------------------------------
# Models (heavy packages are imported inside; not covered by unit tests)
# ---------------------------------------------------------------------------------------------------------


class Sam3Segmenter:
    """Config A: SAM 3 image-level text prompts, one class per call."""

    config = "sam3"

    def __init__(
        self,
        weights: str | Path = "/weights/sam3",
        things: Sequence[str] = THINGS,
        score_threshold: float = LOW_SCORE,
        mask_threshold: float = 0.5,
        device: str = "cuda",
    ):
        import torch  # ty: ignore[import-not-found]
        from transformers import Sam3Model, Sam3Processor  # ty: ignore[import-not-found]

        self.things = tuple(things)
        self.score_threshold = score_threshold
        self.mask_threshold = mask_threshold
        self.device = device
        self.processor = Sam3Processor.from_pretrained(weights, local_files_only=True)
        # The checkpoint is a Sam3VideoModel; Sam3Model loads the image-level part of it.
        self.model, self.loading_info = Sam3Model.from_pretrained(
            weights, dtype=torch.bfloat16, local_files_only=True, output_loading_info=True
        )
        self.model = self.model.to(device).eval()

    def __call__(self, rgb: np.ndarray, frame: int) -> FrameDetections:
        """Segment one RGB uint8 (H, W, 3) frame with every thing prompt."""
        import torch  # ty: ignore[import-not-found]
        from PIL import Image  # ty: ignore[import-not-found]

        h, w = rgb.shape[:2]
        image = Image.fromarray(rgb)
        masks, labels, scores, boxes = [], [], [], []
        with torch.inference_mode():
            vision = None
            for name in self.things:
                inputs = self.processor(images=image, text=name, return_tensors="pt").to(self.device)
                inputs["pixel_values"] = inputs["pixel_values"].to(self.model.dtype)
                if vision is None:  # the image is the same for every prompt: encode it once
                    vision = self.model.get_vision_features(pixel_values=inputs["pixel_values"])
                inputs.pop("pixel_values")
                out = self.model(vision_embeds=vision, **inputs)
                res = self.processor.post_process_instance_segmentation(
                    out, threshold=self.score_threshold, mask_threshold=self.mask_threshold, target_sizes=[(h, w)]
                )[0]
                if len(res["scores"]) == 0:  # an empty result is not resized to the target size
                    continue
                masks.append(res["masks"].bool().cpu().numpy())
                scores.append(res["scores"].float().cpu().numpy())
                boxes.append(res["boxes"].float().cpu().numpy())
                labels += [name] * len(res["scores"])
        if not labels:
            return empty_detections(frame, self.config, self.things, (h, w))
        scores_arr = np.concatenate(scores).astype(np.float32)
        order = np.argsort(-scores_arr, kind="stable")
        return FrameDetections(
            frame=frame,
            config=self.config,
            prompts=self.things,
            masks=np.concatenate(masks)[order],
            labels=np.asarray(labels, dtype=str)[order],
            scores=scores_arr[order],
            mask_scores=scores_arr[order],
            boxes=np.concatenate(boxes)[order].reshape(-1, 4),
        )

    def manifest(self) -> dict[str, Any]:
        """Model settings for the run manifest."""
        return {
            "model": "SAM 3 (transformers Sam3Model, bf16)",
            "score_threshold": self.score_threshold,
            "mask_threshold": self.mask_threshold,
            "unexpected_keys": len(self.loading_info["unexpected_keys"]),
            "missing_keys": sorted(self.loading_info["missing_keys"]),
            "prompts": list(self.things),
        }


class GroundingDinoSam2Segmenter:
    """Config B: Grounding DINO base -> own per-class NMS -> SAM 2.1 box prompts.

    ``chunk_size=None``: one joint prompt (``gdino_sam2``). ``chunk_size=n``: one forward pass per chunk of ``n``
    consecutive thing classes, optionally with the anchors appended to each chunk (``gdino_sam2_c3[a]``)."""

    config = "gdino_sam2"

    def __init__(
        self,
        gdino_weights: str | Path = "/weights/grounding-dino-base",
        sam2_checkpoint: str | Path = "/weights/sam2.1/sam2.1_hiera_large.pt",
        sam2_config: str = "configs/sam2.1/sam2.1_hiera_l.yaml",
        things: Sequence[str] = THINGS,
        anchors: Sequence[str] = ANCHORS,
        box_threshold: float = GDINO_BOX_THRESHOLD,
        text_threshold: float = GDINO_TEXT_THRESHOLD,
        iou_threshold: float = NMS_IOU,
        multimask: bool = False,
        device: str = "cuda",
        chunk_size: int | None = None,
        chunk_anchors: bool = False,
        config: str | None = None,
    ):
        from sam2.build_sam import build_sam2  # ty: ignore[import-not-found]
        from sam2.sam2_image_predictor import SAM2ImagePredictor  # ty: ignore[import-not-found]
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor  # ty: ignore[import-not-found]

        self.things, self.anchors = tuple(things), tuple(anchors)
        self.box_threshold, self.text_threshold, self.iou_threshold = box_threshold, text_threshold, iou_threshold
        self.multimask = multimask
        self.device = device
        self.sam2_checkpoint, self.sam2_config, self.gdino_weights = (
            str(sam2_checkpoint),
            sam2_config,
            str(gdino_weights),
        )
        self.chunk_size, self.chunk_anchors = chunk_size, chunk_anchors
        if config is not None:
            self.config = config
        if chunk_size is None:
            self.prompt, self.classes = joint_prompt(self.things, self.anchors)
            self.prompt_sets = [(self.prompt, self.classes, self.things)]
        else:
            self.prompt = None
            self.prompt_sets = chunk_prompts(self.things, self.anchors, chunk_size, chunk_anchors)
        self.span_sets = [class_char_spans(p, c) for p, c, _ in self.prompt_sets]
        self.processor = AutoProcessor.from_pretrained(gdino_weights, local_files_only=True)
        self.gdino = AutoModelForZeroShotObjectDetection.from_pretrained(gdino_weights, local_files_only=True)
        self.gdino = self.gdino.to(device).eval()
        self.sam2 = SAM2ImagePredictor(build_sam2(sam2_config, str(sam2_checkpoint), device=device))

    def detect(self, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Grounding DINO + NMS: thing boxes (N, 4) xyxy in pixels, scores (N,), labels (N,)."""
        import torch  # ty: ignore[import-not-found]
        from PIL import Image  # ty: ignore[import-not-found]

        h, w = rgb.shape[:2]
        image = Image.fromarray(rgb)
        all_boxes, all_scores, all_labels = [], [], []
        for (prompt, classes, chunk), spans in zip(self.prompt_sets, self.span_sets, strict=True):
            inputs = self.processor(images=image, text=prompt, return_tensors="pt", return_offsets_mapping=True)
            offsets = inputs.pop("offset_mapping")[0].numpy()
            inputs = inputs.to(self.device)
            with torch.inference_mode():
                out = self.gdino(**inputs)
            token_scores = out.logits[0].float().sigmoid().cpu().numpy()[:, : len(offsets)]  # (Q, T); drop padding
            cxcywh = out.pred_boxes[0].float().cpu().numpy()  # normalised
            boxes = np.stack(
                [
                    (cxcywh[:, 0] - cxcywh[:, 2] / 2) * w,
                    (cxcywh[:, 1] - cxcywh[:, 3] / 2) * h,
                    (cxcywh[:, 0] + cxcywh[:, 2] / 2) * w,
                    (cxcywh[:, 1] + cxcywh[:, 3] / 2) * h,
                ],
                axis=1,
            ).clip(0, [w, h, w, h])
            class_scores = class_scores_from_token_scores(token_scores, offsets, spans)
            b, s, lab = select_detections(
                boxes, class_scores, classes, chunk, self.box_threshold, self.text_threshold, self.iou_threshold
            )
            all_boxes.append(b)
            all_scores.append(s)
            all_labels.append(lab)
        return merge_chunk_detections(all_boxes, all_scores, all_labels, self.iou_threshold)

    def __call__(self, rgb: np.ndarray, frame: int) -> FrameDetections:
        """Segment one RGB uint8 (H, W, 3) frame."""
        import torch  # ty: ignore[import-not-found]

        h, w = rgb.shape[:2]
        boxes, scores, labels = self.detect(rgb)
        if len(labels) == 0:
            return empty_detections(frame, self.config, self.things, (h, w))
        masks, mask_scores = [], []
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            self.sam2.set_image(rgb)
            for start in range(0, len(boxes), 16):
                m, s, _ = self.sam2.predict(box=boxes[start : start + 16], multimask_output=self.multimask)
                m, s = np.asarray(m), np.asarray(s)
                if m.ndim == 3:  # a single box drops the batch axis
                    m, s = m[None], s[None]
                m, s = m.reshape(m.shape[0], -1, h, w), s.reshape(s.shape[0], -1)
                best = s.argmax(axis=1)  # the best mask per box (only one candidate unless multimask)
                masks.append(m[np.arange(len(best)), best] > 0)
                mask_scores.append(s[np.arange(len(best)), best])
        return FrameDetections(
            frame=frame,
            config=self.config,
            prompts=self.things,
            masks=np.concatenate(masks).astype(bool),
            labels=labels,
            scores=scores,
            mask_scores=np.concatenate(mask_scores).astype(np.float32),
            boxes=boxes,
        )

    def manifest(self) -> dict[str, Any]:
        """Model settings for the run manifest."""
        return {
            "model": "Grounding DINO base (transformers) + SAM 2.1 hiera large",
            "gdino_weights": self.gdino_weights,
            "sam2_checkpoint": self.sam2_checkpoint,
            "sam2_config": self.sam2_config,
            "box_threshold": self.box_threshold,
            "text_threshold": self.text_threshold,
            "nms_iou": self.iou_threshold,
            "multimask": self.multimask,
            "prompts": list(self.things),
            "anchors_discarded": list(self.anchors),
            **(
                {"joint_prompt": self.prompt}
                if self.chunk_size is None
                else {
                    "chunk_size": self.chunk_size,
                    "anchors_in_chunks": self.chunk_anchors,
                    "chunks": [{"prompt": p, "things": list(c)} for p, _, c in self.prompt_sets],
                }
            ),
        }

    @classmethod
    def for_config(cls, config: str, **kwargs: Any) -> GroundingDinoSam2Segmenter:
        """The segmenter of a config name: ``gdino_sam2`` (joint prompt) or a key of :data:`CHUNKED_CONFIGS`."""
        if config == "gdino_sam2":
            return cls(**kwargs)
        size, anchors = CHUNKED_CONFIGS[config]
        return cls(chunk_size=size, chunk_anchors=anchors, config=config, **kwargs)
