from __future__ import annotations

import copy
import itertools
import random

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from scene_graph_c import benchmark
from scene_graph_c.benchmark import _hungarian_min, assign, sample_removal, score, size_edges_from_graphs
from scene_graph_c.graph import validate_graph

TAUS = (0.1, 0.25, 0.5)
EDGES = (0.002, 0.02)  # small < 2 cm^3 <= medium < 20 cm^3 <= large


def node(node_id, level, label, center, size=(0.1, 0.1, 0.1)):
    return {
        "id": node_id,
        "level": level,
        "label": label,
        "bbox_3d": {"center": list(center), "size": list(size)},
        "centroid": list(center),
    }


def edge(source, target, kind):
    return {"source": source, "target": target, "type": kind}


def make_gt() -> dict:
    """Two rooms-less anchors and six things, 2 m apart so that nothing is ever near anything else."""
    nodes = [
        node("desk", "anchor", "desk", (0, 0, 0.7), (1.5, 0.8, 0.7)),
        node("shelf", "anchor", "shelf", (10, 0, 1.0), (1, 0.4, 2)),
        node("mug1", "thing", "mug", (2, 0, 0.8), (0.1, 0.1, 0.1)),
        node("mug2", "thing", "mug", (4, 0, 0.8), (0.1, 0.1, 0.1)),
        node("book", "thing", "book", (6, 0, 0.8), (0.3, 0.2, 0.05)),
        node("lamp", "thing", "lamp", (8, 0, 0.9), (0.3, 0.3, 0.5)),
        node("box", "thing", "box", (10, 0, 1.2), (0.4, 0.3, 0.3)),
        node("vase", "thing", "vase", (12, 0, 1.2), (0.2, 0.2, 0.4)),
    ]
    edges = [
        edge("desk", "mug1", "on"),
        edge("desk", "mug2", "on"),
        edge("desk", "book", "on"),
        edge("desk", "lamp", "on"),
        edge("shelf", "box", "in"),
        edge("shelf", "vase", "on"),
    ]
    return {"scene_id": "t", "nodes": nodes, "edges": edges}


def run(removed_ids, mutate=None, **kwargs):
    """Remove ``removed_ids`` by hand, re-insert them (optionally mutated by ``mutate(g_out)``) and score."""
    gt = make_gt()
    gone = set(removed_ids)
    g_prime = copy.deepcopy(gt)
    g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] not in gone]
    g_prime["edges"] = [e for e in g_prime["edges"] if e["source"] not in gone and e["target"] not in gone]
    g_out = copy.deepcopy(gt)
    kwargs.setdefault("size_edges", EDGES)
    if mutate:
        mutate(g_out)
    validate_graph(g_out)
    size_edges = kwargs.pop("size_edges")
    return score(gt, list(removed_ids), g_prime, g_out, size_edges, **kwargs)


def modes(result, tau):
    return result["by_tau"][f"{tau:g}"]


def shift(g, node_id, dx):
    n = next(n for n in g["nodes"] if n["id"] == node_id)
    n["centroid"][0] += dx
    n["bbox_3d"]["center"][0] += dx


# ---------------------------------------------------------------- sampler


def test_sampler_removes_the_half_up_rounded_count_and_their_edges() -> None:
    gt = make_gt()
    g_prime, removed = sample_removal(gt, 0.5, seed=0)
    assert len(removed) == 3
    validate_graph(g_prime)
    ids = {n["id"] for n in g_prime["nodes"]}
    assert not ids & set(removed)
    assert {"desk", "shelf"} <= ids
    assert all(e["source"] in ids and e["target"] in ids for e in g_prime["edges"])
    assert len(gt["nodes"]) == 8  # input untouched


def test_sampler_is_deterministic_and_seed_dependent() -> None:
    gt = make_gt()
    assert sample_removal(gt, 0.33, 7) == sample_removal(gt, 0.33, 7)
    outcomes = {tuple(sample_removal(gt, 0.33, s)[1]) for s in range(20)}
    assert len(outcomes) > 1


def test_sampler_rounds_half_up_not_to_even() -> None:
    gt = make_gt()  # 6 things: 0.25 * 6 = 1.5 -> 2 (banker's rounding would also give 2); 0.0833 * 6 = 0.5 -> 1 (not 0)
    assert len(sample_removal(gt, 0.5 / 6, 0)[1]) == 1
    assert len(sample_removal(gt, 2.5 / 6, 0)[1]) == 3  # round(2.5) == 2


