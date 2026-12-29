"""Stage [6]: association of fused objects with the thing nodes of G' (D-9, R-4).

A fused object may be a thing that is already in G' (it must then update that node) or a new one (it is inserted).
The cost of a pair is ``d / g`` if the classes agree and the centroid distance ``d`` is at most the gate ``g``;
any other pair is forbidden. The assignment is one-to-one and is solved by ``benchmark.assign``, the same solver as
the benchmark scorer: it maximises the number of matched pairs first, then minimises the total cost.

Conventions
    * Distances are between the object ``centroid`` and the node ``centroid`` (D-12), metres, world frame.
    * Classes: ``classes.normalise_label`` of both sides. ``synonyms`` (prompt vocabulary -> GT class) is applied to the
      object's label only, with keys and values normalised too, as ``benchmark.score`` does with ``label_map``.
    * ``gt_class_map`` (``classes.load_gt_class_map``) maps the node labels to vocabulary classes, so that a real
      segmenter's classes are compared with the GT classes of the nodes (``benchmark.score`` does the same); a node
      label that is not in the map is unchanged and can never equal a vocabulary class. The map also applies the
      vocabulary's ``class_merges`` (mug -> cup). The object side gets the same merge only if ``class_merges`` is passed
      (before ``synonyms``; default none): a real segmenter's labels are already merged at ``segdet.convert_frame``.
    * Candidates are all thing nodes of G' (not restricted by the predicted anchor).
    * Visual embedding (D-9, R-5; analysis variant of notebook 09): with ``EmbeddingTerm`` given, a pair whose object
      and node both have an embedding costs ``d / g + weight * (1 - cos)`` and is forbidden if ``cos < min_cos``; a
      pair where either side has no embedding keeps the class-and-position cost and is never vetoed. Embeddings are
      L2-normalised CLIP vectors, so ``cos`` is their dot product. The class gate and the centroid gate stay as they
      are: the embedding can only veto or re-rank pairs that class and position allow.
    * Same-place rule (:func:`hold_back`, off in the frozen settings, notebook 17): an unmatched object is not inserted
      if a thing of another class that is still in G' is at the same place. It is most likely that thing under a wrong
      name. Classes are compared as in the association. A held-back object changes nothing in the graph.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np

from scene_graph_c.benchmark import DEFAULT_GATE_G, assign
from scene_graph_c.classes import gt_class, normalise_label, scored_class

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scene_graph_c.fusion import FusedObject


@dataclass(frozen=True)
class Match:
    """A fused object (index into the object list) matched to the thing node ``node_id`` of G'."""

    object_index: int
    node_id: str
    distance: float  # m
    cos: float | None = None  # embedding cosine of the pair (embedding term on and both sides embedded), else None


@dataclass(frozen=True)
class Association:
    """Result of ``associate``: matched pairs and the indices of the objects without a node (to be inserted)."""

    matches: list[Match]
    unmatched: list[int]
    embedding: dict | None = None  # statistics of the embedding term (``associate`` with ``embedding``), else None
    # objects taken out of ``unmatched`` by ``hold_back``, each with the nearest node that did it; None: rule not used
    held_back: list[Match] | None = None

    @property
    def not_inserted(self) -> set[int]:
        """Indices of the objects that get no new node: matched or held back."""
        return {m.object_index for m in (*self.matches, *(self.held_back or ()))}


@dataclass(frozen=True)
class EmbeddingTerm:
    """Inputs of the embedding term: ``objects`` (N, D) with NaN rows for objects without an embedding, ``nodes``
    node id -> (D,) vector (nodes without one are absent), ``weight`` and ``min_cos`` (-1 = no veto)."""

    objects: np.ndarray
    nodes: dict[str, np.ndarray]
    weight: float
    min_cos: float


def class_of(label: str, synonyms: dict[str, str] | None = None, class_merges: dict[str, str] | None = None) -> str:
    """Normalised class of a predicted label after the class merges and the optional synonym map (all normalised)."""
    cls = scored_class(label, class_merges)
    mapping = {normalise_label(k): normalise_label(v) for k, v in (synonyms or {}).items()}
    return mapping.get(cls, cls)


def cost_matrix(
    obj_classes: Sequence[str],
    obj_centroids: np.ndarray,
    node_classes: Sequence[str],
    node_centroids: np.ndarray,
    gate: float = DEFAULT_GATE_G,
) -> tuple[np.ndarray, np.ndarray]:
    """``(cost, allowed)`` of shape (objects, nodes): cost d / gate, allowed iff same class and d <= gate."""
    if len(obj_classes) == 0 or len(node_classes) == 0:
        return np.zeros((len(obj_classes), len(node_classes))), np.zeros((len(obj_classes), len(node_classes)), bool)
    dist = np.linalg.norm(np.asarray(obj_centroids)[:, None, :] - np.asarray(node_centroids)[None, :, :], axis=2)
    same = np.array(obj_classes)[:, None] == np.array(node_classes)[None, :]
    return dist / gate, same & (dist <= gate)


