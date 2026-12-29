"""Insertion of fused objects into G' (the output graph ``g_out`` of the controlled update benchmark, D-3).

Conventions
    * An object without a node in G' becomes a new thing node ``pred_<k>``: ``label`` the object's class,
      ``centroid`` the mean of its points (D-12), ``bbox_3d`` its world AABB (D-11), ``confidence`` the mean detection
      score, ``last_seen`` the last frame it was seen in (D-14), plus ``n_detections``. ``k`` counts up from 0 over
      the inserted objects in input order and skips ids already used in G'. If it has a parent, one edge
      ``anchor -> pred_k`` of type ``on`` / ``in`` is added.
    * An object matched to an existing thing node creates no node; the node's ``last_seen`` becomes the maximum of its
      old value (null counts as none) and the object's last frame. Nothing else of the node changes.
    * ``g_prime`` is never modified; ``g_out`` is a validated deep copy.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from scene_graph_c.graph import validate_graph

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scene_graph_c.association import Match
    from scene_graph_c.fusion import FusedObject
    from scene_graph_c.relation import Parent


def pred_node(node_id: str, obj: FusedObject) -> dict:
    """The thing node of a fused object (convention in the module doc)."""
    lo, hi = obj.bbox
    return {
        "id": node_id,
        "level": "thing",
        "label": obj.label,
        "bbox_3d": {"center": [float(x) for x in (lo + hi) / 2], "size": [float(x) for x in hi - lo]},
        "centroid": [float(x) for x in obj.centroid],
        "confidence": float(obj.score),
        "last_seen": int(max(obj.frames)),
        "n_detections": int(obj.n_detections),
    }


def insert(
    g_prime: dict,
    unmatched: Sequence[FusedObject],
    parents: Sequence[Parent],
    matches: Sequence[tuple[FusedObject, str] | Match] = (),
    objects: Sequence[FusedObject] | None = None,
) -> dict:
    """``g_out``: ``g_prime`` plus a node and a parent edge for each unmatched object, and ``last_seen`` updates.

    ``parents[i]`` is the parent of ``unmatched[i]``. ``matches`` are the matched objects, either as
    ``(object, node_id)`` pairs or as ``association.Match`` records (then ``objects``, the list the match indices
    refer to, is required).
    """
    if len(parents) != len(unmatched):
        raise ValueError(f"{len(parents)} parents for {len(unmatched)} unmatched objects")
    g_out = copy.deepcopy(g_prime)
    nodes = {n["id"]: n for n in g_out["nodes"]}
    for obj, node_id in (_pair(m, objects) for m in matches):
        node = nodes[node_id]
        node["last_seen"] = max(int(max(obj.frames)), -1 if node.get("last_seen") is None else int(node["last_seen"]))
    k = 0
    for obj, parent in zip(unmatched, parents, strict=True):
        while f"pred_{k}" in nodes:
            k += 1
        node = pred_node(f"pred_{k}", obj)
        g_out["nodes"].append(node)
        nodes[node["id"]] = node
        if parent.anchor_id is not None and parent.relation is not None:
            g_out["edges"].append({"source": parent.anchor_id, "target": node["id"], "type": parent.relation})
    validate_graph(g_out)
    return g_out


def _pair(match: tuple[FusedObject, str] | Match, objects: Sequence[FusedObject] | None) -> tuple[FusedObject, str]:
    """``(object, node_id)`` of a match given as a pair or as an ``association.Match``."""
    if isinstance(match, tuple):
        return match
    if objects is None:
        raise ValueError("matches given as Match records need the object list (objects=...)")
    return objects[match.object_index], match.node_id
