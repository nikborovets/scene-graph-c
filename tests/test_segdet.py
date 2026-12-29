"""Tests of the conversion of stored 2D detections to lifted masks: thresholds, NMS, resize, diagnostics, lifting."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from scene_graph_c import pipeline, segdet
from scene_graph_c.lifting import resize_nearest
from scene_graph_c.segdet import SegDetParams
from scene_graph_c.segment import FrameDetections, save_detections

H, W = 384, 512  # "RGB" size of the test frames: depth resolution (192, 256) is half of it


def frame_of(boxes, labels, scores, frame: int = 10) -> FrameDetections:
    """Detections whose masks are filled rectangles ``(x0, y0, x1, y1)`` in the (384, 512) test image."""
    masks = np.zeros((len(boxes), H, W), dtype=bool)
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        masks[i, y0:y1, x0:x1] = True
    n = len(boxes)
    return FrameDetections(
        frame=frame,
        config="sam3",
        prompts=("cup", "book", "plate"),
        masks=masks,
        labels=np.asarray(labels, dtype=str),
        scores=np.asarray(scores, dtype=np.float32),
        mask_scores=np.asarray(scores, dtype=np.float32),
        boxes=np.asarray(boxes, dtype=np.float32).reshape(n, 4),
    )


def test_defaults_are_the_documented_operating_point() -> None:
    p = SegDetParams()
    assert (p.min_score, p.same_class_nms_iou, p.cross_class_nms_iou, p.min_mask_px) == (0.3, 0.5, 0.7, 20)
    for bad in ({"min_score": 1.2}, {"same_class_nms_iou": 0.0}, {"cross_class_nms_iou": 1.5}, {"min_mask_px": -1}):
        with pytest.raises(ValueError):
            SegDetParams(**bad)  # ty: ignore[invalid-argument-type]


def test_min_score_and_counts() -> None:
    det = frame_of([(0, 0, 100, 100), (200, 0, 300, 100), (0, 200, 100, 300)], ["cup"] * 3, [0.9, 0.3, 0.29])
    raw, counts = segdet.convert_frame(det, SegDetParams(min_score=0.3))
    assert [round(m.score, 2) for m in raw] == [0.9, 0.3]  # the threshold is inclusive
    assert counts.as_dict() == {
        "n_stored": 3, "n_score": 2, "n_min_px": 2, "n_same_class_nms": 2, "n_masks": 2,
        "n_containment_dropped": 0, "n_nested_pairs": 0,
    }  # fmt: skip
    raw, counts = segdet.convert_frame(det, SegDetParams(min_score=0.3), n_stored=40)
    assert counts.n_stored == 40 and counts.n_score == 2


def test_masks_are_at_depth_resolution_via_resize_nearest_and_carry_label_box_and_no_instance() -> None:
    det = frame_of([(10, 20, 110, 80)], ["book"], [0.8])
    (m,) = segdet.convert_frame(det)[0]
    assert m.mask.shape == (192, 256) and m.mask.dtype == bool
    np.testing.assert_array_equal(m.mask, resize_nearest(det.masks[0], (192, 256)))
    assert m.label == "book" and m.instance_id == -1 and np.array_equal(m.box_xyxy, [10, 20, 110, 80])
    assert m.mask.sum() == 50 * 30  # a 100 x 60 rectangle halves in each direction


def test_downsample_matches_resize_nearest_on_random_masks() -> None:
    rng = np.random.default_rng(0)
    masks = rng.random((3, 100, 130)) > 0.5  # not a multiple of the depth size: the index arithmetic must still agree
    out = segdet.downsample_masks(masks)
    for i in range(3):
        np.testing.assert_array_equal(out[i], resize_nearest(masks[i], (192, 256)))
    assert segdet.downsample_masks(masks[:0]).shape == (0, 192, 256)


def test_min_mask_px_drops_small_masks_before_nms() -> None:
    # a 6 x 6 depth-pixel high-score mask sits inside a big low-score one: it must not suppress the big one
    det = frame_of([(100, 100, 112, 112), (90, 90, 130, 130)], ["cup", "cup"], [0.9, 0.5])
    raw, counts = segdet.convert_frame(det, SegDetParams(min_mask_px=50, same_class_nms_iou=0.05))
    assert [round(m.score, 1) for m in raw] == [0.5] and counts.n_min_px == 1
    raw, _ = segdet.convert_frame(det, SegDetParams(min_mask_px=0, same_class_nms_iou=0.05))
    assert [round(m.score, 1) for m in raw] == [0.9]  # without the size rule the small mask wins the NMS


def test_same_class_nms_keeps_the_higher_score_and_spares_other_classes() -> None:
    det = frame_of(
        [(0, 0, 100, 100), (4, 4, 100, 100), (0, 0, 100, 100), (200, 200, 300, 300)],
        ["cup", "cup", "book", "cup"],
        [0.6, 0.9, 0.5, 0.4],
    )
    raw, counts = segdet.convert_frame(det, SegDetParams(same_class_nms_iou=0.5, cross_class_nms_iou=1.0))
    assert sorted((m.label, round(m.score, 1)) for m in raw) == [("book", 0.5), ("cup", 0.4), ("cup", 0.9)]
    assert counts.n_same_class_nms == 3 and counts.n_masks == 3
    # 1.0 disables the NMS: identical masks of one class stay too
    raw, _ = segdet.convert_frame(det, SegDetParams(same_class_nms_iou=1.0, cross_class_nms_iou=1.0))
    assert len(raw) == 4


def test_cross_class_nms_removes_the_lower_score_of_two_classes_on_the_same_pixels() -> None:
    det = frame_of([(0, 0, 100, 100), (0, 0, 100, 100), (200, 0, 300, 100)], ["cup", "book", "plate"], [0.6, 0.8, 0.5])
    raw, counts = segdet.convert_frame(det, SegDetParams(cross_class_nms_iou=0.7))
    assert sorted(m.label for m in raw) == ["book", "plate"] and counts.n_same_class_nms == 3 and counts.n_masks == 2
    raw, _ = segdet.convert_frame(det, SegDetParams(cross_class_nms_iou=1.0))
    assert len(raw) == 3
    # IoU 0.5 of two different classes stays below the 0.7 threshold
    half = frame_of([(0, 0, 100, 100), (0, 0, 100, 50)], ["cup", "book"], [0.9, 0.8])
    assert len(segdet.convert_frame(half, SegDetParams(cross_class_nms_iou=0.7))[0]) == 2
    assert len(segdet.convert_frame(half, SegDetParams(cross_class_nms_iou=0.4))[0]) == 1


def test_nms_ties_are_broken_by_stored_order_and_input_order_is_kept() -> None:
    det = frame_of([(0, 0, 100, 100), (0, 0, 100, 100), (200, 0, 260, 60)], ["cup", "cup", "book"], [0.7, 0.7, 0.9])
    raw, _ = segdet.convert_frame(det)
    assert [m.label for m in raw] == ["cup", "book"]  # the first of the tied cups survives; stored order
    assert np.array_equal(raw[0].box_xyxy, det.boxes[0])


def test_empty_frame() -> None:
    det = frame_of([], [], [])
    raw, counts = segdet.convert_frame(det)
    assert raw == [] and counts.as_dict() == dict.fromkeys(segdet.COUNT_KEYS, 0)


def test_diagnostic_instances_take_the_largest_thing_overlap_only() -> None:
    ids = -np.ones((192, 256), dtype=np.int32)
    ids[0:50, 0:50] = 5  # a table (not a thing)
    ids[10:30, 10:30] = 7  # a cup on it
    ids[10:20, 100:110] = 8  # another thing
    raw = []
    for box in ((0, 0, 50, 50), (95, 5, 115, 25), (150, 150, 190, 190), (8, 8, 12, 12)):
        mask = np.zeros((192, 256), dtype=bool)
        mask[box[1] : box[3], box[0] : box[2]] = True
        raw.append(segdet.RawMask("cup", 0.9, mask, -1, np.zeros(4, np.float32)))
    got = segdet.diagnostic_instances(raw, ids, {7, 8})
    # mask 0: 400 of 2500 pixels on the cup (16 %), the table does not count; mask 1: 100 of 400 on thing 8;
    # mask 2: background; mask 3: 4 of 16 pixels on thing 7 (25 %)
    assert got == [7, 8, -1, 7]
    assert segdet.diagnostic_instances(raw, ids, {8}) == [-1, 8, -1, -1]
    thin = np.zeros((192, 256), dtype=bool)
    thin[0:50, 0:50] = True
    thin_ids = -np.ones((192, 256), dtype=np.int32)
    thin_ids[0:2, 0:2] = 7  # 4 of 2500 pixels: below the minimum share
    assert segdet.diagnostic_instances([dataclasses.replace(raw[0], mask=thin)], thin_ids, {7}) == [-1]


def test_stored_frames_and_manifest(tmp_path: Path) -> None:
    d = tmp_path / "sam3" / "scene"
    d.mkdir(parents=True)
    for f in (30, 0, 10):
        save_detections(d / f"frame_{f:06d}.npz", frame_of([(0, 0, 40, 40)], ["cup"], [0.9], frame=f))
    (d / "frame_000020.npz.tmp").write_bytes(b"x")  # an unfinished write is not a frame
    (d / "manifest.json").write_text('{"complete": false, "frames": [0, 10, 20, 30]}')
    assert segdet.stored_frames(d) == [0, 10, 30]
    assert segdet.seg_frame_dir(tmp_path, "sam3", "scene") == d
    assert segdet.read_seg_manifest(d)["complete"] is False
    assert len(segdet.read_scores(d / "frame_000000.npz")) == 1
    with pytest.raises(FileNotFoundError):
        segdet.read_seg_manifest(tmp_path / "nowhere")


def test_stored_frames_are_lifted_like_oracle_masks_with_diagnostic_ids(tmp_path: Path) -> None:
    """End to end on a flat wall 2 m away: stored npz -> convert -> clean -> lift; ids only as diagnostics."""
    seg = tmp_path / "seg" / "sam3" / "scene"
    seg.mkdir(parents=True)
    # frame 0: one real cup (thing 7), one background detection, one low-score detection; frame 10: cup again
    for f in (0, 10):
        save_detections(
            seg / f"frame_{f:06d}.npz",
            frame_of(
                [(100, 100, 160, 160), (300, 200, 360, 260), (10, 10, 70, 70)],
                ["cup", "book", "cup"],
                [0.9, 0.8, 0.1],
                f,
            ),
        )
    depth = np.full((192, 256), 2.0, dtype=np.float32)
    K = np.array([[200.0, 0, 128], [0, 200.0, 96], [0, 0, 1]])
    pose = np.eye(4)
    ids = -np.ones((192, 256), dtype=np.int32)
    ids[50:80, 50:80] = 7  # the cup of the first rectangle: depth pixels x 50..80, y 50..80
    config = pipeline.PipelineConfig(benchmark=pipeline.BenchmarkSettings(size_edges=(0.001, 0.005)), segmenter="sam3")
    watch = pipeline.Stopwatch()
    dets, mask_instances, stats = pipeline.compute_stored_detections(
        [0, 10], seg, {0: ids}, {7: "cup"}, {0: depth, 10: depth}, K, {0: pose, 10: pose}, config, watch
    )
    assert sorted((d.frame, d.label) for d in dets) == [(0, "book"), (0, "cup"), (10, "book"), (10, "cup")]
    cups = {d.frame: d for d in dets if d.label == "cup"}
    assert cups[0].instance_id == 7 and cups[10].instance_id == -1  # frame 10 has no id map: no diagnostics
    assert next(d for d in dets if d.label == "book").instance_id == -1
    assert mask_instances == {0: frozenset({7}), 10: frozenset()}
    assert np.allclose(cups[0].points[:, 2], 2.0, atol=1e-5)  # lifted with the depth map, world == camera frame here
    assert stats["counts_total"] == {
        "n_stored": 6, "n_score": 4, "n_min_px": 4, "n_same_class_nms": 4, "n_masks": 4,
        "n_containment_dropped": 0, "n_nested_pairs": 0,
    }  # fmt: skip
    assert stats["n_frames_without_id_map"] == 1 and stats["lifted_per_class"] == {"book": 2, "cup": 2}
    assert {"segdet_load_convert", "lift"} <= set(watch.seconds)


# ---------------------------------------------------------------- containment (nested same-class masks)

STACK = (0, 0, 200, 120)  # a book-stack mask (depth pixels 100 x 60) ...
BOOK_A, BOOK_B = (0, 0, 100, 120), (100, 0, 200, 120)  # ... and two single-book masks inside it (IoU 0.5 with it)


def stack_frame(scores, labels=("book", "book", "book")):
    return frame_of([STACK, BOOK_A, BOOK_B], list(labels), list(scores))


def kept_boxes(det, **kw):
    raw, counts = segdet.convert_frame(det, SegDetParams(min_score=0.0, **kw))
    return sorted(tuple(int(v) for v in m.box_xyxy) for m in raw), counts


def test_containment_params_defaults_and_validation() -> None:
    p = SegDetParams()
    assert (p.containment_keep, p.containment_frac) == ("off", 0.8)
    for bad in ({"containment_keep": "smaller"}, {"containment_frac": 0.0}, {"containment_frac": 1.2}):
        with pytest.raises(ValueError):
            SegDetParams(**bad)  # ty: ignore[invalid-argument-type]
    assert segdet.CONTAINMENT_KEEP == ("off", "larger", "higher_score")


def test_containment_off_keeps_nested_masks_and_counts_the_pairs() -> None:
    boxes, counts = kept_boxes(stack_frame([0.9, 0.8, 0.7]))
    assert boxes == sorted([STACK, BOOK_A, BOOK_B])  # the IoU NMS (0.5 vs 0.5) does not see the nesting
    assert counts.n_masks == 3 and counts.n_containment_dropped == 0
    assert counts.n_nested_pairs == 2  # stack-book A, stack-book B; the two books do not overlap


def test_containment_larger_keeps_the_stack_and_drops_the_books_inside() -> None:
    boxes, counts = kept_boxes(stack_frame([0.5, 0.9, 0.8]), containment_keep="larger")
    assert boxes == [STACK]  # whatever the scores: the single books are gone
    assert counts.n_containment_dropped == 2 and counts.n_masks == 1 and counts.n_nested_pairs == 0


def test_containment_higher_score_follows_the_scores() -> None:
    assert kept_boxes(stack_frame([0.9, 0.8, 0.7]), containment_keep="higher_score")[0] == [STACK]  # stack wins
    boxes, counts = kept_boxes(stack_frame([0.5, 0.9, 0.8]), containment_keep="higher_score")
    assert boxes == sorted([BOOK_A, BOOK_B]) and counts.n_containment_dropped == 1  # both books beat the stack
    # a stack between its books: the better book removes it, the worse book then survives
    boxes, _ = kept_boxes(stack_frame([0.75, 0.9, 0.6]), containment_keep="higher_score")
    assert boxes == sorted([BOOK_A, BOOK_B])
    boxes, _ = kept_boxes(stack_frame([0.7, 0.9, 0.95]), containment_keep="higher_score")
    assert boxes == sorted([BOOK_A, BOOK_B])


def test_containment_only_touches_the_same_class_and_respects_the_fraction() -> None:
    boxes, counts = kept_boxes(stack_frame([0.9, 0.8, 0.7], ["book", "cup", "plate"]), containment_keep="larger")
    assert len(boxes) == 3 and counts.n_nested_pairs == 0  # different classes are never nested
    # the fraction decides; the IoU NMS is switched off to isolate it (IoU of these pairs is above 0.5)
    off = {"same_class_nms_iou": 1.0, "containment_keep": "larger"}
    side = frame_of([(0, 0, 200, 100), (140, 0, 340, 100)], ["book", "book"], [0.9, 0.8])  # 20 of 100 px shared: 0.2
    assert len(kept_boxes(side, **off)[0]) == 2
    inside = frame_of([(0, 0, 200, 100), (60, 0, 120, 100)], ["book", "book"], [0.9, 0.8])  # fully inside: 1.0
    assert len(kept_boxes(inside, **off, containment_frac=1.0)[0]) == 1
    edge = frame_of([(0, 0, 200, 100), (40, 0, 240, 100)], ["book", "book"], [0.9, 0.8])  # 80 of 100 px: 0.8
    assert len(kept_boxes(edge, **off)[0]) == 1  # exactly the fraction counts (>=)
    assert len(kept_boxes(edge, **off, containment_frac=0.85)[0]) == 2


def test_containment_filter_is_greedy_and_a_dropped_mask_suppresses_nothing() -> None:
    def rect(x0, x1):
        m = np.zeros((1, 20, 40), dtype=bool)
        m[0, :, x0:x1] = True
        return m

    # A (0-30) ⊃ B (10-30); C (0-12) is nested in A? 12 of 12 px: yes. B vs C: overlap 2 of 12 px: no.
    masks = np.concatenate([rect(0, 30), rect(10, 30), rect(0, 12)])
    labels, scores = np.array(["x"] * 3), np.array([0.9, 0.8, 0.7])
    assert segdet.containment_filter(masks, scores, labels, 0.8, "larger").tolist() == [0]
    # higher_score, B best: B removes A; C is nested in A only, A is gone, so C survives
    out = segdet.containment_filter(masks, np.array([0.5, 0.9, 0.7]), labels, 0.8, "higher_score")
    assert out.tolist() == [1, 2]
    assert segdet.containment_filter(masks, scores, labels, 0.8, "off").tolist() == [0, 1, 2]
    assert segdet.containment_filter(masks[:0], scores[:0], labels[:0], 0.8, "larger").tolist() == []
    with pytest.raises(ValueError):
        segdet.containment_filter(masks, scores, labels, 0.8, "smaller")


def test_containment_runs_after_both_nms_steps() -> None:
    # two near-identical books (IoU 0.9) and a stack: the IoU NMS removes the duplicate first, the step the rest
    det = frame_of([STACK, BOOK_A, (2, 0, 100, 120)], ["book"] * 3, [0.5, 0.9, 0.8])
    raw, counts = segdet.convert_frame(det, SegDetParams(min_score=0.0, containment_keep="larger"))
    assert counts.n_same_class_nms == 2 and counts.n_containment_dropped == 1 and len(raw) == 1


def test_mug_label_is_scored_as_cup_before_the_nms() -> None:
    # one object segmented twice, as "mug" (higher score) and as "cup": a same-class duplicate, not a cross-class pair
    det = frame_of([(0, 0, 100, 100), (4, 4, 100, 100), (200, 200, 300, 300)], ["mug", "cup", "book"], [0.8, 0.6, 0.7])
    params = SegDetParams(same_class_nms_iou=0.5, cross_class_nms_iou=1.0)  # cross-class NMS off: only same-class acts
    raw, counts = segdet.convert_frame(det, params)
    assert sorted((m.label, round(m.score, 1)) for m in raw) == [("book", 0.7), ("cup", 0.8)]
    assert counts.n_same_class_nms == 2  # removed by the same-class step
    raw, counts = segdet.convert_frame(det, dataclasses.replace(params, class_merges=()))  # old behaviour
    assert sorted((m.label, round(m.score, 1)) for m in raw) == [("book", 0.7), ("cup", 0.6), ("mug", 0.8)]
    assert counts.n_same_class_nms == 3


def test_cup_and_mug_masks_are_same_class_for_containment() -> None:
    det = frame_of([(0, 0, 100, 100), (10, 10, 50, 50)], ["mug", "cup"], [0.9, 0.8])
    params = SegDetParams(same_class_nms_iou=1.0, cross_class_nms_iou=1.0, containment_keep="larger")
    raw, counts = segdet.convert_frame(det, params)
    assert [(m.label, round(m.score, 1)) for m in raw] == [("cup", 0.9)] and counts.n_containment_dropped == 1
    raw, _ = segdet.convert_frame(det, dataclasses.replace(params, class_merges=()))
    assert len(raw) == 2  # unmerged they are two classes: nothing is nested


def test_class_merge_touches_no_other_class() -> None:
    labels = ["book", "plate", "mug", "cup", "mugs", "Mug"]
    out = segdet.merge_labels(np.asarray(labels), (("mug", "cup"),))
    assert out.tolist() == ["book", "plate", "cup", "cup", "mugs", "cup"]  # normalised lookup, exact match only
    assert segdet.merge_labels(np.asarray(labels), ()).tolist() == labels
    assert segdet.merge_labels(np.asarray([], dtype=str), (("mug", "cup"),)).shape == (0,)
    det = frame_of([(0, 0, 100, 100), (200, 0, 300, 100)], ["book", "plate"], [0.9, 0.8])
    raw, _ = segdet.convert_frame(det)
    assert sorted(m.label for m in raw) == ["book", "plate"]


def test_class_merges_default_to_the_vocabulary_file_and_enter_the_config_hash() -> None:
    assert SegDetParams().class_merges == (("mug", "cup"),)
    assert SegDetParams(class_merges={"mug": "cup"}) == SegDetParams()  # ty: ignore[invalid-argument-type]  # a dict is normalised to sorted pairs
    assert SegDetParams(class_merges=[["mug", "cup"]]) == SegDetParams()  # ty: ignore[invalid-argument-type]  # a JSON round trip gives lists
    bench = pipeline.BenchmarkSettings(size_edges=(0.001, 0.01), fraction=0.5, seeds=(0,), taus=(0.25,))
    merged = pipeline.PipelineConfig(benchmark=bench, segmenter="sam3")
    plain = dataclasses.replace(merged, segdet=SegDetParams(class_merges=()))
    assert pipeline.config_hash(merged) != pipeline.config_hash(plain)
    assert pipeline.detection_key(merged) != pipeline.detection_key(plain)
    assert pipeline.config_from_dict(pipeline.config_to_dict(merged)) == merged
    oracle = pipeline.PipelineConfig(benchmark=bench)
    assert "segdet" not in pipeline.config_to_dict(oracle)  # oracle run ids do not change


def test_source_index_points_into_the_input_arrays_after_every_filter() -> None:
    # 0: low score; 1: kept; 2: same-class duplicate of 1 with a lower score (NMS); 3: tiny mask; 4: kept
    det = frame_of(
        [(0, 0, 100, 100), (200, 0, 300, 100), (200, 0, 300, 100), (0, 200, 1, 201), (300, 200, 400, 300)],
        ["cup", "book", "book", "cup", "plate"],
        [0.1, 0.9, 0.8, 0.9, 0.7],
    )
    raw, _ = segdet.convert_frame(det, SegDetParams(min_score=0.3))
    assert [(m.label, m.source_index) for m in raw] == [("book", 1), ("plate", 4)]
