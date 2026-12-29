"""Stored 2D detections of a real segmenter -> ``RawMask`` list for lifting (pipeline stages [2]-[3], D-6).

The segmenters (``segment.py``: ``sam3`` and ``gdino_sam2``) store every instance above a low score per frame. This
module turns one stored frame into the masks that are lifted exactly like oracle masks (``detections.lift_masks``):

1. ``min_score``: keep detections with ``scores >= min_score``;
2. resize every mask to depth resolution with ``lifting.resize_nearest`` (D-20), as the oracle masks are made;
3. drop masks smaller than ``min_mask_px`` depth pixels (before the NMS, so a tiny high-score mask cannot suppress a
   usable one);
   Class merges (``SegDetParams.class_merges``, from ``configs/vocabulary.json``, ``mug`` -> ``cup``) are applied to the
   stored labels right after step 1, so that every later step sees the scored class: a cup mask and a mug mask of one
   object are same-class duplicates (steps 4 and 6), not cross-class. The stored files keep the raw labels;
4. per-frame mask NMS inside a class: mask IoU at depth resolution above ``same_class_nms_iou`` removes the lower score;
5. cross-class mask NMS over the survivors: IoU above ``cross_class_nms_iou`` removes the lower score (the same pixels
   are not two classes). ``1.0`` disables either NMS (an IoU never exceeds 1);
6. same-class containment step (``containment_keep``, default ``off``): see below.

Containment (verifier finding on cc5237fd77: SAM 3 returns many same-frame same-class nested mask pairs, mostly books;
at containment 0.8 after both NMS steps 35,412 pairs at score >= 0.05, 2,438 at 0.3, 141 at 0.5, 1 at 0.7; IoU NMS
cannot catch them because the IoU of a small mask inside a big one is low, and
fusion then turns the part into a permanent duplicate object: frame exclusivity puts it into its own track and the
co-visibility guard forbids merging it back). Two same-class masks A, B of one frame are *nested* when
``|A and B| / min(|A|, |B|) >= containment_frac`` (default 0.8) at depth resolution, i.e. at least that share of the
smaller mask lies inside the larger one. The step runs on the survivors of both NMS steps, greedily in a priority
order; a mask is dropped when it is nested with an already kept mask (a dropped mask suppresses nothing):

* ``off``: nothing happens (default; existing runs are unchanged).
* ``larger``: priority = larger area first (score breaks ties). The big mask is kept and every mask nested in it is
  dropped. A book-stack mask that contains single-book masks therefore stays and the single books inside it are lost
  (the stack is one object, individual books can only be found in frames where no stack mask covers them). A mask of a
  whole book plus a smaller part-of-book mask keeps the whole book.
* ``higher_score``: priority = higher score first (stored order breaks ties). Of each nested pair the lower-scored
  mask goes, whatever its size. A stack mask scored above its books removes the books; below them, the books remove
  the stack mask (and a stack scored between its books removes only the lower-scored ones: the result is
  order-dependent by design). A whole-book mask with a part-mask scored higher keeps the part.

Afterwards no two kept masks of a class are nested. ``FrameCounts.n_nested_pairs`` counts the nested pairs among
the masks handed to lifting.

Ties in the score are broken by the stored order (stable). ``RawMask.instance_id`` is -1: a real segmenter knows no GT.
``diagnostic_instances`` attaches the GT instance of the largest pixel overlap with a rendered id map, for diagnostics
only (FP origin, TP purity, recall decomposition); fusion, association and relation never read it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from scene_graph_c.classes import load_class_merges, normalise_label
from scene_graph_c.detections import RawMask
from scene_graph_c.scannetpp import DEPTH_SIZE
from scene_graph_c.segment import CONFIGS, FrameDetections, frame_file

SEGMENTERS = CONFIGS  # the real segmenters: "sam3", "gdino_sam2"
DIAG_MIN_SHARE = 0.1  # a mask is attributed to a GT instance only if the best overlap covers this share of the mask
CONTAINMENT_KEEP = ("off", "larger", "higher_score")
COUNT_KEYS = (
    "n_stored", "n_score", "n_min_px", "n_same_class_nms", "n_masks", "n_containment_dropped", "n_nested_pairs"
)  # fmt: skip


@dataclass(frozen=True)
class SegDetParams:
    """Operating point of the stored detections (a detection setting: part of the run hash and the detection key)."""

    min_score: float = 0.3
    same_class_nms_iou: float = 0.5
    cross_class_nms_iou: float = 0.7
    min_mask_px: int = 20  # at depth resolution (192 x 256)
    containment_keep: str = "off"  # same-class nested masks: "off" | "larger" | "higher_score" (module docstring)
    containment_frac: float = 0.8  # share of the smaller mask inside the larger one that makes a pair nested
    # (source label, scored class) pairs applied to the stored labels before the NMS; default: ``class_merges`` of the
    # vocabulary file. Part of the run hash and the detection key (the merge changes the detections). () = no merge.
    class_merges: tuple[tuple[str, str], ...] = field(
        default_factory=lambda: tuple(sorted(load_class_merges().items()))
    )

    def __post_init__(self) -> None:
        merges = self.class_merges.items() if isinstance(self.class_merges, dict) else self.class_merges
        object.__setattr__(self, "class_merges", tuple(sorted((str(a), str(b)) for a, b in merges)))
        if not 0 <= self.min_score <= 1:
            raise ValueError(f"min_score must be in [0, 1], got {self.min_score}")
        for name in ("same_class_nms_iou", "cross_class_nms_iou"):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in (0, 1] (1.0 disables it), got {getattr(self, name)}")
        if self.min_mask_px < 0:
            raise ValueError(f"min_mask_px must be >= 0, got {self.min_mask_px}")
        if self.containment_keep not in CONTAINMENT_KEEP:
            raise ValueError(f"containment_keep must be one of {CONTAINMENT_KEEP}, got {self.containment_keep!r}")
        if not 0 < self.containment_frac <= 1:
            raise ValueError(f"containment_frac must be in (0, 1], got {self.containment_frac}")


@dataclass(frozen=True)
class FrameCounts:
    """Detections of one frame after each step (``n_masks`` is the number of masks handed to lifting)."""

    n_stored: int
    n_score: int
    n_min_px: int
    n_same_class_nms: int
    n_masks: int
    n_containment_dropped: int = 0  # masks removed by the containment step
    n_nested_pairs: int = 0  # same-class nested pairs among the n_masks masks handed to lifting (containment_frac)

    def as_dict(self) -> dict[str, int]:
        return {k: getattr(self, k) for k in COUNT_KEYS}


def seg_frame_dir(seg_root: str | Path, segmenter: str, scene: str) -> Path:
    """``<seg_root>/<segmenter>/<scene>``: where ``scripts/run_segmentation.py`` stores the frames."""
    return Path(seg_root) / segmenter / scene


def read_seg_manifest(seg_dir: str | Path) -> dict:
    """``manifest.json`` of a segmentation directory (``complete``, ``frames``, ...); FileNotFoundError if missing."""
    path = Path(seg_dir) / "manifest.json"
    if not path.exists():
        raise FileNotFoundError(f"segmentation manifest missing: {path}")
    return json.loads(path.read_text())


def stored_frames(seg_dir: str | Path) -> list[int]:
    """Frame indices that have a stored ``frame_<index:06d>.npz`` in ``seg_dir`` (temporary files excluded), sorted."""
    frames = []
    for p in Path(seg_dir).glob("frame_*.npz"):
        digits = p.stem.removeprefix("frame_")
        if digits.isdigit() and p == frame_file(seg_dir, int(digits)):
            frames.append(int(digits))
    return sorted(frames)


def read_scores(path: str | Path) -> np.ndarray:
    """The ``scores`` of one stored frame without decoding any mask."""
    with np.load(path, allow_pickle=False) as z:
        return np.asarray(z["scores"])


def downsample_masks(masks: np.ndarray, shape: tuple[int, int] | None = None) -> np.ndarray:
    """(N, H, W) bool masks at RGB resolution -> (N, h, w) at depth resolution with ``resize_nearest`` (D-20).

    ``shape`` is (height, width), by default the iPhone depth size. Every output pixel copies the pixel under its
    centre.
    """
    h, w = shape if shape is not None else (DEPTH_SIZE[1], DEPTH_SIZE[0])
    if len(masks) == 0:
        return np.zeros((0, h, w), dtype=bool)
    rows, cols = _nearest_index(masks.shape[1], h), _nearest_index(masks.shape[2], w)
    return masks[:, rows[:, None], cols[None, :]]


def _nearest_index(src: int, dst: int) -> np.ndarray:
    return np.floor((np.arange(dst) + 0.5) * src / dst).astype(int)  # the index arithmetic of lifting.resize_nearest


def mask_iou_matrix(masks: np.ndarray) -> np.ndarray:
    """Pairwise IoU (N, N) of (N, h, w) bool masks (0 where the union is empty)."""
    flat = masks.reshape(len(masks), masks.shape[1] * masks.shape[2]).astype(np.float32)
    inter = flat @ flat.T
    area = flat.sum(axis=1)
    union = area[:, None] + area[None, :] - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)


def mask_nms(
    masks: np.ndarray, scores: np.ndarray, labels: np.ndarray, same_class_iou: float, cross_class_iou: float
) -> tuple[np.ndarray, np.ndarray]:
    """Indices (increasing) kept by the same-class NMS, then of those kept by the cross-class NMS (module docstring)."""
    n = len(masks)
    if n == 0:
        empty = np.zeros(0, dtype=int)
        return empty, empty
    iou = mask_iou_matrix(masks)
    order = np.argsort(-np.asarray(scores, dtype=float), kind="stable")
    same = np.asarray(labels)[:, None] == np.asarray(labels)[None, :]

    def greedy(candidates: np.ndarray, threshold: float, only_same_class: bool) -> list[int]:
        kept: list[int] = []
        for i in candidates:
            conflict = iou[i, kept] > threshold
            if only_same_class:
                conflict &= same[i, kept]
            if not conflict.any():
                kept.append(int(i))
        return kept

    after_same = greedy(order, same_class_iou, True)
    after_cross = greedy(np.asarray(after_same, dtype=int), cross_class_iou, False)
    return np.array(sorted(after_same), dtype=int), np.array(sorted(after_cross), dtype=int)


def containment_matrix(masks: np.ndarray) -> np.ndarray:
    """Pairwise ``|A and B| / min(|A|, |B|)`` (N, N) of (N, h, w) bool masks (0 on the diagonal and for empty masks)."""
    n = len(masks)
    if n == 0:
        return np.zeros((0, 0))
    flat = masks.reshape(n, -1).astype(np.float32)
    inter = (flat @ flat.T).astype(np.float64)
    area = flat.sum(axis=1).astype(np.float64)
    smaller = np.minimum(area[:, None], area[None, :])
    out = np.divide(inter, smaller, out=np.zeros_like(inter), where=smaller > 0)
    np.fill_diagonal(out, 0.0)
    return out


def nested_pairs(masks: np.ndarray, labels: np.ndarray, frac: float) -> np.ndarray:
    """(M, 2) index pairs i < j of same-class masks with ``|A and B| / min(|A|, |B|) >= frac`` (module docstring)."""
    if len(masks) < 2:
        return np.zeros((0, 2), dtype=int)
    lab = np.asarray(labels)
    rel = (containment_matrix(masks) >= frac) & (lab[:, None] == lab[None, :])
    return np.argwhere(np.triu(rel, k=1))


def containment_filter(masks: np.ndarray, scores: np.ndarray, labels: np.ndarray, frac: float, keep: str) -> np.ndarray:
    """Indices (increasing) kept by the same-class containment step ``keep`` (``off`` / ``larger`` / ``higher_score``).

    Greedy in the priority order of ``keep`` (module docstring): a mask is dropped when it is nested (``frac``) with a
    mask kept before it.
    """
    n = len(masks)
    if keep not in CONTAINMENT_KEEP:
        raise ValueError(f"containment_keep must be one of {CONTAINMENT_KEEP}, got {keep!r}")
    if keep == "off" or n < 2:
        return np.arange(n)
    score = np.asarray(scores, dtype=float)
    if keep == "larger":
        area = masks.reshape(n, -1).sum(axis=1)
        order = np.lexsort((np.arange(n), -score, -area))  # area desc, then score desc, then stored order
    else:
        order = np.argsort(-score, kind="stable")
    lab = np.asarray(labels)
    rel = (containment_matrix(masks) >= frac) & (lab[:, None] == lab[None, :])
    kept: list[int] = []
    for i in order:
        if not rel[i, kept].any():
            kept.append(int(i))
    return np.array(sorted(kept), dtype=int)


def merge_labels(labels: np.ndarray, class_merges: tuple[tuple[str, str], ...] | dict[str, str]) -> np.ndarray:
    """Labels with every label that is a source of ``class_merges`` replaced by its target (others unchanged)."""
    merges = {normalise_label(k): v for k, v in dict(class_merges).items()}
    if not merges or len(labels) == 0:
        return np.asarray(labels)
    return np.array([merges.get(normalise_label(str(x)), str(x)) for x in labels])


def convert_frame(
    det: FrameDetections, params: SegDetParams = SegDetParams(), n_stored: int | None = None
) -> tuple[list[RawMask], FrameCounts]:
    """Stored detections of one frame -> masks at depth resolution for ``lift_masks`` and the counts per step.

    ``det`` may be loaded with ``segment.load_detections(path, min_score=...)``; ``n_stored`` is then the number of
    detections in the file (``len(read_scores(path))``), by default ``len(det.scores)``. Masks come in stored order;
    each carries in ``source_index`` its index into the arrays of ``det``.
    """
    stored = len(det.scores) if n_stored is None else n_stored
    keep = np.flatnonzero(np.asarray(det.scores) >= params.min_score)
    masks = downsample_masks(det.masks[keep])
    scores, labels, boxes = np.asarray(det.scores)[keep], np.asarray(det.labels)[keep], np.asarray(det.boxes)[keep]
    labels = merge_labels(labels, params.class_merges)
    big = np.flatnonzero(masks.sum(axis=(1, 2)) >= max(params.min_mask_px, 1))
    masks, scores, labels, boxes = masks[big], scores[big], labels[big], boxes[big]
    index = keep[big]
    after_same, after_cross = mask_nms(masks, scores, labels, params.same_class_nms_iou, params.cross_class_nms_iou)
    masks, scores, labels, boxes = masks[after_cross], scores[after_cross], labels[after_cross], boxes[after_cross]
    index = index[after_cross]
    final = containment_filter(masks, scores, labels, params.containment_frac, params.containment_keep)
    dropped = len(masks) - len(final)
    masks, scores, labels, boxes = masks[final], scores[final], labels[final], boxes[final]
    index = index[final]
    n_nested = len(nested_pairs(masks, labels, params.containment_frac))
    raw = [
        RawMask(str(labels[i]), float(scores[i]), masks[i], -1, np.asarray(boxes[i], dtype=np.float32), int(index[i]))
        for i in range(len(masks))
    ]
    return raw, FrameCounts(stored, len(keep), len(big), len(after_same), len(raw), dropped, n_nested)


def diagnostic_instances(
    masks: list[RawMask], ids_depthres: np.ndarray, thing_ids: set[int] | frozenset[int] | dict[int, str]
) -> list[int]:
    """For each mask the GT thing instance with the largest pixel overlap in the id map, or -1.

    ``ids_depthres`` (h, w) int is the rendered GT id map of the frame (-1 = none), ``thing_ids`` the instance ids of
    the small things. A mask whose best thing overlap is below ``DIAG_MIN_SHARE`` of its pixels, or that overlaps no
    thing, gets -1 (background, furniture or a fixture). DIAGNOSTICS ONLY: never an input of fusion, association or
    relation.
    """
    out: list[int] = []
    allowed = set(thing_ids)
    for m in masks:
        ids = ids_depthres[m.mask]
        ids = ids[ids >= 0]
        best, share = -1, 0.0
        if len(ids):
            values, counts = np.unique(ids, return_counts=True)
            for v, c in sorted(zip(values.tolist(), counts.tolist(), strict=True), key=lambda t: (-t[1], t[0])):
                if v in allowed:
                    best, share = v, c / int(m.mask.sum())
                    break
        out.append(best if share >= DIAG_MIN_SHARE else -1)
    return out