def test_sampler_extremes() -> None:
    gt = make_gt()
    assert sample_removal(gt, 0.0, 1)[1] == []
    assert len(sample_removal(gt, 1.0, 1)[1]) == 6
    with pytest.raises(ValueError):
        sample_removal(gt, 1.5, 1)


# ---------------------------------------------------------------- assignment


@pytest.mark.parametrize("shape", [(1, 1), (2, 5), (5, 2), (4, 4), (3, 6)])
def test_fallback_hungarian_matches_brute_force(shape) -> None:
    rng = random.Random(shape[0] * 10 + shape[1])
    cost = [[rng.random() for _ in range(shape[1])] for _ in range(shape[0])]
    pairs = _hungarian_min(cost)
    k = min(shape)
    assert len(pairs) == k
    best = min(
        sum(cost[i][j] for i, j in zip(rows, cols, strict=True))
        for rows in itertools.combinations(range(shape[0]), k)
        for cols in itertools.permutations(range(shape[1]), k)
    )
    assert sum(cost[i][j] for i, j in pairs) == pytest.approx(best)


def test_assign_prefers_more_pairs_over_lower_cost() -> None:
    cost = np.array([[0.01, 0.2], [0.02, 0.5]])
    allowed = np.array([[True, True], [True, False]])
    assert assign(cost, allowed) == [(0, 1), (1, 0)]


def test_assign_uses_fallback_without_scipy(monkeypatch) -> None:
    monkeypatch.setattr(benchmark, "_scipy_lsa", None)
    cost = np.array([[0.3, 0.1], [0.2, 0.4]])
    assert assign(cost, np.ones((2, 2), dtype=bool)) == [(0, 1), (1, 0)]


# ---------------------------------------------------------------- self-test (a): perfect re-insertion


@pytest.mark.parametrize("fraction_ids", [["mug1"], ["mug1", "book", "box", "vase"], ["mug1", "mug2", "book", "lamp"]])
def test_a_reinserting_the_removed_nodes_gives_a_perfect_score(fraction_ids) -> None:
    result = run(fraction_ids)
    assert result["ratio_inserted_removed"] == 1.0
    for tau in TAUS:
        for mode in ("class_aware", "class_agnostic"):
            m = modes(result, tau)[mode]
            assert (m["precision"], m["recall"], m["f1"]) == (1.0, 1.0, 1.0)
            assert m["fp"] == m["fn"] == 0
            assert m["centroid_error"] == {"mean": 0.0, "median": 0.0, "p90": 0.0}
            acc = m["anchor_accuracy"]
            assert acc["type_agnostic_over_tp"] == acc["type_aware_over_tp"] == 1.0
            assert acc["type_agnostic_over_removed"] == acc["type_aware_over_removed"] == 1.0


# ---------------------------------------------------------------- self-test (b): jitter


def test_b_centroid_error_equals_the_offsets_and_recall_drops_at_the_taus() -> None:
    offsets = {"mug1": 0.05, "mug2": 0.2, "book": 0.4}

    def jitter(g):
        for node_id, d in offsets.items():
            shift(g, node_id, d)

    result = run(list(offsets), mutate=jitter)
    expected_tp = {0.1: [0.05], 0.25: [0.05, 0.2], 0.5: [0.05, 0.2, 0.4]}
    for tau, errors in expected_tp.items():
        for mode in ("class_aware", "class_agnostic"):
            m = modes(result, tau)[mode]
            assert m["tp"] == len(errors)
            assert m["recall"] == pytest.approx(len(errors) / 3)
            assert m["centroid_error"]["mean"] == pytest.approx(np.mean(errors))
            assert m["centroid_error"]["median"] == pytest.approx(np.median(errors))
            assert m["centroid_error"]["p90"] == pytest.approx(np.percentile(errors, 90))
            assert m["fp"] == m["fn"] == 3 - len(errors)


# ---------------------------------------------------------------- self-test (c): duplicate


