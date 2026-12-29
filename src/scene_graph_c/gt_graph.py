"""Ground-truth scene graph of a ScanNet++ scene from its annotated mesh (D-11..D-14, D-32).

The graph is the reference for the controlled update benchmark (D-3): things are removed from it, the pipeline runs,
and what comes back is scored. It follows the shared format of ``graph.py``.

Nodes (one per annotated instance with mesh vertices; ids ``obj_<objectId>``)
    * one ``place`` node and one ``room`` node (D-13: place -> room -> anchor, edge type ``hierarchy``). Both have the
      mean of all mesh vertices as ``centroid``; the ``room`` has the AABB of the whole mesh as ``bbox_3d``, the
      ``place`` has ``bbox_3d`` null.
    * ``anchor`` nodes: instances whose label maps to a D-2 anchor class (``classes.anchor_class``). Extra fields:
      ``anchor_class`` and ``support_planes`` (z of each support plane in metres, in the gravity frame, sorted; the last
      one is the top plane).
    * ``thing`` nodes: ``classes.is_small_thing`` instances. Extra field ``raw_label``.
    * ``label`` is ``classes.normalise_label`` of the raw label, ``centroid`` the mean of the instance's mesh vertices
      (D-12), ``bbox_3d`` its world-frame AABB (D-11), ``confidence`` 1.0, ``last_seen`` null.
    * Walls, floor, fixtures, seats, junk and larger unclassified objects get no node.

Edges (anchor -> thing, type ``on`` or ``in``) follow D-32, implemented by the pure functions on arrays below:
``support_planes`` (up-facing vertices only), ``footprint_overlap``, ``touches_floor``, ``has_support`` (evidence for
the stack branch), ``choose_anchor``, ``relation_for`` and ``assign_things``.

Frames and conventions
    * Metres, +z up. Stored node geometry (centroid, bbox_3d) is ALWAYS in the original world frame of the aligned
      mesh, the frame of the camera poses; it is never rotated.
    * The floor plane is fitted with ``render.floor_up_axis``. If its normal is more than ``GRAVITY_TILT_DEG`` from +z,
      planes and relations are computed in a rotated copy of the mesh (floor normal -> +z); ``graph["gravity"]`` records
      the tilt and the rotation ``R`` (a point ``p`` of the copy is ``R @ p``). ``support_planes`` and ``plane_z`` /
      ``gap`` of the diagnostics are in that gravity frame.
    * ``gap`` of a thing and a support plane is ``z_min(thing) - plane_z`` (positive: the thing is above the plane).
    * AABB arrays are (min corner, max corner), each (3,) or (N, 3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from scene_graph_c.classes import anchor_class, is_container, is_small_thing, normalise_label
from scene_graph_c.graph import validate_graph
from scene_graph_c.render import floor_up_axis, load_scene_mesh
from scene_graph_c.scannetpp import scene_paths

GRAVITY_TILT_DEG = 0.3  # a floor tilt above this puts planes and relations into a rotated copy
NO_OWNER = -1
UP_NORMAL_Z = 0.7  # a vertex normal with z above this faces up (top plane)


@dataclass(frozen=True)
class OnInParams:
    """Thresholds of the D-32 on/in rule (metres unless stated)."""

    bin_m: float = 0.01  # z histogram bin of the support planes
    # Counts are up-facing vertices in a bin and its two neighbours (a slightly tilted board spreads over 2 bins).
    min_up_count: int = 250  # an inner plane: local maximum of the up-facing vertex histogram with at least this count
    min_top_count: int = 60  # the top plane: the highest local maximum with at least this count (else max z)
    merge_planes_m: float = 0.03  # peaks closer than this are one plane; "in" needs the plane this far below the top
    min_footprint_overlap: float = 0.5  # share of the thing's xy footprint covered by the anchor AABB
    max_gap_m: float = 0.05  # support plane at most this far below z_min(thing) (3DSSG radius)
    plane_tolerance_m: float = 0.02  # a plane up to this far ABOVE z_min(thing) still supports it (mesh noise)
    max_stack_gap_m: float = 0.5  # highest_below gives no anchor if the highest plane is further below the thing
    floor_contact_m: float = 0.03  # floor vertices this close below z_min(thing) put it on the floor
    floor_shrink: float = 0.1  # the footprint for the floor and support tests is shrunk by this share on each side
    support_contact_m: float = 0.03  # highest_below needs an up-facing vertex of another instance this close below
    # Inference only (relation.predict_parents; GT construction ignores it): before the rule, keep only the fused
    # points inside the per-axis [q, 100 - q] percentile box, so stray iPhone-depth points do not set z_min or the
    # footprint. 0 = all points.
    object_clip_pct: float = 0.0


@dataclass(frozen=True)
class Assignment:
    """Result of the D-32 rule for one thing; indices refer to the anchor arrays given to ``assign_things``."""

    anchor: int | None  # chosen anchor index, None = no parent edge
    relation: str | None  # "on" / "in" / None
    plane_z: float | None  # z of the chosen support plane
    gap: float | None  # z_min(thing) - plane_z
    # "on_floor", "near_plane", "highest_below", "gap_too_large", "unsupported", "no_candidate" or "no_plane_below"
    branch: str
    candidates: list[tuple[int, float]] = field(default_factory=list)  # (anchor index, footprint overlap)


# ---- pure rule functions on arrays ---------------------------------------------------------------


def _histogram_peaks(z: np.ndarray, params: OnInParams) -> list[tuple[float, int]]:
    """Local maxima of the z histogram as ``(height, count)``, merged within ``merge_planes_m`` (stronger kept).

    ``count`` is the number of vertices in the peak bin and its two neighbours, ``height`` their mean z. Only peaks
    with ``count >= min_top_count`` (the weaker of the two thresholds) are returned.
    """
    bins = ((z - z.min()) / params.bin_m).astype(np.int64)
    counts = np.convolve(np.pad(np.bincount(bins), 1), np.ones(3), mode="valid").astype(np.int64)
    left = np.concatenate([[0], counts[:-1]])
    right = np.concatenate([counts[1:], [0]])
    peaks = np.flatnonzero((counts >= params.min_top_count) & (counts >= left) & (counts > right))
    found: list[tuple[float, int]] = []  # strongest first
    for peak in peaks[np.argsort(-counts[peaks], kind="stable")]:
        height = float(z[np.abs(bins - peak) <= 1].mean())
        if all(abs(height - h) >= params.merge_planes_m for h, _ in found):
            found.append((height, int(counts[peak])))
    return found


def support_planes(z: np.ndarray, normal_z: np.ndarray | None = None, params: OnInParams = OnInParams()) -> np.ndarray:
    """Heights (sorted, metres) of the horizontal support planes of an anchor from the z of its mesh vertices.

    Only up-facing vertices (``normal_z`` > ``UP_NORMAL_Z``; all vertices if ``normal_z`` is None) are histogrammed
    (``bin_m`` bins), so the undersides of cabinets and shelf bottoms never become planes. Peaks closer than
    ``merge_planes_m`` are merged. The top plane is the highest peak with at least ``min_top_count`` vertices, or, if
    there is none, the max z of all vertices. Every other plane is a peak with at least ``min_up_count`` vertices
    below the top plane.
    """
    z = np.asarray(z, dtype=np.float64)
    if len(z) == 0:
        return np.empty(0)
    up = z if normal_z is None else z[np.asarray(normal_z) > UP_NORMAL_Z]
    peaks = sorted(_histogram_peaks(up, params)) if len(up) else []
    if not peaks:
        return np.array([float(z.max())])
    inner = [h for h, n in peaks[:-1] if n >= params.min_up_count]
    return np.array([*inner, peaks[-1][0]])


def footprint_overlap(thing_min: np.ndarray, thing_max: np.ndarray, anchor_min: np.ndarray, anchor_max: np.ndarray):
    """Share of the thing's xy footprint covered by each anchor AABB, in [0, 1].

    ``anchor_min`` / ``anchor_max`` are (A, 3); the result is (A,). A thing with a zero-area footprint overlaps nothing.
    """
    area = float(np.prod(np.maximum(thing_max[:2] - thing_min[:2], 0.0)))
    if area <= 0.0:
        return np.zeros(len(anchor_min))
    lo = np.maximum(thing_min[:2], anchor_min[:, :2])
    hi = np.minimum(thing_max[:2], anchor_max[:, :2])
    return np.prod(np.maximum(hi - lo, 0.0), axis=1) / area


def _contact(points: np.ndarray, lo: np.ndarray, hi: np.ndarray, max_below: float, params: OnInParams) -> np.ndarray:
    """Mask of ``points`` (S, 3) inside the footprint of the box ``lo``-``hi`` (shrunk by ``floor_shrink`` on each side)
    and at most ``max_below`` below ``lo[2]`` (or up to ``plane_tolerance_m`` above: the thing sinks into a noisy
    surface)."""
    margin = params.floor_shrink * (hi[:2] - lo[:2])
    xy_in = np.all((points[:, :2] >= lo[:2] + margin) & (points[:, :2] <= hi[:2] - margin), axis=1)
    dz = lo[2] - points[:, 2]
    return xy_in & (dz >= -params.plane_tolerance_m) & (dz <= max_below)


def touches_floor(
    floor_points: np.ndarray, thing_min: np.ndarray, thing_max: np.ndarray, params: OnInParams = OnInParams()
) -> bool:
    """True if floor-labelled vertices lie inside the thing's footprint (shrunk by ``floor_shrink`` on each side) within
    ``floor_contact_m`` below its z_min (or up to ``plane_tolerance_m`` above: the thing sinks into a noisy floor).

    ``floor_points`` is (F, 3) in the gravity frame. Such a thing stands on the floor, whatever furniture is above it.
    """
    return bool(_contact(floor_points, thing_min, thing_max, params.floor_contact_m, params).any())


def has_support(
    support_points: np.ndarray,
    owners: np.ndarray,
    thing_index: int,
    thing_min: np.ndarray,
    thing_max: np.ndarray,
    params: OnInParams = OnInParams(),
) -> bool:
    """True if an up-facing vertex of ANOTHER instance lies inside the thing's footprint (shrunk by ``floor_shrink``)
    within ``support_contact_m`` below its z_min. ``support_points`` (S, 3) are the up-facing vertices of all anchors
    and things in the gravity frame; ``owners`` (S,) is the thing index of each point, or -1 for an anchor's point."""
    near = _contact(support_points, thing_min, thing_max, params.support_contact_m, params)
    return bool(np.any(near & (owners != thing_index)))


