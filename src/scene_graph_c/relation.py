"""Stage [5]: the predicted parent (anchor and on/in) of each fused object that is not yet in G'.

The relation of a predicted object is decided by the FROZEN D-32 rule of the ground truth (``gt_graph.assign_things``),
fed with the same kind of evidence the GT builder uses. GT and predicted edges can differ through the object's geometry,
through the missing removed things (they are no support or box evidence here) and through the inference-side tolerances
(5 cm, 5-95 % clip of the object's points; D-32):

    * anchors: the anchor nodes of G' (``support_planes`` and ``anchor_class`` are stored on them, ``bbox_3d`` is the
      world AABB); their gravity-frame boxes come from the GT mesh when ``SceneEvidence`` is given;
    * ``g_prime["gravity"]``: the rotation of the gravity frame (``gt_graph.gravity_align``); objects are rotated into
      it, node geometry is stored in the world frame;
    * floor points: mesh vertices labelled floor (gravity frame);
    * support points: up-facing mesh vertices of the anchors and of the REMAINING thing nodes of G' (the removed things
      are not in G', so their vertices must not be evidence; the pipeline does not know them);
    * box evidence for stacks (``stacked_on_thing``): the boxes of the remaining G' things and of the other objects
      that are being inserted. The object's own points are not support evidence for itself.

Without ``SceneEvidence`` (synthetic tests) the floor test and the support test are skipped, as in ``assign_things``
with ``None`` arguments, and node boxes are taken from ``bbox_3d``.

``nearest_anchor_baseline`` is the trivial baseline of D-32 item 7.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from scene_graph_c.classes import is_container, normalise_label
from scene_graph_c.gt_graph import UP_NORMAL_Z, OnInParams, assign_things, vertex_normals, vertex_owners

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scene_graph_c.fusion import FusedObject


@dataclass(frozen=True)
class Parent:
    """Predicted parent of one object. ``anchor_id`` / ``relation`` are None if the object gets no parent edge."""

    anchor_id: str | None
    relation: str | None  # "on" / "in"
    branch: str  # the D-32 branch ("near_plane", "on_floor", ...) or "baseline" / "no_anchor_below"
    plane_z: float | None = None  # gravity frame
    gap: float | None = None  # z_min(object) - plane_z


@dataclass(frozen=True)
class SceneEvidence:
    """Mesh evidence of a scene in the gravity frame (see module doc).

    ``support_points`` (S, 3) are up-facing vertices; ``support_owner`` (S,) indexes ``owner_ids`` (the remaining thing
    node a point belongs to) or is -1 for an anchor's point. ``boxes`` maps the id of each anchor and remaining thing
    to its gravity-frame AABB ``(min corner, max corner)``.
    """

    floor_points: np.ndarray
    support_points: np.ndarray
    support_owner: np.ndarray
    owner_ids: tuple[str, ...]
    boxes: dict[str, tuple[np.ndarray, np.ndarray]]


# ---- evidence from the GT mesh ---------------------------------------------------------------------------------


def gravity_rotation(g_prime: dict) -> np.ndarray | None:
    """The (3, 3) rotation R of ``g_prime["gravity"]`` (a gravity-frame point is ``R @ p``), None if not rotated."""
    gravity = g_prime.get("gravity") or {}
    return np.array(gravity["rotation"]) if gravity.get("rotated") and gravity.get("rotation") else None


def scene_evidence_from_arrays(
    vertices: np.ndarray,
    normals: np.ndarray | None,
    seg_indices: np.ndarray,
    groups: list[dict],
    g_prime: dict,
) -> SceneEvidence:
    """Evidence from mesh arrays: vertices (N, 3), unit vertex normals (N, 3) or None (all vertices count as
    up-facing), per-vertex segment indices and ``segGroups``. Node ids of G' are ``obj_<objectId>``; groups of nodes
    that are not in ``g_prime`` (the removed things) contribute only to the floor, never to the support evidence."""
    rotation = gravity_rotation(g_prime)
    aligned = vertices if rotation is None else vertices @ rotation.T
    normal_z = None if normals is None else (normals if rotation is None else normals @ rotation.T)[:, 2]
    owners = vertex_owners(seg_indices, groups)
    group_of = {f"obj_{g['objectId']}": i for i, g in enumerate(groups)}
    floor_groups = [i for i, g in enumerate(groups) if normalise_label(g["label"]) == "floor"]

    boxes, points, owner, owner_ids = {}, [], [], []
    for node in g_prime["nodes"]:
        if node["level"] not in ("anchor", "thing") or node["id"] not in group_of:
            continue
        mine = owners == group_of[node["id"]]
        if not mine.any():
            continue
        boxes[node["id"]] = (aligned[mine].min(axis=0), aligned[mine].max(axis=0))
        up = mine if normal_z is None else mine & (normal_z > UP_NORMAL_Z)
        index = -1
        if node["level"] == "thing":
            owner_ids.append(node["id"])
            index = len(owner_ids) - 1
        points.append(aligned[up])
        owner.append(np.full(int(up.sum()), index))
    return SceneEvidence(
        floor_points=aligned[np.isin(owners, floor_groups)],
        support_points=np.concatenate(points) if points else np.empty((0, 3)),
        support_owner=np.concatenate(owner) if owner else np.empty(0, dtype=np.int64),
        owner_ids=tuple(owner_ids),
        boxes=boxes,
    )


def load_scene_evidence(scene_dir: str | Path, g_prime: dict) -> SceneEvidence:
    """Evidence from the annotated mesh of ``<data>/data/<scene>`` (needs open3d). Load it once per scene."""
    from scene_graph_c.render import load_scene_mesh
    from scene_graph_c.scannetpp import scene_paths

    scene_dir = Path(scene_dir)
    paths = scene_paths(scene_dir.parent, scene_dir.name)
    vertices, faces, _ids, _labels = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
    seg = np.asarray(json.loads(paths.segments.read_text())["segIndices"], dtype=np.int64)
    groups = json.loads(paths.segments_anno.read_text())["segGroups"]
    return scene_evidence_from_arrays(vertices, vertex_normals(vertices, faces), seg, groups, g_prime)


# ---- the D-32 rule for predicted objects ------------------------------------------------------------------------


def _bbox_corners(node: dict) -> tuple[np.ndarray, np.ndarray]:
    """(min, max) corner of the node's ``bbox_3d`` (world frame)."""
    center, half = np.array(node["bbox_3d"]["center"]), np.array(node["bbox_3d"]["size"]) / 2
    return center - half, center + half