def test_c_a_copy_of_a_remaining_node_is_one_duplicate_fp() -> None:
    def add_duplicate(g):
        g["nodes"].append(node("mug2_copy", "thing", "mug", (4.1, 0, 0.8)))
        g["edges"].append(edge("desk", "mug2_copy", "on"))

    result = run(["mug1"], mutate=add_duplicate)
    for tau in TAUS:
        for mode in ("class_aware", "class_agnostic"):
            m = modes(result, tau)[mode]
            assert m["recall"] == 1.0
            assert m["fp"] == 1
            assert m["fp_breakdown"] == {"duplicate": 1, "fragment": 0, "other": 0}
    assert result["ratio_inserted_removed"] == 2.0


# ---------------------------------------------------------------- self-test (d): fragments


def test_d_two_fragments_of_one_removed_thing_give_one_tp_and_one_fragment_fp() -> None:
    def fragment(g):
        shift(g, "lamp", 0.02)
        g["nodes"].append(node("lamp_part", "thing", "lamp", (8.1, 0, 0.9)))
        g["edges"].append(edge("desk", "lamp_part", "on"))

    result = run(["lamp"], mutate=fragment)
    for tau in (0.25, 0.5):
        m = modes(result, tau)["class_aware"]
        assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 0)
        assert m["fp_breakdown"] == {"duplicate": 0, "fragment": 1, "other": 0}
        assert m["centroid_error"]["mean"] == pytest.approx(0.02)  # the closer fragment wins the match
    far = modes(result, 0.1)["class_aware"]  # 0.1 m away from the lamp: still within tau = 0.1
    assert far["fp_breakdown"]["fragment"] == 1


def test_fragment_outside_tau_is_other() -> None:
    def far_part(g):
        g["nodes"].append(node("lamp_far", "thing", "lamp", (8.3, 0, 0.9)))
        g["edges"].append(edge("desk", "lamp_far", "on"))

    m = modes(run(["lamp"], mutate=far_part), 0.1)["class_aware"]
    assert m["fp_breakdown"] == {"duplicate": 0, "fragment": 0, "other": 1}


# ---------------------------------------------------------------- self-test (e): anchors


def test_e_wrong_anchor_and_wrong_relation_type_separate_the_two_accuracies() -> None:
    def rewire(g):
        for e in g["edges"]:
            if e["target"] == "mug1":
                e["source"] = "shelf"  # wrong anchor
            if e["target"] == "vase":
                e["type"] = "in"  # right anchor, wrong type
        g["edges"] = [e for e in g["edges"] if e["target"] != "lamp"]  # GT has a parent, prediction none

    m = modes(run(["mug1", "vase", "lamp", "book"], mutate=rewire), 0.1)["class_aware"]
    acc = m["anchor_accuracy"]
    assert m["tp"] == 4
    assert acc["type_agnostic_over_tp"] == pytest.approx(2 / 4)  # vase and book
    assert acc["type_aware_over_tp"] == pytest.approx(1 / 4)  # book only
    assert acc["type_agnostic_over_removed"] == pytest.approx(2 / 4)
    assert acc["type_agnostic_over_tp_with_parent"] == pytest.approx(0.5)
    assert acc["type_agnostic_over_removed_with_parent"] == pytest.approx(0.5)


def test_anchor_accuracy_over_removed_counts_missing_things_as_wrong() -> None:
    def drop_lamp(g):
        g["nodes"] = [n for n in g["nodes"] if n["id"] != "lamp"]
        g["edges"] = [e for e in g["edges"] if e["target"] != "lamp"]

    acc = modes(run(["mug1", "lamp"], mutate=drop_lamp), 0.1)["class_aware"]["anchor_accuracy"]
    assert acc["type_aware_over_tp"] == 1.0
    assert acc["type_aware_over_removed"] == 0.5
    assert acc["type_aware_over_removed_with_parent"] == 0.5


