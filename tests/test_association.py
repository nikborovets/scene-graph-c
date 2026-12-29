"""Tests of the gated one-to-one association of fused objects with the thing nodes of G'."""

from __future__ import annotations

import numpy as np
import pytest

from scene_graph_c.association import associate, class_of, cost_matrix, hold_back
from scene_graph_c.fusion import FusedObject


def obj(label: str, centroid, index: int = 0) -> FusedObject:
    c = np.asarray(centroid, dtype=float)
    return FusedObject(index, label, (c + [[0, 0, 0]]).astype(np.float32), c, np.stack([c, c]), 3, (0, 1, 2), 0.9)


def graph(*things: tuple[str, str, tuple]) -> dict:
    nodes = [
        {"id": i, "level": "thing", "label": label, "bbox_3d": None, "centroid": list(c), "last_seen": None}
        for i, label, c in things
    ]
    return {"nodes": nodes, "edges": []}


def test_same_class_within_gate_is_matched() -> None:
    res = associate([obj("cup", (0, 0, 0)), obj("pen", (5, 0, 0))], graph(("a", "cup", (0.1, 0, 0))))
    assert [(m.object_index, m.node_id) for m in res.matches] == [(0, "a")]
    assert res.matches[0].distance == pytest.approx(0.1) and res.unmatched == [1]


def test_gate_and_class_are_hard_constraints() -> None:
    g = graph(("a", "cup", (0.3, 0, 0)))
    assert associate([obj("cup", (0, 0, 0))], g, gate=0.25).unmatched == [0]  # 0.3 m > gate
    assert associate([obj("cup", (0, 0, 0))], g, gate=0.3).unmatched == []  # distance == gate is allowed
    assert associate([obj("mug", (0.3, 0, 0))], g, gate=0.5).unmatched == [0]  # other class


def test_synonyms_and_normalisation() -> None:
    g = graph(("a", "Cup", (0, 0, 0)))
    assert associate([obj("mug", (0, 0, 0))], g).unmatched == [0]
    assert associate([obj("mug", (0, 0, 0))], g, synonyms={"Mug": "cup"}).unmatched == []
    assert class_of("Books", None) == "book"


def test_one_to_one_prefers_more_pairs_then_lower_cost() -> None:
    g = graph(("a", "cup", (0.0, 0, 0)), ("b", "cup", (0.2, 0, 0)))
    # object 0 is closest to a, object 1 only reaches a (b is 0.3 away from it): the pair count wins
    res = associate([obj("cup", (0.05, 0, 0)), obj("cup", (-0.2, 0, 0))], g, gate=0.25)
    assert {(m.object_index, m.node_id) for m in res.matches} == {(0, "b"), (1, "a")}
    one = associate([obj("cup", (0.05, 0, 0)), obj("cup", (0.06, 0, 0))], graph(("a", "cup", (0, 0, 0))))
    assert [m.object_index for m in one.matches] == [0] and one.unmatched == [1]  # one node takes one object


def test_empty_inputs() -> None:
    assert associate([], graph(("a", "cup", (0, 0, 0)))).matches == []
    assert associate([obj("cup", (0, 0, 0))], graph()).unmatched == [0]


def test_cost_matrix_is_distance_over_gate() -> None:
    cost, allowed = cost_matrix(["cup"], np.zeros((1, 3)), ["cup", "pen"], np.array([[0.1, 0, 0], [0, 0, 0]]), 0.2)
    np.testing.assert_allclose(cost[0], [0.5, 0.0])
    assert allowed.tolist() == [[True, False]]


def test_gt_class_map_maps_node_labels_to_vocabulary_classes() -> None:
    g = graph(("a", "bottles", (0.1, 0, 0)), ("b", "vase", (0.1, 0, 0)))
    objs = [obj("bottle", (0, 0, 0), 0), obj("vase", (0, 0, 0), 1)]
    assert associate(objs, g).matches[0].node_id == "b"  # without the map "bottles" is another class
    res = associate(objs, g, gt_class_map={"bottles": "bottle", "bottle": "bottle"})
    assert [(m.object_index, m.node_id) for m in res.matches] == [(0, "a"), (1, "b")]
    # an unmapped GT label can never match a vocabulary class
    res = associate([obj("bottle", (0, 0, 0))], graph(("c", "flask", (0, 0, 0))), gt_class_map={"bottle": "bottle"})
    assert res.matches == [] and res.unmatched == [0]


