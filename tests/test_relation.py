"""Tests of the predicted-parent stage: the frozen D-32 rule on predicted objects, the evidence, the baseline."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from scene_graph_c.benchmark import sample_removal
from scene_graph_c.fusion import FusedObject
from scene_graph_c.gt_graph import OnInParams, build_gt_graph_from_arrays
from scene_graph_c.relation import (
    gravity_rotation,
    nearest_anchor_baseline,
    predict_parents,
    scene_evidence_from_arrays,
)


def grid(x0: float, x1: float, y0: float, y1: float, z: float, n: int = 12) -> np.ndarray:
    xs, ys = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    return np.stack([xs.ravel(), ys.ravel(), np.full(n * n, z)], axis=1)


def box_points(lo, hi, n: int = 6) -> np.ndarray:
    """Points on the horizontal faces and vertical edges of a box: tight AABB, mean at the centre."""
    pts = [grid(lo[0], hi[0], lo[1], hi[1], lo[2], n), grid(lo[0], hi[0], lo[1], hi[1], hi[2], n)]
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            pts.append(np.stack([np.full(n, x), np.full(n, y), np.linspace(lo[2], hi[2], n)], axis=1))
    return np.concatenate(pts)


def fused(label: str, lo, hi, object_id: int = 0) -> FusedObject:
    pts = box_points(lo, hi).astype(np.float32)
    return FusedObject(
        object_id, label, pts, pts.mean(axis=0, dtype=np.float64), np.stack([pts.min(0), pts.max(0)]), 3, (1, 2, 3), 0.9
    )


# Things of the synthetic room: label -> (min corner, max corner)
THINGS = {
    "cup": ((0.3, 0.2, 0.75), (0.4, 0.3, 0.85)),  # on the desk (top 0.75)
    "book": ((3.1, 0.05, 0.5), (3.4, 0.25, 0.7)),  # on the board at 0.5 of the shelf: "in"
    "box": ((3.1, 0.05, 1.5), (3.4, 0.25, 1.6)),  # on the top of the shelf: "on"
    "bucket": ((2.0, 1.0, 0.0), (2.2, 1.2, 0.3)),  # on the floor: no anchor
}


def room() -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Vertices, segment indices and segGroups: floor, desk, shelf (boards 0, 0.5, 1, 1.5) and the THINGS."""
    legs = [np.stack([np.full(30, x), np.full(30, y), np.linspace(0, 0.75, 30)], 1) for x in (0, 1.2) for y in (0, 0.6)]
    shelf_boards = [grid(3, 3.8, 0, 0.3, z, 20) for z in (0.0, 0.5, 1.0, 1.5)]
    posts = [np.stack([np.full(40, x), np.full(40, y), np.linspace(0, 1.5, 40)], 1) for x in (3, 3.8) for y in (0, 0.3)]
    parts = [
        ("floor", grid(-1, 6, -1, 3, 0.0, 100)),
        ("desk", np.concatenate([grid(0, 1.2, 0, 0.6, 0.75, 20), *legs])),
        ("bookshelf", np.concatenate([*shelf_boards, *posts])),
        *[(name, box_points(lo, hi)) for name, (lo, hi) in THINGS.items()],
    ]
    verts = np.concatenate([p for _, p in parts])
    seg = np.concatenate([np.full(len(p), i) for i, (_, p) in enumerate(parts)])
    groups = [{"objectId": 10 + i, "label": label, "segments": [i]} for i, (label, _) in enumerate(parts)]
    return verts, seg, groups


def gt_and_gprime():
    verts, seg, groups = room()
    gt, _ = build_gt_graph_from_arrays("room", verts, seg, groups)
    g_prime, removed = sample_removal(gt, 1.0, 0)  # every thing removed
    return gt, g_prime, removed, (verts, seg, groups)


def gt_parent(gt: dict, node_id: str) -> tuple[str, str] | None:
    found = [(e["source"], e["type"]) for e in gt["edges"] if e["target"] == node_id and e["type"] != "hierarchy"]
    return found[0] if found else None


def test_predicted_parents_equal_the_gt_edges_with_mesh_evidence() -> None:
    """Objects with the exact GT geometry get exactly the GT parent: the stage reuses the frozen rule."""
    gt, g_prime, removed, (verts, seg, groups) = gt_and_gprime()
    evidence = scene_evidence_from_arrays(verts, None, seg, groups, g_prime)
    nodes = {n["id"]: n for n in gt["nodes"]}
    objects = [fused(nodes[i]["label"], *THINGS[nodes[i]["label"]]) for i in removed]
    parents = predict_parents(objects, g_prime, evidence)
    got = {nodes[i]["label"]: (p.anchor_id, p.relation) for i, p in zip(removed, parents, strict=True)}
    assert got["cup"][1] == "on" and got["book"][1] == "in" and got["box"][1] == "on"
    assert got["bucket"] == (None, None)  # the floor evidence removes the parent
    for i, p in zip(removed, parents, strict=True):
        assert (p.anchor_id, p.relation) == (gt_parent(gt, i) or (None, None))


def test_without_evidence_the_floor_thing_has_no_candidate_and_the_shelf_relations_hold() -> None:
    _, g_prime, _, _ = gt_and_gprime()
    objs = [fused(n, *THINGS[n]) for n in ("cup", "book", "box", "bucket")]
    p = {o.label: q for o, q in zip(objs, predict_parents(objs, g_prime), strict=True)}
    assert (p["cup"].relation, p["book"].relation, p["box"].relation) == ("on", "in", "on")
    assert p["book"].branch == "near_plane" and p["book"].plane_z == pytest.approx(0.5, abs=0.011)
    assert p["bucket"].anchor_id is None