def test_anchor_accuracy_of_a_gt_thing_without_parent_requires_no_parent() -> None:
    """W2-1: a GT thing with no parent is correct iff the prediction has none either."""

    def orphan_gt(gt):
        gt["edges"] = [e for e in gt["edges"] if e["target"] != "mug1"]

    def attach_mug1(g):
        g["edges"] = [e for e in g["edges"] if e["target"] != "mug1"] + [edge("desk", "mug1", "on")]

    def run_orphan(mutate):
        gt = make_gt()
        orphan_gt(gt)
        g_prime = copy.deepcopy(gt)
        g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] not in ("mug1", "book")]
        g_prime["edges"] = [e for e in g_prime["edges"] if e["target"] not in ("mug1", "book")]
        g_out = copy.deepcopy(gt)
        mutate(g_out)
        return modes(score(gt, ["mug1", "book"], g_prime, g_out, EDGES), 0.1)["class_aware"]["anchor_accuracy"]

    ok = run_orphan(lambda g: None)  # mug1 orphan in both, book on desk in both
    assert ok["type_aware_over_tp"] == ok["type_aware_over_removed"] == 1.0
    assert ok["n_removed_with_parent"] == ok["n_tp_with_parent"] == 1
    assert ok["type_aware_over_tp_with_parent"] == ok["type_aware_over_removed_with_parent"] == 1.0
    bad = run_orphan(attach_mug1)  # mug1 wrongly gets a parent
    assert bad["type_aware_over_tp"] == bad["type_agnostic_over_removed"] == 0.5
    assert bad["type_aware_over_tp_with_parent"] == 1.0  # the old variant does not see it


def test_all_orphan_removals_have_undefined_with_parent_variant() -> None:
    gt = make_gt()
    gt["edges"] = [e for e in gt["edges"] if e["target"] != "mug1"]
    g_prime = copy.deepcopy(gt)
    g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] != "mug1"]
    acc = modes(score(gt, ["mug1"], g_prime, copy.deepcopy(gt), EDGES), 0.1)["class_aware"]["anchor_accuracy"]
    assert acc["type_aware_over_tp"] == 1.0
    assert acc["type_aware_over_tp_with_parent"] is None and acc["type_aware_over_removed_with_parent"] is None


def test_a_predicted_thing_with_several_parents_is_wrong_and_counted() -> None:
    def two_parents(g):
        g["edges"].append(edge("shelf", "mug1", "on"))  # the right parent desk stays, a second one is added
        g["edges"].append(edge("desk", "mug1", "in"))

    result = run(["mug1", "book"], mutate=two_parents)
    assert result["n_multi_parent"] == 1
    acc = modes(result, 0.1)["class_aware"]["anchor_accuracy"]
    assert acc["n_multi_parent_tp"] == 1
    assert acc["type_aware_over_tp"] == acc["type_agnostic_over_tp"] == 0.5  # only book is right
    assert run(["mug1", "book"])["n_multi_parent"] == 0


# ---------------------------------------------------------------- self-test (f): classes


def test_f_wrong_label_hurts_class_aware_only_and_label_map_repairs_synonyms() -> None:
    def relabel(g):
        next(n for n in g["nodes"] if n["id"] == "mug1")["label"] = "cup"  # synonym
        next(n for n in g["nodes"] if n["id"] == "book")["label"] = "banana"  # plain error

    result = run(["mug1", "book"], mutate=relabel)
    aware, agnostic = modes(result, 0.25)["class_aware"], modes(result, 0.25)["class_agnostic"]
    assert (aware["tp"], aware["fp"], aware["fn"]) == (0, 2, 2)
    assert (agnostic["tp"], agnostic["fp"], agnostic["fn"]) == (2, 0, 0)

    mapped = modes(run(["mug1", "book"], mutate=relabel, label_map={"cup": "mug"}), 0.25)["class_aware"]
    assert (mapped["tp"], mapped["fp"], mapped["fn"]) == (1, 1, 1)
    assert mapped["per_class"]["mug"]["recall"] == 1.0
    assert mapped["per_class"]["book"]["recall"] == 0.0


def test_labels_are_normalised_on_both_sides() -> None:
    def shout(g):
        next(n for n in g["nodes"] if n["id"] == "mug1")["label"] = "  MUG "
        next(n for n in g["nodes"] if n["id"] == "book")["label"] = "Books"  # plural merge

    m = modes(run(["mug1", "book"], mutate=shout), 0.1)["class_aware"]
    assert m["tp"] == 2 and m["per_class"]["mug"]["recall"] == 1.0


def test_label_map_keys_are_normalised_and_applied_to_predictions_only() -> None:
    def relabel(g):
        next(n for n in g["nodes"] if n["id"] == "mug1")["label"] = "Coffee Cup"

    m = modes(run(["mug1"], mutate=relabel, label_map={"coffee  cup": "Mug"}), 0.1)["class_aware"]
    assert m["tp"] == 1


