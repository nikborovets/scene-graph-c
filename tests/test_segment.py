from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c.segment import (
    ANCHORS,
    CHUNKED_CONFIGS,
    CONFIGS,
    THINGS,
    FrameDetections,
    box_iou,
    chunk_prompts,
    chunk_things,
    class_char_spans,
    class_scores_from_token_scores,
    empty_detections,
    frame_file,
    joint_prompt,
    load_detections,
    merge_chunk_detections,
    nms,
    per_class_nms,
    save_detections,
    select_detections,
)


def make_detections(n: int = 2, shape: tuple[int, int] = (6, 8)) -> FrameDetections:
    masks = np.zeros((n, *shape), dtype=bool)
    for i in range(n):
        masks[i, i : i + 2, 1:4] = True
    return FrameDetections(
        frame=30,
        config="sam3",
        prompts=("cup", "remote control"),
        masks=masks,
        labels=np.asarray(["cup", "remote control"][:n], dtype=str),
        scores=np.asarray([0.9, 0.4][:n], dtype=np.float32),
        mask_scores=np.asarray([0.9, 0.4][:n], dtype=np.float32),
        boxes=np.asarray([[1, 0, 4, 2], [1, 1, 4, 3]][:n], dtype=np.float32),
    )


def test_roundtrip_preserves_everything(tmp_path):
    det = make_detections()
    path = frame_file(tmp_path, det.frame)
    assert path.name == "frame_000030.npz"
    save_detections(path, det)
    back = load_detections(path)
    assert back.frame == 30 and back.config == "sam3" and back.prompts == det.prompts
    assert back.masks.dtype == bool and back.masks.shape == det.masks.shape
    np.testing.assert_array_equal(back.masks, det.masks)
    np.testing.assert_array_equal(back.labels, det.labels)
    np.testing.assert_allclose(back.scores, det.scores)
    np.testing.assert_allclose(back.boxes, det.boxes)


def test_roundtrip_of_an_empty_frame(tmp_path):
    det = empty_detections(7, "gdino_sam2", THINGS, (6, 8))
    save_detections(tmp_path / "e.npz", det)
    back = load_detections(tmp_path / "e.npz")
    assert len(back) == 0 and back.masks.shape == (0, 6, 8) and back.boxes.shape == (0, 4)


def test_roundtrip_of_random_masks_with_an_empty_one_and_a_score_filter(tmp_path):
    rng = np.random.default_rng(3)
    det = make_detections()
    det.masks = rng.random((2, 37, 53)) < 0.3
    det.masks[1] = False  # an empty mask survives the crop encoding
    save_detections(tmp_path / "r.npz", det)
    back = load_detections(tmp_path / "r.npz")
    np.testing.assert_array_equal(back.masks, det.masks)
    high = load_detections(tmp_path / "r.npz", min_score=0.5)
    assert list(high.labels) == ["cup"] and high.masks.shape == (1, 37, 53)
    np.testing.assert_array_equal(high.masks[0], det.masks[0])


def test_format_version_1_files_are_still_read(tmp_path):
    det = make_detections()
    np.savez_compressed(
        tmp_path / "v1.npz",
        masks=det.masks,
        labels=det.labels,
        scores=det.scores,
        mask_scores=det.mask_scores,
        boxes=det.boxes,
        frame=np.int64(det.frame),
        config=np.str_(det.config),
        prompts=np.asarray(det.prompts, dtype=str),
        format_version=np.int64(1),
    )
    back = load_detections(tmp_path / "v1.npz", min_score=0.5)
    assert len(back) == 1
    np.testing.assert_array_equal(back.masks[0], det.masks[0])


def test_save_rejects_inconsistent_lengths(tmp_path):
    det = make_detections()
    det.scores = det.scores[:1]
    with pytest.raises(ValueError):
        save_detections(tmp_path / "bad.npz", det)