def stacked_on_thing(
    thing_index: int, thing_min: np.ndarray, thing_max: np.ndarray, params: OnInParams = OnInParams()
) -> bool:
    """True if another thing B can carry thing A = ``thing_index`` by its boxes alone: B starts lower, reaches up to
    within ``support_contact_m`` of A's z_min, and B's AABB covers at least ``min_footprint_overlap`` of A's footprint.
    This is the support evidence when the surface A rests on is hidden under A in the scan (a pen in a holder, a book
    on a box). ``thing_min`` / ``thing_max`` are (T, 3) in the gravity frame."""
    a_lo, a_hi = thing_min[thing_index], thing_max[thing_index]
    others = np.arange(len(thing_min)) != thing_index
    lower = thing_min[:, 2] < a_lo[2]
    reaches = thing_max[:, 2] >= a_lo[2] - params.support_contact_m
    covers = footprint_overlap(a_lo, a_hi, thing_min, thing_max) >= params.min_footprint_overlap
    return bool(np.any(others & lower & reaches & covers))


def relation_for(
    centroid: np.ndarray,
    plane_z: float,
    top_plane: float,
    anchor_min: np.ndarray,
    anchor_max: np.ndarray,
    anchor_is_container: bool,
    params: OnInParams = OnInParams(),
) -> str:
    """ "in" if the anchor is a container, the thing's centroid is inside the anchor AABB in x and y, and the chosen
    support plane is an inner board (more than ``merge_planes_m`` below the anchor's top plane); otherwise "on"."""
    inside_xy = bool(np.all(centroid[:2] >= anchor_min[:2]) and np.all(centroid[:2] <= anchor_max[:2]))
    inner_board = plane_z < top_plane - params.merge_planes_m
    return "in" if anchor_is_container and inside_xy and inner_board else "on"