def test_label_map_with_a_key_that_is_a_gt_class_is_ambiguous() -> None:
    with pytest.raises(ValueError, match="ambiguous"):
        run(["mug1"], label_map={"mug": "cup"})  # D-5's example: mug is a GT class here
    run(["mug1"], label_map={"mug": "mug", "cup": "mug"})  # identity entries are harmless
    run(["mug1"], label_map={"keyboard": "book"})  # key is no GT class of this scene


# ---------------------------------------------------------------- undefined ratios


def test_undefined_ratios_are_none_not_zero() -> None:
    gt = make_gt()
    empty = score(gt, [], gt, gt, EDGES)
    m = modes(empty, 0.1)["class_aware"]
    assert empty["ratio_inserted_removed"] is None
    assert (m["precision"], m["recall"], m["f1"]) == (None, None, None)
    assert m["centroid_error"] == {"mean": None, "median": None, "p90": None}
    acc = m["anchor_accuracy"]
    assert all(acc[k] is None for k in acc if "over" in k)
    assert all(v["recall"] is None and v["centroid_error_mean"] is None for v in m["per_size"].values())

    def drop_mug(g):
        g["nodes"] = [n for n in g["nodes"] if n["id"] != "mug1"]
        g["edges"] = [e for e in g["edges"] if e["target"] != "mug1"]

    none_inserted = modes(run(["mug1"], mutate=drop_mug), 0.1)["class_aware"]
    assert none_inserted["precision"] is None and none_inserted["recall"] == 0.0 and none_inserted["f1"] == 0.0
    assert none_inserted["per_class"]["mug"]["precision"] is None
    assert none_inserted["per_size"]["small"]["recall"] == 0.0
    assert none_inserted["per_size"]["large"]["recall"] is None  # nothing removed in that group


# ---------------------------------------------------------------- tables


def test_per_class_and_per_size_tables() -> None:
    def drop_vase(g):
        g["nodes"] = [n for n in g["nodes"] if n["id"] != "vase"]
        g["edges"] = [e for e in g["edges"] if e["target"] != "vase"]

    result = run(["mug1", "mug2", "book", "box", "vase"], mutate=drop_vase, size_edges=(0.002, 0.02))
    assert result["size_edges"] == [0.002, 0.02]
    m = modes(result, 0.1)["class_aware"]
    assert m["per_class"]["mug"]["n_removed"] == 2 and m["per_class"]["mug"]["recall"] == 1.0
    assert m["per_class"]["vase"]["recall"] == 0.0
    # volumes: mug 0.001, book 0.003, box 0.036, vase 0.016
    sizes = m["per_size"]
    assert sizes["small"]["n_removed"] == 2 and sizes["small"]["recall"] == 1.0
    assert sizes["medium"]["n_removed"] == 2 and sizes["medium"]["recall"] == 0.5
    assert sizes["large"]["n_removed"] == 1 and sizes["large"]["recall"] == 1.0


def test_size_edges_from_graphs_are_terciles_over_all_things_of_all_graphs() -> None:
    gt = make_gt()
    volumes = [0.001, 0.001, 0.003, 0.045, 0.036, 0.016]
    assert size_edges_from_graphs([gt]) == pytest.approx(tuple(np.quantile(volumes, [1 / 3, 2 / 3])))
    other = copy.deepcopy(gt)
    assert size_edges_from_graphs([gt, other]) == pytest.approx(tuple(np.quantile(volumes * 2, [1 / 3, 2 / 3])))


def test_size_edges_do_not_depend_on_which_things_were_removed() -> None:
    edges = size_edges_from_graphs([make_gt()])
    a = run(["mug1"], size_edges=edges)["size_edges"]
    b = run(["lamp", "vase", "box"], size_edges=edges)["size_edges"]
    assert a == b == list(edges)


def test_size_edges_are_required_and_must_increase() -> None:
    gt = make_gt()
    with pytest.raises(TypeError):
        score(gt, [], gt, gt)  # ty: ignore[missing-argument]
    with pytest.raises(ValueError):
        score(gt, [], gt, gt, (0.02, 0.002))


def test_result_is_json_serialisable() -> None:
    import json

    json.dumps(run(["mug1", "book"]))


def test_scoring_rejects_non_thing_removed_ids() -> None:
    with pytest.raises(ValueError):
        run(["desk"])


# ---------------------------------------------------------------- end to end with the sampler