def test_a_stack_goes_to_the_anchor_below_with_the_other_object_as_box_evidence() -> None:
    """A pen standing on a box on the desk: alone it is unsupported, with the box among the objects it is stacked."""
    _, g_prime, _, (verts, seg, groups) = gt_and_gprime()
    evidence = scene_evidence_from_arrays(verts, None, seg, groups, g_prime)
    box = fused("box", (0.5, 0.2, 0.75), (0.7, 0.4, 0.97), 0)
    pen = fused("pen", (0.55, 0.28, 0.99), (0.65, 0.3, 1.1), 1)  # 2 cm above the box top
    alone = predict_parents([pen], g_prime, evidence)[0]
    assert alone.anchor_id is None and alone.branch == "unsupported"
    together = predict_parents([box, pen], g_prime, evidence)
    assert together[1].branch == "highest_below" and together[1].relation == "on" and together[1].anchor_id is not None


def test_no_objects_no_parents() -> None:
    _, g_prime, _, _ = gt_and_gprime()
    assert predict_parents([], g_prime) == []


def test_anchors_without_planes_are_rejected() -> None:
    g = {
        "nodes": [{"id": "d", "level": "anchor", "label": "desk", "bbox_3d": None, "centroid": [0, 0, 0]}],
        "edges": [],
    }
    with pytest.raises(ValueError, match="support_planes"):
        predict_parents([fused("cup", (0, 0, 0), (0.1, 0.1, 0.1))], g)


def test_gravity_rotation_is_none_unless_rotated() -> None:
    assert gravity_rotation({"gravity": {"rotated": False, "rotation": None}}) is None
    assert gravity_rotation({}) is None
    rot = [[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]]
    got = gravity_rotation({"gravity": {"rotated": True, "rotation": rot}})
    assert got is not None
    np.testing.assert_allclose(got, rot)


def test_rotated_gravity_frame_gives_the_same_relation() -> None:
    """The scene lying on its side (+y is up in the world, so the floor normal is +y) gets the same parents."""
    verts, seg, groups = room()
    to_world = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])
    world_verts = verts @ to_world.T
    gt, _ = build_gt_graph_from_arrays("room", world_verts, seg, groups, normals=None)
    assert gt["gravity"]["rotated"]
    g_prime, removed = sample_removal(gt, 1.0, 0)
    nodes = {n["id"]: n for n in gt["nodes"]}
    objs = []
    for i in removed:
        lo, hi = THINGS[nodes[i]["label"]]
        o = fused(nodes[i]["label"], lo, hi)
        pts = (o.points @ to_world.T).astype(np.float32)
        objs.append(
            FusedObject(
                0, o.label, pts, pts.mean(0, dtype=np.float64), np.stack([pts.min(0), pts.max(0)]), 3, (1,), 0.9
            )
        )
    parents = predict_parents(objs, g_prime, scene_evidence_from_arrays(world_verts, None, seg, groups, g_prime))
    for i, p in zip(removed, parents, strict=True):
        assert (p.anchor_id, p.relation) == (gt_parent(gt, i) or (None, None))


def test_baseline_nearest_anchor_below_always_on() -> None:
    _, g_prime, _, _ = gt_and_gprime()
    cup = fused("cup", (0.3, 0.2, 0.75), (0.4, 0.3, 0.85))
    book = fused("book", (3.1, 0.05, 0.5), (3.4, 0.25, 0.7))  # inside the shelf: no anchor top is below it
    high = fused("box", (3.1, 0.05, 1.6), (3.4, 0.25, 1.7))  # above the shelf top
    deep = fused("x", (0.5, 0.2, -0.3), (0.6, 0.3, -0.2))  # below every anchor
    p = nearest_anchor_baseline([cup, book, high, deep], g_prime)
    ids = {n["label"]: n["id"] for n in g_prime["nodes"] if n["level"] == "anchor"}
    assert (p[0].anchor_id, p[0].relation) == (ids["desk"], "on")
    assert p[1].anchor_id is None  # the desk top (0.75) and the shelf top (1.5) are both above the book centroid
    assert (p[2].anchor_id, p[2].relation) == (ids["bookshelf"], "on")
    assert p[3].anchor_id is None and p[3].branch == "no_anchor_below"


def test_inference_clip_and_tolerance_absorb_iphone_depth_noise() -> None:
    """A cup on the desk whose fused points include a few strays 15 cm below the top and 1 m away: raw min/max loses
    the desk; the 5-95 % clip restores it. A 4 cm sink below the top needs the wider inference tolerance."""
    _, g_prime, _, _ = gt_and_gprime()
    cup = fused("cup", *THINGS["cup"])
    strays = np.array([[1.4, 0.9, 0.60]] * 3, dtype=np.float32)  # < 5 % of the points
    noisy = dataclasses.replace(cup, points=np.concatenate([cup.points, strays]))
    raw = predict_parents([noisy], g_prime, None, OnInParams())[0]
    clipped = predict_parents([noisy], g_prime, None, OnInParams(object_clip_pct=5.0))[0]
    assert raw.relation != "on" or raw.anchor_id != clipped.anchor_id
    assert clipped.relation == "on" and clipped.plane_z == pytest.approx(0.75, abs=0.011)
    sunk = fused("cup", (0.3, 0.2, 0.71), (0.4, 0.3, 0.81))  # z_min 4 cm below the desk top
    assert predict_parents([sunk], g_prime, None, OnInParams())[0].relation != "on"
    tol = predict_parents([sunk], g_prime, None, OnInParams(plane_tolerance_m=0.05))[0]
    assert tol.relation == "on" and tol.plane_z == pytest.approx(0.75, abs=0.011)
    # the GT side keeps the class defaults: no clip, 2 cm
    assert OnInParams().object_clip_pct == 0.0 and OnInParams().plane_tolerance_m == 0.02