def _gravity_box(node: dict, rotation: np.ndarray | None, evidence: SceneEvidence | None):
    """Gravity-frame (min, max) of a G' node: the mesh box if known, else its ``bbox_3d`` (corners rotated)."""
    if evidence is not None and node["id"] in evidence.boxes:
        return evidence.boxes[node["id"]]
    lo, hi = _bbox_corners(node)
    if rotation is None:
        return lo, hi
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    rotated = corners @ rotation.T
    return rotated.min(axis=0), rotated.max(axis=0)


def _support_arrays(evidence: SceneEvidence | None, things: list[dict]):
    """``(floor_points, support_points, support_owners)`` with owners remapped to indices into the thing list."""
    if evidence is None:
        return None, None, None
    thing_index = {n["id"]: i for i, n in enumerate(things)}
    remap = np.array([thing_index.get(i, -1) for i in evidence.owner_ids] + [-1])
    return evidence.floor_points, evidence.support_points, remap[evidence.support_owner]  # owner -1 -> last -> -1


def _clip_points(points: np.ndarray, q: float) -> np.ndarray:
    """Points inside the per-axis [q, 100 - q] percentile box (all points if q is 0 or nothing would remain)."""
    if q <= 0 or len(points) == 0:
        return points
    lo, hi = np.percentile(points, [q, 100 - q], axis=0)
    keep = np.all((points >= lo) & (points <= hi), axis=1)
    return points[keep] if keep.any() else points