def choose_anchor(
    thing_zmin: float,
    candidates: list[tuple[int, float]],
    planes: list[np.ndarray],
    params: OnInParams = OnInParams(),
    supported: bool = True,
) -> tuple[int | None, float | None, str]:
    """Anchor choice among the candidates ``(index, overlap)`` (D-32 item 5); returns ``(index, plane_z, branch)``.

    1. "near_plane": candidates having a plane with ``-plane_tolerance_m <= gap <= max_gap_m``; the smallest ``|gap|``
       wins (ties: larger overlap).
    2. "highest_below": otherwise the candidate whose highest plane not above ``z_min + plane_tolerance_m`` is highest
       (a stack: a cup on a box on a desk goes to the desk, since the box is not an anchor). If that plane is more than
       ``max_stack_gap_m`` below the thing there is no anchor ("gap_too_large"). Without ``supported`` (an up-facing
       vertex of another instance right under the thing, ``has_support``) there is no anchor either ("unsupported"):
       wall-hung things and sheets on a cabinet front are not stacked on anything.
    3. "no_plane_below": candidates exist but all their planes are above the thing; "no_candidate": no candidates.
    """
    if not candidates:
        return None, None, "no_candidate"
    best: tuple[float, float, int, float] | None = None  # (|gap|, -overlap, anchor, plane)
    for index, overlap in candidates:
        gaps = thing_zmin - planes[index]
        ok = (gaps >= -params.plane_tolerance_m) & (gaps <= params.max_gap_m)
        if ok.any():
            j = int(np.argmin(np.abs(np.where(ok, gaps, np.inf))))
            key = (abs(float(gaps[j])), -overlap, index, float(planes[index][j]))
            best = key if best is None or key[:2] < best[:2] else best
    if best is not None:
        return best[2], best[3], "near_plane"
    below: list[tuple[float, float, int]] = []  # (plane, overlap, anchor)
    for index, overlap in candidates:
        under = planes[index][planes[index] <= thing_zmin + params.plane_tolerance_m]
        if len(under):
            below.append((float(under.max()), overlap, index))
    if not below:
        return None, None, "no_plane_below"
    plane, _, index = max(below)  # highest plane; ties: larger overlap
    if thing_zmin - plane > params.max_stack_gap_m:
        return None, None, "gap_too_large"
    if not supported:
        return None, None, "unsupported"
    return index, plane, "highest_below"