def test_mug_object_associates_with_a_cup_node_and_vice_versa() -> None:
    cup_map = {"cup": "cup", "mug": "cup"}
    merges = {"mug": "cup"}
    mug_obj, cup_obj = [obj("mug", (0, 0, 0), 0)], [obj("cup", (0, 0, 0), 0)]
    cup_node, mug_node = graph(("a", "cup", (0.1, 0, 0))), graph(("b", "mug", (0.1, 0, 0)))
    assert associate(mug_obj, cup_node, gt_class_map=cup_map).matches == []  # object side not merged by default
    for objs, g, node_id in ((mug_obj, cup_node, "a"), (cup_obj, mug_node, "b"), (mug_obj, mug_node, "b")):
        (m,) = associate(objs, g, gt_class_map=cup_map, class_merges=merges).matches
        assert m.node_id == node_id
    # nothing else is merged
    other = associate([obj("book", (0, 0, 0))], cup_node, gt_class_map=cup_map, class_merges=merges)
    assert other.matches == [] and other.unmatched == [0]
    assert class_of("Mug", None, merges) == "cup" and class_of("Mug") == "mug"


def _unit(*v: float) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    return a / np.linalg.norm(a)


def test_embedding_veto_turns_a_match_into_an_insert_and_is_reported() -> None:
    from scene_graph_c.association import EmbeddingTerm

    objects = [obj("cup", (0, 0, 0), 7)]
    g = graph(("n1", "cup", (0.05, 0, 0)))
    plain = associate(objects, g, gate=0.25)
    assert [m.node_id for m in plain.matches] == ["n1"] and plain.embedding is None
    term = EmbeddingTerm(np.array([_unit(1, 0)]), {"n1": _unit(0, 1)}, weight=1.0, min_cos=0.5)
    a = associate(objects, g, gate=0.25, embedding=term)
    assert a.matches == [] and a.unmatched == [0]
    assert a.embedding is not None
    assert a.embedding["n_pairs_vetoed"] == 1 and a.embedding["matched_now_inserted"] == [7]
    assert a.embedding["allowed_pairs"] == [[7, "n1", 0.0, 0.05, True]]


def test_embedding_weight_reranks_but_missing_embeddings_are_never_vetoed() -> None:
    from scene_graph_c.association import EmbeddingTerm

    objects = [obj("cup", (0, 0, 0), 1)]
    g = graph(("near", "cup", (0.02, 0, 0)), ("far", "cup", (0.2, 0, 0)))
    term = EmbeddingTerm(np.array([_unit(1, 0)]), {"near": _unit(0, 1), "far": _unit(1, 0)}, weight=2.0, min_cos=-1.0)
    a = associate(objects, g, gate=0.25, embedding=term)
    assert [m.node_id for m in a.matches] == ["far"] and a.matches[0].cos == 1.0
    assert a.embedding is not None and a.embedding["node_changed"] == [1]
    assert abs(a.matches[0].distance - 0.2) < 1e-9  # the true distance, not the cost
    # no embedding for the object: the plain cost, no veto
    term = EmbeddingTerm(np.full((1, 2), np.nan), {"near": _unit(0, 1)}, weight=2.0, min_cos=0.99)
    a = associate(objects, g, gate=0.25, embedding=term)
    assert [m.node_id for m in a.matches] == ["near"] and a.matches[0].cos is None


def test_hold_back_takes_out_objects_on_a_thing_of_another_class() -> None:
    g = graph(("a", "Cup", (0, 0, 0)), ("b", "vase", (1, 0, 0)), ("c", "paper cup", (2, 0, 0)))
    objects = [
        obj("cup", (0, 0, 0)),  # matched to a
        obj("book", (0.03, 0, 0)),  # 3 cm from a, another class (a being matched does not matter)
        obj("book", (1.0625, 0, 0)),  # exactly the limit (1/16 m) from b, a class outside the vocabulary
        obj("book", (1.07, 0, 0)),  # 7 cm
        obj("cup", (2, 0, 0)),  # c is a cup by the class map: matched
        obj("cup", (0.02, 0, 0)),  # a second cup on a: the same class is not held back
        obj("cup", (2.02, 0, 0)),  # a second cup on c: the same class by the class map only
    ]
    class_map = {"cup": "cup", "paper cup": "cup"}
    res = associate(objects, g, 0.25, gt_class_map=class_map)
    assert res.unmatched == [1, 2, 3, 5, 6] and res.held_back is None and res.not_inserted == {0, 4}
    held = hold_back(res, objects, g, 0.0625, gt_class_map=class_map)
    assert held.matches == res.matches and held.unmatched == [3, 5, 6] and held.not_inserted == {0, 1, 2, 4}
    assert held.held_back is not None
    assert [(m.object_index, m.node_id) for m in held.held_back] == [(1, "a"), (2, "b")]
    assert held.held_back[0].distance == pytest.approx(0.03)


def test_hold_back_uses_only_what_is_still_in_the_graph() -> None:
    objects = [obj("book", (0, 0, 0))]
    anchor = {"id": "d", "level": "anchor", "label": "desk", "centroid": [0, 0, 0]}
    for g in (graph(), {"nodes": [anchor], "edges": []}):  # the cup was removed; furniture does not count
        assert hold_back(associate(objects, g), objects, g, 0.05).unmatched == [0]