def predict_parents(
    objects: Sequence[FusedObject],
    g_prime: dict,
    evidence: SceneEvidence | None = None,
    params: OnInParams | None = None,
) -> list[Parent]:
    """The D-32 parent of each object (one ``Parent`` per object, same order); ``objects`` are the unmatched ones.

    All objects are assigned together, so they count as box evidence for each other (module doc). The rule is
    ``gt_graph.assign_things``; the anchors' ``support_planes`` are read from the anchor nodes of ``g_prime``.
    """
    if not objects:
        return []
    params = params or OnInParams()
    rotation = gravity_rotation(g_prime)
    anchors = [n for n in g_prime["nodes"] if n["level"] == "anchor"]
    things = [n for n in g_prime["nodes"] if n["level"] == "thing"]
    for a in anchors:
        if "support_planes" not in a or "anchor_class" not in a:
            raise ValueError(f"anchor {a['id']!r} has no 'support_planes' / 'anchor_class' (not a GT-derived node)")
    a_boxes = [_gravity_box(a, rotation, evidence) for a in anchors]
    t_boxes = [_gravity_box(t, rotation, evidence) for t in things]
    pts = [_clip_points(np.asarray(o.points, dtype=np.float64), params.object_clip_pct) for o in objects]
    if rotation is not None:
        pts = [p @ rotation.T for p in pts]
    o_lo = [p.min(axis=0) for p in pts]
    o_hi = [p.max(axis=0) for p in pts]
    t_lo = np.array([b[0] for b in t_boxes] + o_lo).reshape(-1, 3)
    t_hi = np.array([b[1] for b in t_boxes] + o_hi).reshape(-1, 3)
    # Only the objects' centroids matter for the relation; the remaining things' entries are placeholders.
    centroids = np.concatenate([(t_lo[: len(things)] + t_hi[: len(things)]) / 2, [p.mean(axis=0) for p in pts]])
    floor, support, owners = _support_arrays(evidence, things)
    result = assign_things(
        centroids, t_lo, t_hi,
        np.array([b[0] for b in a_boxes]).reshape(-1, 3), np.array([b[1] for b in a_boxes]).reshape(-1, 3),
        np.array([is_container(a["anchor_class"]) for a in anchors], dtype=bool),
        [np.array(a["support_planes"]) for a in anchors], params, floor, support, owners,
    )[len(things) :]  # fmt: skip
    return [
        Parent(None if r.anchor is None else anchors[r.anchor]["id"], r.relation, r.branch, r.plane_z, r.gap)
        for r in result
    ]


# ---- trivial baseline ------------------------------------------------------------------------------------------


def nearest_anchor_baseline(objects: Sequence[FusedObject], g_prime: dict) -> list[Parent]:
    """D-32 item 7: the anchor whose centroid is nearest in XY (world frame) among those whose top (``bbox_3d`` max z)
    is below the object's centroid; the relation is always "on". No such anchor: no parent ("no_anchor_below")."""
    anchors = [n for n in g_prime["nodes"] if n["level"] == "anchor" and n["bbox_3d"] is not None]
    tops = np.array([_bbox_corners(a)[1][2] for a in anchors])
    xy = np.array([a["centroid"][:2] for a in anchors]).reshape(-1, 2)
    out = []
    for obj in objects:
        below = np.flatnonzero(tops < obj.centroid[2])
        if len(below) == 0:
            out.append(Parent(None, None, "no_anchor_below"))
            continue
        nearest = below[int(np.argmin(np.linalg.norm(xy[below] - obj.centroid[:2], axis=1)))]
        out.append(Parent(anchors[nearest]["id"], "on", "baseline"))
    return out