def assign_things(
    centroids: np.ndarray,
    thing_min: np.ndarray,
    thing_max: np.ndarray,
    anchor_min: np.ndarray,
    anchor_max: np.ndarray,
    anchor_is_container: np.ndarray,
    planes: list[np.ndarray],
    params: OnInParams = OnInParams(),
    floor_points: np.ndarray | None = None,
    support_points: np.ndarray | None = None,
    support_owners: np.ndarray | None = None,
) -> list[Assignment]:
    """Apply the D-32 rule to every thing. Thing arrays are (T, 3), anchor arrays (A, 3) / (A,) with one plane array
    per anchor (the last plane is its top plane), ``floor_points`` the floor vertices (F, 3) or None. Things touching
    the floor get no anchor ("on_floor"). ``support_points`` / ``support_owners`` (see ``has_support``) gate the
    "highest_below" branch; None means every thing is supported. Anchors never contain a thing's own index, so no
    self-edges can occur."""
    out = []
    for t, (c, lo, hi) in enumerate(zip(centroids, thing_min, thing_max, strict=True)):
        overlap = footprint_overlap(lo, hi, anchor_min, anchor_max) if len(anchor_min) else np.empty(0)
        candidates = [(int(i), float(overlap[i])) for i in np.flatnonzero(overlap >= params.min_footprint_overlap)]
        if floor_points is not None and touches_floor(floor_points, lo, hi, params):
            out.append(Assignment(None, None, None, None, "on_floor", candidates))
            continue
        supported = (
            support_points is None
            or support_owners is None
            or has_support(support_points, support_owners, t, lo, hi, params)
            or stacked_on_thing(t, thing_min, thing_max, params)
        )
        index, plane, branch = choose_anchor(float(lo[2]), candidates, planes, params, supported)
        if index is None or plane is None:
            out.append(Assignment(None, None, None, None, branch, candidates))
            continue
        top = float(planes[index][-1])
        is_container_anchor = bool(anchor_is_container[index])
        rel = relation_for(c, plane, top, anchor_min[index], anchor_max[index], is_container_anchor, params)
        out.append(Assignment(index, rel, plane, float(lo[2]) - plane, branch, candidates))
    return out


# ---- gravity frame -------------------------------------------------------------------------------


def rotation_to_z(normal: np.ndarray) -> np.ndarray:
    """Rotation matrix (3, 3) taking the unit vector ``normal`` to +z (Rodrigues; a half turn about x if it is -z)."""
    z = np.array([0.0, 0.0, 1.0])
    c = float(normal @ z)
    if c < -1.0 + 1e-9:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(normal, z)
    vx = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + vx + vx @ vx / (1.0 + c)


