"""Oracle masks and detections on synthetic id maps."""

from __future__ import annotations

import numpy as np

from scene_graph_c.oracle import mask_box_rgb, oracle_detections, oracle_masks, thing_ids_from_graph

K = np.array([[100.0, 0, 8.0], [0, 100.0, 6.0], [0, 0, 1.0]])


def test_thing_ids_from_graph_reads_thing_nodes_only():
    graph = {
        "nodes": [
            {"id": "obj_7", "level": "thing", "label": "book"},
            {"id": "obj_3", "level": "anchor", "label": "desk"},
            {"id": "room_0", "level": "room", "label": "room"},
        ]
    }
    assert thing_ids_from_graph(graph) == {7: "book"}


def test_oracle_masks_keep_small_things_only():
    ids = np.full((12, 16), -1, dtype=np.int32)
    ids[2:5, 2:5] = 7
    ids[6:9, 6:9] = 3  # an anchor: not in thing_ids
    ids[10, 10] = 9
    out = oracle_masks(ids, {7: "book", 9: "cup"})
    assert [(o, lab) for o, lab, _ in out] == [(7, "book"), (9, "cup")]
    assert out[0][2].sum() == 9 and out[0][2].dtype == bool
    assert oracle_masks(np.full((4, 4), -1, dtype=np.int32), {7: "book"}) == []


def test_mask_box_rgb_scales_pixel_extent():
    m = np.zeros((12, 16), dtype=bool)
    m[2:5, 4:8] = True
    np.testing.assert_allclose(mask_box_rgb(m, (160, 120)), [40, 20, 80, 50])
    np.testing.assert_array_equal(mask_box_rgb(np.zeros((12, 16), bool), (160, 120)), np.zeros(4))


def test_oracle_detections_lift_and_filter():
    ids = np.full((12, 16), -1, dtype=np.int32)
    ids[3:9, 3:9] = 7
    ids[10, 10:12] = 9  # too small after cleaning
    depth = np.full((12, 16), 2.0)
    dets = oracle_detections(5, ids, {7: "book", 9: "cup"}, depth, K, np.eye(4), rgb_size=(160, 120))
    assert len(dets) == 1
    d = dets[0]
    assert (d.frame, d.label, d.instance_id, d.score, d.n_pixels) == (5, "book", 7, 1.0, 36)
    assert d.points.shape == (16, 3)
    np.testing.assert_allclose(d.points[:, 2], 2.0)
    np.testing.assert_allclose(d.box_xyxy, [30, 30, 90, 90])
