"""Tests of insertion and of the whole 3D chain (fusion -> association -> relation -> insertion -> score)."""

from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c.association import associate
from scene_graph_c.benchmark import sample_removal, score
from scene_graph_c.detections import Detection
from scene_graph_c.fusion import FusedObject, fuse_detections
from scene_graph_c.graph import validate_graph
from scene_graph_c.gt_graph import build_gt_graph_from_arrays
from scene_graph_c.insertion import insert
from scene_graph_c.relation import Parent, predict_parents, scene_evidence_from_arrays


def grid(x0: float, x1: float, y0: float, y1: float, z: float, n: int = 12) -> np.ndarray:
    xs, ys = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    return np.stack([xs.ravel(), ys.ravel(), np.full(n * n, z)], axis=1)


def box_points(lo, hi, n: int = 6) -> np.ndarray:
    pts = [grid(lo[0], hi[0], lo[1], hi[1], lo[2], n), grid(lo[0], hi[0], lo[1], hi[1], hi[2], n)]
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            pts.append(np.stack([np.full(n, x), np.full(n, y), np.linspace(lo[2], hi[2], n)], axis=1))
    return np.concatenate(pts)


THINGS = {
    "cup": ((0.3, 0.2, 0.75), (0.4, 0.3, 0.85)),
    "book": ((3.1, 0.05, 0.5), (3.4, 0.25, 0.7)),
    "box": ((3.1, 0.05, 1.5), (3.4, 0.25, 1.6)),
    "bucket": ((2.0, 1.0, 0.0), (2.2, 1.2, 0.3)),
}


def room():
    """Floor, desk, shelf with boards at 0, 0.5, 1, 1.5 and four things (a cup on the desk, a book in the shelf...)."""
    legs = [np.stack([np.full(30, x), np.full(30, y), np.linspace(0, 0.75, 30)], 1) for x in (0, 1.2) for y in (0, 0.6)]
    boards = [grid(3, 3.8, 0, 0.3, z, 20) for z in (0.0, 0.5, 1.0, 1.5)]
    posts = [np.stack([np.full(40, x), np.full(40, y), np.linspace(0, 1.5, 40)], 1) for x in (3, 3.8) for y in (0, 0.3)]
    parts = [
        ("floor", grid(-1, 6, -1, 3, 0.0, 100)),
        ("desk", np.concatenate([grid(0, 1.2, 0, 0.6, 0.75, 20), *legs])),
        ("bookshelf", np.concatenate([*boards, *posts])),
        *[(name, box_points(lo, hi)) for name, (lo, hi) in THINGS.items()],
    ]
    verts = np.concatenate([p for _, p in parts])
    seg = np.concatenate([np.full(len(p), i) for i, (_, p) in enumerate(parts)])
    return verts, seg, [{"objectId": 10 + i, "label": label, "segments": [i]} for i, (label, _) in enumerate(parts)]


def as_object(label: str, lo, hi, object_id: int = 0, frames=(3, 7)) -> FusedObject:
    pts = box_points(lo, hi).astype(np.float32)
    return FusedObject(
        object_id, label, pts, pts.mean(axis=0, dtype=np.float64), np.stack([pts.min(0), pts.max(0)]), 2, frames, 0.8
    )


def gt_node(gt: dict, node_id: str) -> dict:
    return next(n for n in gt["nodes"] if n["id"] == node_id)


def pipeline(gt, g_prime, objects, evidence):
    """Association -> relation -> insertion of fused objects into g_prime (what the stage script will do)."""
    res = associate(objects, g_prime)
    rest = [objects[i] for i in res.unmatched]
    parents = predict_parents(rest, g_prime, evidence)
    return insert(g_prime, rest, parents, res.matches, objects)


def test_reinserting_all_removed_things_gives_perfect_precision_recall_and_anchors() -> None:
    verts, seg, groups = room()
    gt, _ = build_gt_graph_from_arrays("room", verts, seg, groups)
    g_prime, removed = sample_removal(gt, 1.0, 0)
    evidence = scene_evidence_from_arrays(verts, None, seg, groups, g_prime)
    objects = [as_object(gt_node(gt, i)["label"], *THINGS[gt_node(gt, i)["label"]], k) for k, i in enumerate(removed)]
    g_out = pipeline(gt, g_prime, objects, evidence)
    validate_graph(g_out)
    result = score(gt, removed, g_prime, g_out, (0.001, 0.01))
    for mode in ("class_aware", "class_agnostic"):
        m = result["by_tau"]["0.1"][mode]
        assert (m["precision"], m["recall"], m["fp"], m["fn"]) == (1.0, 1.0, 0, 0)
        assert m["anchor_accuracy"]["type_aware_over_removed"] == 1.0
    assert result["n_inserted"] == len(removed) == 4 and result["n_multi_parent"] == 0
    assert {n["id"] for n in g_out["nodes"] if n["level"] == "thing"} == {f"pred_{k}" for k in range(4)}