def gravity_align(
    vertices: np.ndarray,
    floor_mask: np.ndarray,
    max_tilt_deg: float = GRAVITY_TILT_DEG,
    normals: np.ndarray | None = None,
):
    """Return ``(vertices, info)``: a copy with the floor normal along +z if the floor is tilted, else ``vertices``.

    ``info`` has the fitted ``floor_normal``, its ``tilt_deg`` from +z, ``rotated`` (the tilt exceeds ``max_tilt_deg``)
    and ``rotation`` (3 x 3 list, ``rotated = vertices @ R.T``; None if not rotated). Without at least 3 floor
    vertices the frame is kept and ``floor_normal`` is None. ``normals`` (N, 3, optional) make the floor fit use
    up-facing floor vertices only (``render.floor_up_axis``).
    """
    if int(floor_mask.sum()) < 3:
        return vertices, {"floor_normal": None, "tilt_deg": None, "rotated": False, "rotation": None}
    normal = floor_up_axis(vertices, floor_mask, normals)
    tilt = float(np.degrees(np.arccos(np.clip(normal[2], -1.0, 1.0))))
    info = {"floor_normal": [float(x) for x in normal], "tilt_deg": tilt, "rotated": tilt > max_tilt_deg}
    info["rotation"] = None
    if info["rotated"]:
        rotation = rotation_to_z(normal)
        info["rotation"] = rotation.tolist()
        vertices = vertices @ rotation.T
    return vertices, info


# ---- instances and nodes -------------------------------------------------------------------------


def vertex_owners(seg_indices: np.ndarray, groups: list[dict]) -> np.ndarray:
    """Per-vertex index into ``groups`` (owner of the vertex's segment), NO_OWNER if none (first group wins)."""
    seg_ids = np.concatenate([np.asarray(g["segments"], dtype=np.int64) for g in groups] or [np.empty(0, np.int64)])
    owner = np.repeat(np.arange(len(groups)), [len(g["segments"]) for g in groups])
    order = np.argsort(seg_ids, kind="stable")
    seg_sorted, owner_sorted = seg_ids[order], owner[order]
    if len(seg_sorted) == 0:
        return np.full(len(seg_indices), NO_OWNER)
    pos = np.clip(np.searchsorted(seg_sorted, seg_indices), 0, len(seg_sorted) - 1)
    return np.where(seg_sorted[pos] == seg_indices, owner_sorted[pos], NO_OWNER)


def vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Unit vertex normals (N, 3): the sum of the area-weighted normals of the faces around each vertex."""
    v0, v1, v2 = (vertices[faces[:, k]] for k in range(3))
    face_normals = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(vertices)
    for k in range(3):
        np.add.at(normals, faces[:, k], face_normals)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


def _node(node_id: str, level: str, label: str, pts: np.ndarray, **extra) -> dict:
    """A graph node from the instance's points: centroid = mean of points (D-12), bbox_3d = AABB (D-11)."""
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    return {
        "id": node_id,
        "level": level,
        "label": label,
        "bbox_3d": {"center": [float(x) for x in (lo + hi) / 2], "size": [float(x) for x in hi - lo]},
        "centroid": [float(x) for x in pts.mean(axis=0)],
        "confidence": 1.0,
        "last_seen": None,
        **extra,
    }


def _diagnostic(thing: dict, a: Assignment, anchor_ids: list[str]) -> dict:
    """JSON-able per-thing record of the rule: label, chosen anchor, relation, gap, branch and all candidates."""
    return {
        "label": thing["label"],
        "anchor": None if a.anchor is None else anchor_ids[a.anchor],
        "relation": a.relation,
        "plane_z": a.plane_z,
        "gap": a.gap,
        "branch": a.branch,
        "candidates": [[anchor_ids[i], round(ov, 3)] for i, ov in a.candidates],
    }