def test_sampler_then_reinsertion_scores_perfectly() -> None:
    gt = make_gt()
    g_prime, removed = sample_removal(gt, 0.5, seed=3)
    result = score(gt, removed, g_prime, copy.deepcopy(gt), EDGES)
    assert modes(result, 0.1)["class_aware"]["f1"] == 1.0


# ---------------------------------------------------------------- property: node order is irrelevant


@settings(max_examples=40, deadline=None)
@given(st.randoms(use_true_random=False), st.lists(st.floats(-0.6, 0.6), min_size=4, max_size=4))
def test_permuting_node_and_edge_order_does_not_change_the_score(rnd, offsets) -> None:
    ids = ["mug1", "book", "lamp", "vase"]

    def jitter(g):
        for node_id, d in zip(ids, offsets, strict=True):
            shift(g, node_id, d)
        g["nodes"].append(node("extra", "thing", "mug", (4.05, 0, 0.8)))

    base = run(ids, mutate=jitter)

    def shuffled(g):
        jitter(g)
        rnd.shuffle(g["nodes"])
        rnd.shuffle(g["edges"])

    assert run(ids, mutate=shuffled) == base


# ---------------------------------------------------------------- vocabulary classes and in-vocabulary recall

VOCAB_MAP = {"mug": "mug", "book": "book"}  # lamp, box, vase are out of vocabulary


def relabel(g, node_id, label):
    next(n for n in g["nodes"] if n["id"] == node_id)["label"] = label


def test_gt_class_map_lets_a_mapped_gt_label_match_a_vocabulary_prediction() -> None:
    gt_map = {"mug": "cup", "book": "book"}  # the GT calls it "mug", the vocabulary class is "cup"
    removed = ["mug1", "book"]

    def predicted(g):
        relabel(g, "mug1", "cup")  # a real segmenter predicts vocabulary classes

    plain = run(removed, predicted)
    mapped = run(removed, predicted, gt_class_map=gt_map)
    assert modes(plain, 0.25)["class_aware"]["tp"] == 1  # mug1 is "mug" in GT: no match without the map
    assert modes(mapped, 0.25)["class_aware"]["tp"] == 2
    assert modes(mapped, 0.25)["class_aware"]["per_class"]["cup"]["tp_by_gt_class"] == 1


def test_unmapped_gt_label_never_matches_class_aware_but_matches_class_agnostic() -> None:
    def predicted(g):
        relabel(g, "lamp", "mug")  # a vocabulary-class prediction sitting on the lamp

    res = run(["lamp"], predicted, gt_class_map=VOCAB_MAP)
    assert modes(res, 0.25)["class_aware"]["tp"] == 0
    assert modes(res, 0.25)["class_agnostic"]["tp"] == 1

    def same_name(g):  # even a prediction with the raw GT label of an out-of-vocabulary thing does not count
        pass

    res = run(["lamp"], same_name, gt_class_map=VOCAB_MAP)
    assert modes(res, 0.25)["class_aware"]["tp"] == 1  # equal strings are still equal: the map leaves "lamp" as it is
    assert modes(res, 0.25)["class_aware"]["recall_in_vocab"] is None  # but lamp is not an in-vocabulary thing


def test_in_vocab_recall_counts_only_in_vocabulary_removed_things() -> None:
    removed = ["mug1", "mug2", "book", "lamp", "vase"]

    def drop(g):  # the pipeline finds mug1 and lamp only
        g["nodes"] = [n for n in g["nodes"] if n["id"] not in ("mug2", "book", "vase")]
        g["edges"] = [e for e in g["edges"] if e["target"] not in ("mug2", "book", "vase")]

    res = run(removed, drop, gt_class_map=VOCAB_MAP)
    for mode in ("class_aware", "class_agnostic"):
        m = modes(res, 0.25)[mode]
        assert (m["n_removed_in_vocab"], m["tp_in_vocab"]) == (3, 1)
        assert m["recall_in_vocab"] == pytest.approx(1 / 3)
        assert m["recall"] == pytest.approx(2 / 5)  # recall keeps its meaning: over all removed things
    assert modes(res, 0.25)["class_aware"]["tp"] == 2