def associate(
    objects: Sequence[FusedObject],
    g_prime: dict,
    gate: float = DEFAULT_GATE_G,
    synonyms: dict[str, str] | None = None,
    gt_class_map: dict[str, str] | None = None,
    class_merges: dict[str, str] | None = None,
    embedding: EmbeddingTerm | None = None,
) -> Association:
    """Match ``objects`` to the thing nodes of ``g_prime`` (module doc); nodes are taken in sorted-id order."""
    nodes = sorted((n for n in g_prime["nodes"] if n["level"] == "thing"), key=lambda n: n["id"])
    cost, allowed = cost_matrix(
        [class_of(o.label, synonyms, class_merges) for o in objects],
        np.array([o.centroid for o in objects]).reshape(-1, 3),
        [gt_class(n["label"], gt_class_map) for n in nodes],
        np.array([n["centroid"] for n in nodes]).reshape(-1, 3),
        gate,
    )
    dist = cost * gate
    if embedding is None:
        pairs = assign(cost, allowed)
        matches = [Match(i, nodes[j]["id"], float(dist[i, j])) for i, j in pairs]
        matched = {m.object_index for m in matches}
        return Association(matches, [i for i in range(len(objects)) if i not in matched])
    cos = embedding_cosines(embedding, len(objects), [n["id"] for n in nodes])
    both = ~np.isnan(cos)
    veto = allowed & both & (cos < embedding.min_cos)
    cost_e = np.where(both, cost + embedding.weight * (1.0 - np.nan_to_num(cos)), cost)
    pairs = assign(cost_e, allowed & ~veto)
    matches = [Match(i, nodes[j]["id"], float(dist[i, j]), float(cos[i, j]) if both[i, j] else None) for i, j in pairs]
    matched = {m.object_index for m in matches}
    plain = {i: j for i, j in assign(cost, allowed)}
    now = {i: j for i, j in pairs}
    stats = {
        "weight": embedding.weight,
        "min_cos": embedding.min_cos,
        "n_objects_embedded": int((~np.isnan(embedding.objects).any(axis=1)).sum()) if len(objects) else 0,
        "n_nodes": len(nodes),
        "n_nodes_embedded": sum(n["id"] in embedding.nodes for n in nodes),
        "n_pairs_allowed": int(allowed.sum()),
        "n_pairs_allowed_embedded": int((allowed & both).sum()),
        "n_pairs_vetoed": int(veto.sum()),
        # decisions that differ from the association without the embedding term
        "matched_now_inserted": sorted(int(objects[i].id) for i in plain if i not in now),
        "inserted_now_matched": sorted(int(objects[i].id) for i in now if i not in plain),
        "node_changed": sorted(int(objects[i].id) for i in now if i in plain and plain[i] != now[i]),
        # every class-and-gate-allowed pair: [object id, node id, cos or None, distance m, vetoed] (diagnostics)
        "allowed_pairs": [
            [
                int(objects[i].id),
                nodes[j]["id"],
                round(float(cos[i, j]), 4) if both[i, j] else None,
                round(float(dist[i, j]), 4),
                bool(veto[i, j]),
            ]
            for i, j in zip(*np.nonzero(allowed), strict=True)
        ],
    }
    return Association(matches, [i for i in range(len(objects)) if i not in matched], stats)


def hold_back(
    association: Association,
    objects: Sequence[FusedObject],
    g_prime: dict,
    max_dist: float,
    synonyms: dict[str, str] | None = None,
    gt_class_map: dict[str, str] | None = None,
) -> Association:
    """``association`` without the unmatched objects that have a thing of another class of ``g_prime`` within
    ``max_dist`` metres (centroid to centroid); these are listed in ``held_back`` (module doc)."""
    nodes = sorted((n for n in g_prime["nodes"] if n["level"] == "thing"), key=lambda n: n["id"])
    held = []
    for i in association.unmatched:
        cls = class_of(objects[i].label, synonyms)
        near = [
            (float(np.linalg.norm(np.asarray(n["centroid"], dtype=float) - objects[i].centroid)), n["id"])
            for n in nodes
            if gt_class(n["label"], gt_class_map) != cls
        ]
        if near and min(near)[0] <= max_dist:
            dist, node_id = min(near)
            held.append(Match(i, node_id, dist))
    out = {m.object_index for m in held}
    return replace(association, unmatched=[i for i in association.unmatched if i not in out], held_back=held)


def embedding_cosines(embedding: EmbeddingTerm, n_objects: int, node_ids: Sequence[str]) -> np.ndarray:
    """(objects, nodes) cosines of the L2-normalised embeddings; NaN where either side has no embedding."""
    if n_objects == 0 or len(node_ids) == 0:
        return np.zeros((n_objects, len(node_ids)))
    obj = np.asarray(embedding.objects, dtype=np.float64).reshape(n_objects, -1)
    dim = obj.shape[1]
    node = np.full((len(node_ids), dim), np.nan)
    for j, nid in enumerate(node_ids):
        v = embedding.nodes.get(nid)
        if v is not None:
            node[j] = v
    return obj @ node.T  # NaN propagates from missing rows