def _box(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(min corner, max corner, centroid) of points."""
    return pts.min(axis=0), pts.max(axis=0), pts.mean(axis=0)


def _assign(anchors, things, anchor_boxes, thing_boxes, floor_points, support, params) -> list[Assignment]:
    """Run ``assign_things`` on the gravity-frame boxes of the anchor and thing nodes; ``support`` is the pair
    ``(points, owners)`` of ``has_support`` (or None)."""
    return assign_things(
        np.array([b[2] for b in thing_boxes]), np.array([b[0] for b in thing_boxes]),
        np.array([b[1] for b in thing_boxes]), np.array([b[0] for b in anchor_boxes]).reshape(-1, 3),
        np.array([b[1] for b in anchor_boxes]).reshape(-1, 3),
        np.array([is_container(a["anchor_class"]) for a in anchors], dtype=bool),
        [np.array(a["support_planes"]) for a in anchors], params, floor_points, *(support or (None, None)),
    )  # fmt: skip


def _up_component(normals: np.ndarray | None, gravity: dict) -> np.ndarray | None:
    """z of the vertex normals in the gravity frame (None without normals)."""
    if normals is None:
        return None
    return (normals @ np.array(gravity["rotation"]).T if gravity["rotated"] else normals)[:, 2]


def build_gt_graph_from_arrays(
    scene_id: str,
    vertices: np.ndarray,
    seg_indices: np.ndarray,
    groups: list[dict],
    params: OnInParams = OnInParams(),
    normals: np.ndarray | None = None,
) -> tuple[dict, dict[str, dict]]:
    """Ground-truth graph from mesh vertices (N, 3), per-vertex segment indices (N,), ``segGroups`` of
    segments_anno.json and optional unit vertex normals (N, 3; without them every vertex counts as up-facing).
    Returns ``(graph, diagnostics)``; diagnostics maps each thing id to its rule record (candidates, chosen plane, gap,
    branch). Node geometry stays in the input frame; planes and relations use a gravity-aligned copy. The graph is
    validated."""
    owners = vertex_owners(seg_indices, groups)
    floor = np.isin(owners, [i for i, g in enumerate(groups) if normalise_label(g["label"]) == "floor"])
    aligned, gravity = gravity_align(vertices, floor, normals=normals)
    normal_z = _up_component(normals, gravity)

    anchors, things, anchor_boxes, thing_boxes = [], [], [], []  # boxes: gravity-frame (min, max, centroid)
    up_pts, up_owner = [], []  # up-facing vertices of anchors (owner -1) and things (owner = thing index)
    for i, g in enumerate(groups):
        pts = vertices[owners == i]
        if len(pts) == 0:
            continue
        cls = anchor_class(g["label"])
        node_id, label = f"obj_{g['objectId']}", normalise_label(g["label"])
        is_thing = cls is None and is_small_thing(g["label"], pts.max(axis=0) - pts.min(axis=0))
        if cls is None and not is_thing:
            continue
        mine = owners == i
        rule_pts = aligned[mine]
        up = mine if normal_z is None else mine & (normal_z > UP_NORMAL_Z)
        up_pts.append(aligned[up])
        up_owner.append(np.full(int(up.sum()), len(things) if cls is None else NO_OWNER))
        if cls is not None:
            nz = None if normal_z is None else normal_z[owners == i]
            planes = support_planes(rule_pts[:, 2], nz, params)
            anchors.append(_node(node_id, "anchor", label, pts, anchor_class=cls, support_planes=planes.tolist()))
            anchor_boxes.append(_box(rule_pts))
        else:
            things.append(_node(node_id, "thing", label, pts, raw_label=g["label"]))
            thing_boxes.append(_box(rule_pts))

    place = _node("place", "place", scene_id, vertices)
    place["bbox_3d"] = None
    room = _node("room_0", "room", "room", vertices)
    edges = [{"source": "place", "target": "room_0", "type": "hierarchy"}]
    edges += [{"source": "room_0", "target": a["id"], "type": "hierarchy"} for a in anchors]

    diagnostics: dict[str, dict] = {}
    if things:
        anchor_ids = [a["id"] for a in anchors]
        support = (np.concatenate(up_pts), np.concatenate(up_owner))
        result = _assign(anchors, things, anchor_boxes, thing_boxes, aligned[floor], support, params)
        for thing, a in zip(things, result, strict=True):
            diagnostics[thing["id"]] = _diagnostic(thing, a, anchor_ids)
            if a.anchor is not None and a.relation is not None:
                edges.append({"source": anchor_ids[a.anchor], "target": thing["id"], "type": a.relation})

    graph = {"scene_id": scene_id, "gravity": gravity, "nodes": [place, room, *anchors, *things], "edges": edges}
    validate_graph(graph)
    return graph, diagnostics


def build_gt_graph(scene_dir: str | Path, params: OnInParams = OnInParams()) -> tuple[dict, dict[str, dict]]:
    """Ground-truth graph of the scene folder ``<data>/data/<scene>`` (needs open3d to read the mesh).

    Returns ``(graph, diagnostics)`` as ``build_gt_graph_from_arrays``.
    """
    scene_dir = Path(scene_dir)
    paths = scene_paths(scene_dir.parent, scene_dir.name)
    vertices, faces, _ids, _labels = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
    seg = np.asarray(json.loads(paths.segments.read_text())["segIndices"], dtype=np.int64)
    groups = json.loads(paths.segments_anno.read_text())["segGroups"]
    return build_gt_graph_from_arrays(scene_dir.name, vertices, seg, groups, params, vertex_normals(vertices, faces))
