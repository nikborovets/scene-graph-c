"""The controlled update benchmark (D-3, reporting R-8): a removal sampler and a scorer.

Protocol: remove a fraction of the thing nodes from the ground-truth graph GT (giving G'), let a pipeline insert
things into G' (giving ``g_out``), then score how many of the removed things came back and where they were attached.
Everything here works on graph dicts (see :mod:`scene_graph_c.graph`); no data and no models are involved.

Conventions
-----------
* Distances are Euclidean distances between node ``centroid`` values (D-12), in metres.
* A *removed* thing is a GT thing node whose id is in ``removed_ids``. An *inserted* thing is a thing node of
  ``g_out`` whose id is not in ``g_prime``. Things that remained in G' are never scored, only used to tell
  duplicates from other false positives.
* Labels: GT and predicted labels both go through ``classes.normalise_label``; ``label_map`` (prompt vocabulary -> GT
  class; keys and values are normalised too) is applied to predicted labels only. A map key that is itself a GT thing
  class present in ``gt`` (and not mapped to itself) is ambiguous and raises ``ValueError``.
* ``gt_class_map`` (normalised raw GT label -> vocabulary class, ``classes.load_gt_class_map``) is applied to the GT
  labels of removed and remaining things after ``normalise_label``, for a real segmenter whose labels are vocabulary
  classes. A GT label that is not a key stays as it is, so it can never equal a vocabulary prediction: such a thing is
  *out of vocabulary* and can only be found class-agnostically. ``in_vocab_labels`` (default: the keys of
  ``gt_class_map``) says which normalised GT labels are in the vocabulary; the oracle segmenter uses it without the map.
  Every mode reports ``n_removed_in_vocab``, ``tp_in_vocab`` and ``recall_in_vocab`` (in-vocabulary TPs over
  in-vocabulary removed things; ``recall`` itself stays over all removed things, also class-agnostically). Without both
  arguments every thing is in vocabulary.
* ``class_merges`` (source class -> scored class, ``classes.load_class_merges``: ``mug`` -> ``cup``) is applied to the
  predicted labels, before ``label_map`` (default: none). A real segmenter's labels are already merged at
  ``segdet.convert_frame`` (``SegDetParams.class_merges``), so the pipeline does not need it; it makes the scorer
  merge-aware for labels that were not. The GT side gets the same merge through ``gt_class_map`` (which already holds
  it), so a mug-labelled detection matches a cup GT thing and the other way round.
* Class-aware matching requires equal classes (after the above); class-agnostic matching ignores labels. A pair is
  allowed only if its distance is at most ``tau`` (plus 1e-9 m for float noise).
* Matching is one-to-one and maximises the number of matched pairs first, then minimises the total distance
  (Hungarian algorithm; disallowed pairs get a prohibitive cost and are dropped afterwards). Nodes are processed in
  sorted-id order, so the score does not depend on the node order in the dicts.
* Parents: the parent set of a thing is the set of ``(anchor_id, type)`` for edges ``anchor -> thing`` of type
  ``on`` / ``in``. For a TP whose removed GT thing has a parent, the anchor is *type-agnostic* correct if the predicted
  and GT parent sets share an anchor id, and *type-aware* correct if they share an ``(anchor_id, type)`` pair. For a TP
  whose GT thing has no parent, the prediction is correct iff it has no parent either. A predicted thing with more
  than one parent edge is always wrong (counted in ``n_multi_parent``, over inserted things). Main denominators are
  the TPs and all removed things ``|R|`` (an unmatched removed thing is wrong); the ``*_with_parent`` fields restrict
  both to removed things that have a GT parent.
* FP breakdown, checked in this order, with classes compared as above and in both matching modes: duplicate = same
  class as, and within ``gate_g`` of, a thing node that remained in G'; fragment = same class as, and within ``tau``
  of, a removed thing that was matched in this mode; other. Duplicate takes precedence over fragment when both hold.
* The removal sampler removes ``floor(f * n + 0.5)`` things (round half up, not Python's banker's rounding).
* Only inserted things are scored. The nodes remaining from G' are not scored: if a pipeline moves or relabels one
  (for instance by absorbing a removed thing through association) the removed thing is an FN, but nothing penalises
  the moved node.
* Size groups use the GT AABB volume ``prod(bbox_3d.size)`` (0 if the box is null): small < e1 <= medium < e2 <= large.
  The edges are required; compute them once with :func:`size_edges_from_graphs` over the GT graphs of all chosen scenes
  and freeze them.
* Undefined ratios (zero denominator) are ``None``, never 0.0. F1 is ``2 tp / (n_inserted + n_removed)``, so it is
  0.0 when the pipeline inserted nothing but something was removed, and ``None`` only if both counts are zero.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np

from .classes import gt_class, normalise_label, scored_class
from .graph import validate_graph

try:  # scipy is a dependency of the server image only, not of the laptop environment
    from scipy.optimize import linear_sum_assignment as _scipy_lsa  # ty: ignore[import-not-found]
except ImportError:  # pragma: no cover - depends on the environment
    _scipy_lsa = None

DEFAULT_TAUS = (0.1, 0.25, 0.5)
DEFAULT_GATE_G = 0.25  # metres; placeholder for the D-9 gate, which is set on the development scene
PARENT_EDGE_TYPES = ("on", "in")
SIZE_GROUPS = ("small", "medium", "large")
_FORBIDDEN = 1e6  # cost of a disallowed pair; far above any sum of real costs
_EPS = 1e-9


# ---------------------------------------------------------------- removal sampler


def thing_ids(graph: dict) -> list[str]:
    """Sorted ids of the thing nodes of ``graph``."""
    return sorted(n["id"] for n in graph["nodes"] if n["level"] == "thing")


def sample_removal(gt: dict, fraction: float, seed: int) -> tuple[dict, list[str]]:
    """Remove ``floor(fraction * #things + 0.5)`` thing nodes, chosen with ``numpy.random.default_rng(seed)``.

    The candidates are the sorted thing ids, so the result depends only on the graph content and the seed. The edges
    of removed nodes are removed with them; anchors, rooms and all other nodes stay. ``gt`` is not modified.
    Returns ``(g_prime, removed_ids)`` with ``removed_ids`` sorted.
    """
    if not 0 <= fraction <= 1:
        raise ValueError(f"fraction must be in [0, 1], got {fraction}")
    validate_graph(gt)
    ids = thing_ids(gt)
    k = math.floor(fraction * len(ids) + 0.5)
    rng = np.random.default_rng(seed)
    chosen = rng.choice(len(ids), size=k, replace=False) if k else []
    removed = sorted(ids[int(i)] for i in chosen)
    gone = set(removed)
    g_prime = copy.deepcopy(gt)
    g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] not in gone]
    g_prime["edges"] = [e for e in g_prime["edges"] if e["source"] not in gone and e["target"] not in gone]
    validate_graph(g_prime)
    return g_prime, removed


# ---------------------------------------------------------------- assignment


def _hungarian_min(cost: list[list[float]]) -> list[tuple[int, int]]:
    """Exact minimum-cost assignment of a rectangular matrix (potentials method, O(n^2 m)); pure Python.

    Every row (or column, if there are more rows than columns) gets exactly one partner. Returns ``(row, col)`` pairs.
    """
    n, m = len(cost), len(cost[0]) if cost else 0
    if n == 0 or m == 0:
        return []
    if n > m:
        return [(i, j) for j, i in _hungarian_min([list(col) for col in zip(*cost, strict=True)])]
    u, v = [0.0] * (n + 1), [0.0] * (m + 1)
    p, way = [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [math.inf] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], math.inf, 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j], way[j] = cur, j0
                if minv[j] < delta:
                    delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    return [(p[j] - 1, j - 1) for j in range(1, m + 1) if p[j]]


def assign(cost: np.ndarray, allowed: np.ndarray) -> list[tuple[int, int]]:
    """One-to-one matching on ``cost`` (rows x cols) restricted to ``allowed`` pairs.

    Maximises the number of matched pairs, then minimises the total cost. Uses ``scipy.optimize.linear_sum_assignment``
    when scipy is installed and an exact pure-Python Hungarian algorithm otherwise (same optimum).
    """
    if cost.size == 0:
        return []
    full = np.where(allowed, cost, _FORBIDDEN)
    if _scipy_lsa is not None:
        rows, cols = _scipy_lsa(full)
        pairs = list(zip(rows.tolist(), cols.tolist(), strict=True))
    else:
        pairs = _hungarian_min(full.tolist())
    return sorted((i, j) for i, j in pairs if allowed[i, j])


# ---------------------------------------------------------------- helpers


def _parents(graph: dict) -> dict[str, set[tuple[str, str]]]:
    """Map thing id -> set of ``(anchor_id, edge_type)`` over its incoming ``on`` / ``in`` edges."""
    out: dict[str, set[tuple[str, str]]] = {}
    for e in graph["edges"]:
        if e["type"] in PARENT_EDGE_TYPES:
            out.setdefault(e["target"], set()).add((e["source"], e["type"]))
    return out


def thing_parents(graph: dict) -> dict[str, set[tuple[str, str]]]:
    """Public name of :func:`_parents`: thing id -> set of ``(anchor_id, edge_type)``."""
    return _parents(graph)


def anchor_verdict(gt_parents: set[tuple[str, str]], out_parents: set[tuple[str, str]]) -> tuple[bool, bool]:
    """``(type_agnostic_ok, type_aware_ok)`` of one TP (module doc, "Parents"); several predicted parents: wrong."""
    if len(out_parents) > 1:
        return False, False
    if not gt_parents:
        return not out_parents, not out_parents
    return bool({a for a, _ in gt_parents} & {a for a, _ in out_parents}), bool(gt_parents & out_parents)


def _volume(node: dict) -> float:
    box = node["bbox_3d"]
    return float(np.prod(box["size"])) if box else 0.0


def size_group(volume: float, size_edges: tuple[float, float]) -> str:
    """Name of the size group of a GT AABB ``volume`` for the two thresholds ``size_edges``."""
    if volume < size_edges[0]:
        return SIZE_GROUPS[0]
    return SIZE_GROUPS[1] if volume < size_edges[1] else SIZE_GROUPS[2]


def tercile_edges(volumes: list[float]) -> tuple[float, float]:
    """The 1/3 and 2/3 quantiles of ``volumes`` (the default size-group edges)."""
    if not volumes:
        return (0.0, 0.0)
    lo, hi = np.quantile(volumes, [1 / 3, 2 / 3])
    return (float(lo), float(hi))


def size_edges_from_graphs(gt_graphs: list[dict]) -> tuple[float, float]:
    """Terciles of the thing AABB volume over all things of ``gt_graphs`` (compute once, then freeze)."""
    volumes = [_volume(n) for g in gt_graphs for n in g["nodes"] if n["level"] == "thing"]
    return tercile_edges(volumes)


def _ratio(num: float, den: float) -> float | None:
    """``num / den``, or None if the denominator is zero (undefined)."""
    return num / den if den else None


def _stats(values: list[float]) -> dict:
    if not values:
        return {"mean": None, "median": None, "p90": None}
    arr = np.asarray(values, dtype=float)
    return {"mean": float(arr.mean()), "median": float(np.median(arr)), "p90": float(np.percentile(arr, 90))}


def _prf(tp: int, n_pred: int, n_gt: int) -> dict:
    return {"precision": _ratio(tp, n_pred), "recall": _ratio(tp, n_gt), "f1": _ratio(2 * tp, n_pred + n_gt)}


def _anchor_accuracy(removed, inserted, pairs, gt_parents, out_parents) -> dict:
    """Anchor accuracy of the TPs (module docstring, "Parents")."""
    has_parent = [bool(gt_parents.get(n["id"])) for n in removed]
    agn_ok = aware_ok = agn_wp = aware_wp = n_multi = 0
    for i, j in pairs:
        gt_p, out_p = gt_parents.get(removed[i]["id"], set()), out_parents.get(inserted[j]["id"], set())
        if len(out_p) > 1:
            n_multi += 1
            continue
        if not gt_p:
            agn_ok += not out_p
            aware_ok += not out_p
            continue
        agn = bool({a for a, _ in gt_p} & {a for a, _ in out_p})
        aware = bool(gt_p & out_p)
        agn_ok, aware_ok = agn_ok + agn, aware_ok + aware
        agn_wp, aware_wp = agn_wp + agn, aware_wp + aware
    n_rem, tp = len(removed), len(pairs)
    n_with_parent = sum(has_parent)
    tp_with_parent = sum(has_parent[i] for i, _ in pairs)
    return {
        "n_removed_with_parent": n_with_parent,
        "n_tp_with_parent": tp_with_parent,
        "n_multi_parent_tp": n_multi,
        "type_agnostic_over_tp": _ratio(agn_ok, tp),
        "type_aware_over_tp": _ratio(aware_ok, tp),
        "type_agnostic_over_removed": _ratio(agn_ok, n_rem),
        "type_aware_over_removed": _ratio(aware_ok, n_rem),
        "type_agnostic_over_tp_with_parent": _ratio(agn_wp, tp_with_parent),
        "type_aware_over_tp_with_parent": _ratio(aware_wp, tp_with_parent),
        "type_agnostic_over_removed_with_parent": _ratio(agn_wp, n_with_parent),
        "type_aware_over_removed_with_parent": _ratio(aware_wp, n_with_parent),
    }


# ---------------------------------------------------------------- scoring of one (tau, mode)


def _score_mode(
    removed: list[dict],
    inserted: list[dict],
    remaining: list[dict],
    gt_parents: dict,
    out_parents: dict,
    tau: float,
    gate_g: float,
    classes: tuple[list[str], list[str], list[str]],
    class_aware: bool,
    size_edges: tuple[float, float],
    in_vocab: list[bool] | None = None,
) -> dict:
    """Score one tau in one matching mode. Inputs are the node lists, each sorted by id."""
    rc = np.array([n["centroid"] for n in removed], dtype=float).reshape(-1, 3)
    ic = np.array([n["centroid"] for n in inserted], dtype=float).reshape(-1, 3)
    dist = np.linalg.norm(rc[:, None, :] - ic[None, :, :], axis=2)
    gt_cls, pred_cls, remaining_cls = classes
    same_cls = np.array([[g == p for p in pred_cls] for g in gt_cls], dtype=bool).reshape(len(removed), len(inserted))
    allowed = dist <= tau + _EPS
    if class_aware:
        allowed &= same_cls
    pairs = assign(dist, allowed)
    matched_gt = {i for i, _ in pairs}
    matched_pred = {j for _, j in pairs}

    tp, n_rem, n_ins = len(pairs), len(removed), len(inserted)
    errors = [float(dist[i, j]) for i, j in pairs]

    # false positives
    remaining_xyz = np.array([n["centroid"] for n in remaining], dtype=float).reshape(-1, 3)
    fp = {"duplicate": 0, "fragment": 0, "other": 0}
    for j in range(n_ins):
        if j in matched_pred:
            continue
        d_rem = np.linalg.norm(remaining_xyz - ic[j], axis=1)
        if any(c == pred_cls[j] and d <= gate_g + _EPS for c, d in zip(remaining_cls, d_rem, strict=True)):
            fp["duplicate"] += 1
        elif any(i in matched_gt and gt_cls[i] == pred_cls[j] and dist[i, j] <= tau + _EPS for i in range(n_rem)):
            fp["fragment"] += 1
        else:
            fp["other"] += 1

    flags = in_vocab if in_vocab is not None else [True] * n_rem
    n_in_vocab = sum(flags)
    tp_in_vocab = sum(flags[i] for i, _ in pairs)
    return {
        "tp": tp,
        "fp": n_ins - tp,
        "fn": n_rem - tp,
        **_prf(tp, n_ins, n_rem),
        "n_removed_in_vocab": n_in_vocab,
        "tp_in_vocab": tp_in_vocab,
        "recall_in_vocab": _ratio(tp_in_vocab, n_in_vocab),
        "centroid_error": _stats(errors),
        "anchor_accuracy": _anchor_accuracy(removed, inserted, pairs, gt_parents, out_parents),
        "fp_breakdown": fp,
        "per_class": _per_class(gt_cls, pred_cls, pairs),
        "per_size": _per_size(removed, pairs, errors, size_edges),
    }


def _per_class(gt_cls: list[str], pred_cls: list[str], pairs: list[tuple[int, int]]) -> dict:
    """Per class: recall side counted by GT class, precision side by (mapped) predicted class."""
    table: dict[str, dict] = {}
    for c in sorted(set(gt_cls) | set(pred_cls)):
        tp_gt = sum(gt_cls[i] == c for i, _ in pairs)
        tp_pred = sum(pred_cls[j] == c for _, j in pairs)
        n_gt, n_pred = gt_cls.count(c), pred_cls.count(c)
        table[c] = {
            "n_removed": n_gt,
            "n_inserted": n_pred,
            "tp_by_gt_class": tp_gt,
            "tp_by_pred_class": tp_pred,
            "recall": _ratio(tp_gt, n_gt),
            "precision": _ratio(tp_pred, n_pred),
        }
    return table


def _per_size(removed: list[dict], pairs: list[tuple[int, int]], errors: list[float], edges: tuple[float, float]):
    """Per size group of the GT volume: removed count, recall and mean centroid error over its TPs."""
    groups = [size_group(_volume(n), edges) for n in removed]
    table = {}
    for g in SIZE_GROUPS:
        n = groups.count(g)
        errs = [e for (i, _), e in zip(pairs, errors, strict=True) if groups[i] == g]
        table[g] = {
            "n_removed": n,
            "tp": len(errs),
            "recall": _ratio(len(errs), n),
            "centroid_error_mean": float(np.mean(errs)) if errs else None,
        }
    return table


# ---------------------------------------------------------------- public scorer


def _normalised_label_map(label_map: dict[str, str] | None, gt: dict) -> dict[str, str]:
    """Normalise a prompt-vocabulary -> GT-class map; reject keys that are GT thing classes of ``gt``."""
    mapping = {normalise_label(k): normalise_label(v) for k, v in (label_map or {}).items()}
    gt_classes = {normalise_label(n["label"]) for n in gt["nodes"] if n["level"] == "thing"}
    ambiguous = sorted(k for k, v in mapping.items() if k in gt_classes and k != v)
    if ambiguous:
        raise ValueError(f"label_map keys that are GT classes present in gt (ambiguous): {ambiguous}")
    return mapping


def _check_size_edges(size_edges: tuple[float, float]) -> tuple[float, float]:
    lo, hi = float(size_edges[0]), float(size_edges[1])
    if lo > hi:
        raise ValueError(f"size_edges must be increasing, got {size_edges}")
    return lo, hi


def score(
    gt: dict,
    removed_ids: list[str],
    g_prime: dict,
    g_out: dict,
    size_edges: tuple[float, float],
    taus: tuple[float, ...] = DEFAULT_TAUS,
    gate_g: float = DEFAULT_GATE_G,
    label_map: dict[str, str] | None = None,
    gt_class_map: dict[str, str] | None = None,
    in_vocab_labels: set[str] | frozenset[str] | None = None,
    class_merges: Any = None,  # dict[str, str] | None; Any keeps a ``score(**mixed_dict)`` caller type-checking
) -> dict:
    """Score the things a pipeline inserted into ``g_prime`` against the removed GT things (conventions: module doc).

    ``size_edges`` are two required GT AABB volume thresholds (m^3), see :func:`size_edges_from_graphs`.
    ``label_map`` maps prompt-vocabulary labels to GT classes (identity if None). ``gt_class_map`` and
    ``in_vocab_labels`` are described in the module docstring (vocabulary classes on the GT side, in-vocabulary recall).
    Returns a JSON-serialisable dict::

        {"n_removed", "n_inserted", "ratio_inserted_removed", "n_multi_parent", "gate_g", "size_edges",
         "by_tau": {"0.1": {"class_aware": M, "class_agnostic": M}, ...}}

    where each ``M`` has ``tp, fp, fn, precision, recall, f1, centroid_error{mean,median,p90}, anchor_accuracy{...},
    fp_breakdown{duplicate,fragment,other}, per_class{class: {...}}, per_size{small|medium|large: {...}}``.
    Undefined ratios are None. ``n_multi_parent`` counts inserted things with more than one parent edge.
    """
    for graph in (gt, g_prime, g_out):
        validate_graph(graph)
    edges = _check_size_edges(size_edges)
    mapping = _normalised_label_map(label_map, gt)
    gt_nodes = {n["id"]: n for n in gt["nodes"]}
    unknown = [i for i in removed_ids if i not in gt_nodes or gt_nodes[i]["level"] != "thing"]
    if unknown:
        raise ValueError(f"removed ids that are not GT things: {unknown}")
    removed = [gt_nodes[i] for i in sorted(set(removed_ids))]
    prime_ids = {n["id"] for n in g_prime["nodes"]}
    inserted = sorted((n for n in g_out["nodes"] if n["level"] == "thing" and n["id"] not in prime_ids), key=_id)
    remaining = sorted((n for n in g_prime["nodes"] if n["level"] == "thing"), key=_id)

    gt_par, out_par = _parents(gt), _parents(g_out)
    gt_cls = [gt_class(n["label"], gt_class_map) for n in removed]
    pred_cls = [mapping.get(c, c) for c in (scored_class(n["label"], class_merges) for n in inserted)]
    remaining_cls = [gt_class(n["label"], gt_class_map) for n in remaining]  # GT classes: label_map never applies
    classes = (gt_cls, pred_cls, remaining_cls)
    vocab = (
        set(in_vocab_labels)
        if in_vocab_labels is not None
        else (set(gt_class_map) if gt_class_map is not None else None)
    )
    in_vocab = None if vocab is None else [normalise_label(n["label"]) in vocab for n in removed]
    by_tau = {}
    for tau in taus:
        by_tau[f"{tau:g}"] = {
            mode: _score_mode(
                removed, inserted, remaining, gt_par, out_par, tau, gate_g, classes, aware, edges, in_vocab
            )
            for mode, aware in (("class_aware", True), ("class_agnostic", False))
        }
    return {
        "n_removed": len(removed),
        "n_inserted": len(inserted),
        "ratio_inserted_removed": _ratio(len(inserted), len(removed)),
        "n_multi_parent": sum(len(out_par.get(n["id"], ())) > 1 for n in inserted),
        "gate_g": gate_g,
        "size_edges": list(edges),
        "by_tau": by_tau,
    }


def _id(node: dict) -> str:
    return node["id"]