def test_in_vocab_labels_without_the_map_keep_raw_labels() -> None:
    """The oracle segmenter: raw GT labels are predicted, so there is no map, but in-vocabulary recall is reported."""
    res = run(["mug1", "lamp"], in_vocab_labels={"mug"})
    m = modes(res, 0.25)["class_aware"]
    assert (m["tp"], m["n_removed_in_vocab"], m["tp_in_vocab"], m["recall_in_vocab"]) == (2, 1, 1, 1.0)


def test_without_vocabulary_everything_is_in_vocabulary() -> None:
    res = run(["mug1", "lamp"])
    m = modes(res, 0.25)["class_aware"]
    assert (m["n_removed_in_vocab"], m["recall_in_vocab"]) == (2, m["recall"])


def test_gt_class_map_applies_to_remaining_things_in_the_duplicate_check() -> None:
    """A remaining GT "mug" and a predicted "cup" next to it: with the map they are the same class -> duplicate."""
    gt_map = {"mug": "cup"}

    def duplicate(g):
        g["nodes"].append(node("dup", "thing", "cup", (4.05, 0, 0.8)))  # next to the remaining mug2

    res = run(["mug1"], duplicate, gt_class_map=gt_map)
    assert modes(res, 0.25)["class_aware"]["fp_breakdown"]["duplicate"] == 1
    res = run(["mug1"], duplicate)
    assert modes(res, 0.25)["class_aware"]["fp_breakdown"]["duplicate"] == 0


def test_anchor_verdict_agrees_with_the_scorer() -> None:
    assert benchmark.anchor_verdict({("desk", "on")}, {("desk", "on")}) == (True, True)
    assert benchmark.anchor_verdict({("shelf", "in")}, {("shelf", "on")}) == (True, False)
    assert benchmark.anchor_verdict({("desk", "on")}, {("shelf", "on")}) == (False, False)
    assert benchmark.anchor_verdict(set(), set()) == (True, True)
    assert benchmark.anchor_verdict(set(), {("desk", "on")}) == (False, False)
    assert benchmark.anchor_verdict({("desk", "on")}, {("desk", "on"), ("shelf", "on")}) == (False, False)


CUP_MAP = {"mug": "cup", "cup": "cup", "book": "book"}  # classes.load_gt_class_map() after the cup/mug merge


def test_mug_detection_matches_a_cup_gt_thing_and_vice_versa() -> None:
    def cup_pred(g):  # a segmenter that says "cup" on a GT "mug" thing
        relabel(g, "mug1", "cup")

    res = run(["mug1"], cup_pred, gt_class_map=CUP_MAP)
    assert modes(res, 0.25)["class_aware"]["tp"] == 1
    assert modes(run(["mug1"], cup_pred), 0.25)["class_aware"]["tp"] == 0  # without the map they differ

    def mug_pred(g):  # a prediction labelled "mug" on a GT thing whose label is "cup"
        relabel(g, "mug1", "mug")

    def gt_cup(g):
        relabel(g, "mug1", "cup")

    gt = make_gt()
    relabel(gt, "mug1", "cup")
    g_prime = copy.deepcopy(gt)
    g_prime["nodes"] = [n for n in g_prime["nodes"] if n["id"] != "mug1"]
    g_prime["edges"] = [e for e in g_prime["edges"] if e["target"] != "mug1"]
    g_out = copy.deepcopy(gt)
    relabel(g_out, "mug1", "mug")
    for merges, tp in ((None, 0), ({"mug": "cup"}, 1)):
        res = score(gt, ["mug1"], g_prime, g_out, EDGES, gt_class_map=CUP_MAP, class_merges=merges)
        assert modes(res, 0.25)["class_aware"]["tp"] == tp
        assert modes(res, 0.25)["class_aware"]["per_class"]["cup"]["tp_by_gt_class"] == tp
        assert modes(res, 0.25)["class_aware"]["recall_in_vocab"] == tp  # cup GT is in vocabulary either way


def test_cup_mug_merge_changes_no_other_class_in_the_scorer() -> None:
    def book_as_box(g):
        relabel(g, "book", "box")  # a genuine class error must stay one

    res = run(["mug1", "mug2", "book"], book_as_box, gt_class_map=CUP_MAP, class_merges={"mug": "cup"})
    m = modes(res, 0.25)["class_aware"]
    assert m["tp"] == 2  # the mugs (labelled "mug") match their cup-class GT things
    assert m["fp"] == 1  # the "box" on the book's place is a wrong-class FP
    assert set(m["per_class"]) >= {"cup", "book"}