def test_box_iou_known_values():
    a = np.array([[0, 0, 2, 2]], dtype=float)
    b = np.array([[0, 0, 2, 2], [1, 0, 3, 2], [5, 5, 6, 6], [1, 1, 1, 1]], dtype=float)
    np.testing.assert_allclose(box_iou(a, b), [[1.0, 1 / 3, 0.0, 0.0]])


def test_nms_suppresses_overlaps_and_keeps_best_first():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 10, 10], [20, 20, 30, 30]], dtype=float)
    scores = np.array([0.5, 0.9, 0.3])
    assert nms(boxes, scores, 0.5).tolist() == [1, 2]


def test_nms_threshold_is_inclusive_of_equal_iou():
    boxes = np.array([[0, 0, 2, 2], [1, 0, 3, 2]], dtype=float)  # IoU 1/3
    assert nms(boxes, np.array([0.9, 0.8]), 1 / 3 + 1e-9).tolist() == [0, 1]
    assert nms(boxes, np.array([0.9, 0.8]), 0.3).tolist() == [0]


def test_per_class_nms_does_not_suppress_across_classes():
    boxes = np.array([[0, 0, 10, 10], [0, 0, 10, 10], [0, 0, 10, 10]], dtype=float)
    labels = ["cup", "mug", "cup"]
    keep = per_class_nms(boxes, np.array([0.9, 0.8, 0.7]), labels, 0.5)
    assert keep.tolist() == [0, 1]


def test_joint_prompt_and_spans():
    prompt, classes = joint_prompt(["cup", "remote control"], ["table"])
    assert prompt == "cup. remote control. table." and classes == ["cup", "remote control", "table"]
    spans = class_char_spans(prompt, classes)
    assert [prompt[a:b] for a, b in spans] == classes


def test_joint_prompt_rejects_duplicates():
    with pytest.raises(ValueError):
        joint_prompt(["table"], ["table"])


def test_default_vocabulary_is_disjoint():
    assert not set(THINGS) & set(ANCHORS)


def test_class_scores_take_the_max_over_the_class_tokens():
    # prompt "cup. remote control." -> tokens: [CLS] cup . remote control . [SEP]
    prompt = "cup. remote control."
    chars = np.array([[0, 0], [0, 3], [3, 4], [5, 11], [12, 19], [19, 20], [0, 0]])
    spans = class_char_spans(prompt, ["cup", "remote control"])
    scores = np.array([[0.9, 0.8, 0.9, 0.1, 0.3, 0.9, 0.9], [0.0, 0.0, 0.0, 0.7, 0.2, 0.0, 0.0]])
    out = class_scores_from_token_scores(scores, chars, spans)
    np.testing.assert_allclose(out, [[0.8, 0.3], [0.0, 0.7]])  # [CLS], '.' and [SEP] never count


def test_select_detections_discards_anchors_and_applies_nms():
    classes = ["cup", "table"]
    boxes = np.array([[0, 0, 10, 10], [1, 1, 10, 10], [0, 0, 50, 50], [60, 60, 70, 70]], dtype=float)
    class_scores = np.array([[0.6, 0.0], [0.9, 0.0], [0.0, 0.8], [0.15, 0.0]])
    b, s, labels = select_detections(boxes, class_scores, classes, ["cup"], 0.2, 0.2, 0.5)
    assert labels.tolist() == ["cup"] and s.tolist() == pytest.approx([0.9])
    np.testing.assert_allclose(b, [[1, 1, 10, 10]])


def test_select_detections_text_threshold_is_per_class():
    classes = ["cup", "mug"]
    class_scores = np.array([[0.5, 0.25]])
    boxes = np.array([[0, 0, 4, 4]], dtype=float)
    _, _, labels = select_detections(boxes, class_scores, classes, classes, 0.2, 0.3, 0.5)
    assert labels.tolist() == ["cup"]
    _, _, labels = select_detections(boxes, class_scores, classes, classes, 0.2, 0.2, 0.5)
    assert sorted(labels.tolist()) == ["cup", "mug"]  # same box, two classes: both kept