def test_an_object_equal_to_a_remaining_node_is_matched_not_inserted() -> None:
    verts, seg, groups = room()
    gt, _ = build_gt_graph_from_arrays("room", verts, seg, groups)
    g_prime, removed = sample_removal(gt, 0.5, 1)
    remaining = [n for n in g_prime["nodes"] if n["level"] == "thing"]
    assert remaining and removed
    objects = [as_object(n["label"], *THINGS[n["label"]], 0, frames=(3, 9)) for n in remaining]
    g_out = pipeline(gt, g_prime, objects, None)
    assert len(g_out["nodes"]) == len(g_prime["nodes"]) and len(g_out["edges"]) == len(g_prime["edges"])
    assert {n["last_seen"] for n in g_out["nodes"] if n["id"] in {r["id"] for r in remaining}} == {9}
    assert all(n["last_seen"] is None for n in g_prime["nodes"])  # g_prime is not modified


def test_last_seen_only_grows() -> None:
    node = {"id": "t", "level": "thing", "label": "cup", "bbox_3d": None, "centroid": [0, 0, 0], "last_seen": 20}
    g = {"nodes": [node], "edges": []}
    obj = as_object("cup", (0, 0, 0), (0.1, 0.1, 0.1), frames=(3, 9))
    assert insert(g, [], [], [(obj, "t")])["nodes"][0]["last_seen"] == 20


def test_inserted_node_fields_and_edge() -> None:
    g = {"nodes": [{"id": "shelf", "level": "anchor", "label": "shelf", "bbox_3d": None, "centroid": [0, 0, 0]},
                   {"id": "pred_0", "level": "thing", "label": "x", "bbox_3d": None, "centroid": [0, 0, 0]}],
         "edges": []}  # fmt: skip
    a = as_object("cup", (0, 0, 0), (0.2, 0.1, 0.1))
    b = as_object("pen", (1, 1, 1), (1.1, 1.1, 1.1), frames=(2,))
    g_out = insert(g, [a, b], [Parent("shelf", "in", "near_plane"), Parent(None, None, "on_floor")])
    cup = next(n for n in g_out["nodes"] if n["label"] == "cup")
    assert cup["id"] == "pred_1"  # pred_0 is taken
    assert cup["level"] == "thing" and cup["confidence"] == pytest.approx(0.8) and cup["last_seen"] == 7
    np.testing.assert_allclose(cup["bbox_3d"]["size"], [0.2, 0.1, 0.1], atol=1e-6)
    np.testing.assert_allclose(cup["centroid"], a.centroid)
    assert g_out["edges"] == [{"source": "shelf", "target": "pred_1", "type": "in"}]  # the pen has no parent edge
    assert len(g["nodes"]) == 2 and g["edges"] == []


def test_parent_count_must_match() -> None:
    with pytest.raises(ValueError, match="parents"):
        insert({"nodes": [], "edges": []}, [as_object("cup", (0, 0, 0), (0.1, 0.1, 0.1))], [])


def test_match_records_need_the_object_list() -> None:
    verts, seg, groups = room()
    gt, _ = build_gt_graph_from_arrays("room", verts, seg, groups)
    objects = [as_object("cup", *THINGS["cup"])]
    res = associate(objects, gt)
    with pytest.raises(ValueError, match="objects"):
        insert(gt, [], [], res.matches)


def test_detections_to_graph_chain() -> None:
    """Four noisy detections of the removed cup (two frames each of the same points) end up as one cup on the desk."""
    verts, seg, groups = room()
    gt, _ = build_gt_graph_from_arrays("room", verts, seg, groups)
    cup_id = next(n["id"] for n in gt["nodes"] if n["label"] == "cup")
    g_prime, _ = sample_removal(gt, 0.0, 0)
    g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] != cup_id]
    g_prime["edges"] = [e for e in g_prime["edges"] if e["target"] != cup_id]
    pts = box_points(*THINGS["cup"]).astype(np.float32)
    dets = [Detection(f, "cup", 0.7, pts, len(pts), -1, np.zeros(4)) for f in (4, 8)]
    objects = fuse_detections(dets)
    g_out = pipeline(gt, g_prime, objects, scene_evidence_from_arrays(verts, None, seg, groups, g_prime))
    result = score(gt, [cup_id], g_prime, g_out, (0.001, 0.01))
    m = result["by_tau"]["0.1"]["class_aware"]
    assert (m["tp"], m["fp"], m["fn"]) == (1, 0, 0) and m["anchor_accuracy"]["type_aware_over_removed"] == 1.0
