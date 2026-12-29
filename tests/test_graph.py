from __future__ import annotations

import copy
from pathlib import Path

import pytest

from scene_graph_c.graph import (
    GraphFormatError,
    from_networkx,
    load_graph,
    save_graph,
    to_networkx,
    validate_graph,
)

TOY_GRAPH = Path(__file__).parent.parent / "examples" / "toy_graph.json"


@pytest.fixture
def toy() -> dict:
    return load_graph(TOY_GRAPH)


def edge_set(graph: dict) -> set[tuple[str, str, str]]:
    return {(e["source"], e["target"], e["type"]) for e in graph["edges"]}


def test_toy_graph_matches_the_figure_in_the_task(toy) -> None:
    levels = [node["level"] for node in toy["nodes"]]
    assert levels.count("place") == 1
    assert levels.count("room") == 2
    assert levels.count("anchor") == 3
    assert levels.count("thing") == 4
    assert ("desk", "book", "on") in edge_set(toy)
    assert ("shelf", "folder", "in") in edge_set(toy)


def test_save_then_load_gives_the_same_graph(toy, tmp_path) -> None:
    path = tmp_path / "graph.json"
    save_graph(toy, path)
    assert load_graph(path) == toy


def test_networkx_round_trip(toy) -> None:
    G = to_networkx(toy)
    assert G.number_of_nodes() == 10
    assert G.number_of_edges() == 9
    assert G.nodes["cup"]["level"] == "thing"
    assert G.graph["scene_id"] == "toy_apartment"

    back = from_networkx(G)
    assert back["nodes"] == toy["nodes"]
    assert edge_set(back) == edge_set(toy)
    assert back["scene_id"] == toy["scene_id"]


def test_networkx_view_answers_what_is_on_the_desk(toy) -> None:
    G = to_networkx(toy)
    on_desk = [target for _, target, kind in G.out_edges("desk", keys=True) if kind == "on"]
    assert sorted(on_desk) == ["book", "glasses"]

    # Every thing hangs on exactly one anchor.
    for node_id, attrs in G.nodes(data=True):
        if attrs["level"] == "thing":
            parents = list(G.predecessors(node_id))
            assert len(parents) == 1
            assert G.nodes[parents[0]]["level"] == "anchor"


def test_two_edge_types_between_the_same_pair_are_kept(toy) -> None:
    toy["edges"].append({"source": "desk", "target": "book", "type": "hierarchy"})
    back = from_networkx(to_networkx(toy))
    assert {("desk", "book", "on"), ("desk", "book", "hierarchy")} <= edge_set(back)


def test_unknown_fields_survive(toy, tmp_path) -> None:
    toy["nodes"][0]["note"] = "added by another subproject"
    save_graph(toy, tmp_path / "graph.json")
    assert load_graph(tmp_path / "graph.json")["nodes"][0]["note"] == "added by another subproject"


def break_graph(graph: dict, case: str) -> dict:
    graph = copy.deepcopy(graph)
    book = next(node for node in graph["nodes"] if node["id"] == "book")
    if case == "missing centroid":
        del book["centroid"]
    elif case == "bad level":
        book["level"] = "object"
    elif case == "centroid of 2 numbers":
        book["centroid"] = [0.8, 0.5]
    elif case == "centroid NaN":
        book["centroid"] = [0.8, 0.5, float("nan")]
    elif case == "negative bbox size":
        book["bbox_3d"]["size"] = [0.2, -0.15, 0.03]
    elif case == "bbox without size":
        del book["bbox_3d"]["size"]
    elif case == "confidence not a number":
        book["confidence"] = "high"
    elif case == "embedding not numbers":
        book["embedding"] = ["a", "b"]
    elif case == "duplicate node id":
        graph["nodes"].append(copy.deepcopy(book))
    elif case == "bad edge type":
        graph["edges"][0]["type"] = "under"
    elif case == "edge to unknown node":
        graph["edges"][0]["target"] = "garage"
    elif case == "edge without type":
        del graph["edges"][0]["type"]
    elif case == "self loop":
        graph["edges"][0]["target"] = graph["edges"][0]["source"]
    elif case == "duplicate edge":
        graph["edges"].append(copy.deepcopy(graph["edges"][0]))
    elif case == "no edges list":
        del graph["edges"]
    return graph


@pytest.mark.parametrize(
    "case",
    [
        "missing centroid",
        "bad level",
        "centroid of 2 numbers",
        "centroid NaN",
        "negative bbox size",
        "bbox without size",
        "confidence not a number",
        "embedding not numbers",
        "duplicate node id",
        "bad edge type",
        "edge to unknown node",
        "edge without type",
        "self loop",
        "duplicate edge",
        "no edges list",
    ],
)
def test_validation_rejects_broken_graphs(toy, case) -> None:
    broken = break_graph(toy, case)
    assert broken != toy  # the case really changed something
    with pytest.raises(GraphFormatError):
        validate_graph(broken)


def test_save_refuses_an_invalid_graph(toy, tmp_path) -> None:
    toy["nodes"][0]["level"] = "building"
    with pytest.raises(GraphFormatError):
        save_graph(toy, tmp_path / "graph.json")
    assert not (tmp_path / "graph.json").exists()