def test_select_detections_with_nothing_above_threshold():
    b, s, labels = select_detections(np.zeros((2, 4)), np.full((2, 2), 0.05), ["cup", "table"], ["cup"], 0.2, 0.2)
    assert b.shape == (0, 4) and s.shape == (0,) and labels.shape == (0,)


def test_chunks_are_consecutive_vocabulary_spans() -> None:
    chunks = chunk_things(THINGS, 3)
    assert [c for ch in chunks for c in ch] == list(THINGS)  # order kept, nothing lost or repeated
    assert all(len(c) == 3 for c in chunks[:-1]) and 1 <= len(chunks[-1]) <= 3
    assert len(chunks) == -(-len(THINGS) // 3)
    assert chunk_things(["a", "b", "c", "d"], 3) == [("a", "b", "c"), ("d",)]
    with pytest.raises(ValueError):
        chunk_things(THINGS, 0)


def test_chunk_prompts_with_and_without_anchors() -> None:
    plain = chunk_prompts(["cup", "mug", "box", "paper"], ["table", "floor"], 3, with_anchors=False)
    assert [p for p, _, _ in plain] == ["cup. mug. box.", "paper."]
    anch = chunk_prompts(["cup", "mug", "box", "paper"], ["table", "floor"], 3, with_anchors=True)
    assert [p for p, _, _ in anch] == ["cup. mug. box. table. floor.", "paper. table. floor."]
    prompt, classes, chunk = anch[0]
    assert classes == ["cup", "mug", "box", "table", "floor"] and chunk == ("cup", "mug", "box")
    spans = class_char_spans(prompt, classes)
    assert [prompt[a:b] for a, b in spans] == classes  # spans address every class inside the chunk prompt


def test_chunk_labels_map_back_and_anchors_are_dropped() -> None:
    # chunk "cup. mug. table.": one query is a table (anchor, discarded), one a cup, one a mug
    prompt, classes, chunk = chunk_prompts(["cup", "mug", "box"], ["table"], 2, True)[0]
    boxes = np.asarray([[0, 0, 10, 10], [20, 20, 30, 30], [40, 40, 50, 50]], dtype=float)
    scores = np.asarray([[0.6, 0.1, 0.0], [0.1, 0.5, 0.0], [0.0, 0.0, 0.9]])
    b, s, lab = select_detections(boxes, scores, classes, chunk, 0.3, 0.3)
    assert lab.tolist() == ["cup", "mug"] and set(lab) <= set(chunk)
    np.testing.assert_allclose(s, [0.6, 0.5])
    np.testing.assert_allclose(b[0], boxes[0])


def test_nms_across_chunks_keeps_best_per_class_only() -> None:
    b1, s1, l1 = np.asarray([[0, 0, 10, 10.0]]), np.asarray([0.5]), np.asarray(["cup"])
    b2 = np.asarray([[0, 0, 10, 10.0], [0, 0, 10, 10.0]])
    s2, l2 = np.asarray([0.7, 0.3]), np.asarray(["cup", "paper"])
    b, s, lab = merge_chunk_detections([b1, b2], [s1, s2], [l1, l2], 0.5)
    # same box: the lower cup is suppressed, the paper (another class) survives, best score first
    assert lab.tolist() == ["cup", "paper"] and s.tolist() == pytest.approx([0.7, 0.3])
    b, s, lab = merge_chunk_detections([], [], [])
    assert len(lab) == 0 and b.shape == (0, 4)
    b, s, lab = merge_chunk_detections([np.zeros((0, 4))], [np.zeros(0)], [np.zeros(0, dtype=str)])
    assert len(lab) == 0 and b.shape == (0, 4)


def test_chunked_configs_are_registered_and_the_joint_config_is_unchanged() -> None:
    assert CONFIGS[:2] == ("sam3", "gdino_sam2")
    assert CHUNKED_CONFIGS["gdino_sam2_c3"] == (3, False)
    assert set(CHUNKED_CONFIGS) <= set(CONFIGS)
    # a stored joint-prompt frame stays readable with its config name
    det = empty_detections(1, "gdino_sam2", THINGS, (4, 4))
    assert det.config == "gdino_sam2"
