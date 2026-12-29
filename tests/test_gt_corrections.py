"""Tests of the D-3 corrections on a small hand-made graph."""

from __future__ import annotations

import json

import pytest

from scene_graph_c.gt_corrections import (
    CorrectionError,
    apply_corrections,
    apply_scene_corrections,
    load_corrections,
)


def node(node_id: str, level: str) -> dict:
    return {"id": node_id, "level": level, "label": node_id, "bbox_3d": None, "centroid": [0.0, 0.0, 0.0]}


def make_graph() -> dict:
    nodes = [node("room", "room"), node("obj_1", "anchor"), node("obj_2", "anchor")]
    nodes += [node("obj_10", "thing"), node("obj_11", "thing"), node("obj_12", "thing")]
    edges = [
        {"source": "room", "target": "obj_1", "type": "hierarchy"},
        {"source": "obj_1", "target": "obj_10", "type": "on"},
        {"source": "obj_1", "target": "obj_11", "type": "in"},
    ]
    return {"nodes": nodes, "edges": edges}


def support_edges(graph: dict) -> set[tuple[str, str, str]]:
    return {(e["source"], e["target"], e["type"]) for e in graph["edges"] if e["type"] in ("on", "in")}


def test_replace_add_remove():
    graph = make_graph()
    items = [
        {"thing": "obj_10", "parent": "obj_2", "relation": "in", "reason": "r"},
        {"thing": "obj_11", "parent": None, "relation": None, "reason": "r"},
        {"thing": "obj_12", "parent": "obj_1", "relation": "on", "reason": "r"},
    ]
    out, report = apply_corrections(graph, items)
    assert support_edges(out) == {("obj_2", "obj_10", "in"), ("obj_1", "obj_12", "on")}
    assert (report["n_applied"], report["n_changed"], report["n_added"], report["n_removed"]) == (3, 3, 1, 1)
    assert out["gt_corrections"] == items
    assert any(e["type"] == "hierarchy" for e in out["edges"])


def test_input_not_modified_and_noop_not_counted():
    graph = make_graph()
    before = json.dumps(graph)
    out, report = apply_corrections(graph, [{"thing": "obj_10", "parent": "obj_1", "relation": "on"}])
    assert json.dumps(graph) == before
    assert report["n_applied"] == 1 and report["n_changed"] == 0
    assert support_edges(out) == support_edges(graph)


@pytest.mark.parametrize(
    "bad",
    [
        {"thing": "obj_99", "parent": "obj_1", "relation": "on"},
        {"thing": "obj_1", "parent": "obj_2", "relation": "on"},  # thing is an anchor
        {"thing": "obj_10", "parent": "obj_99", "relation": "on"},
        {"thing": "obj_10", "parent": "obj_11", "relation": "on"},  # parent is a thing
        {"thing": "obj_10", "parent": "obj_1", "relation": "next_to"},
        {"thing": "obj_10", "parent": "obj_1", "relation": None},
    ],
)
def test_invalid_corrections_raise(bad):
    with pytest.raises(CorrectionError):
        apply_corrections(make_graph(), [bad])


def test_load_and_scene_lookup(tmp_path):
    data = {
        "scene": "s",
        "checked": ["obj_10", "obj_12"],
        "corrections": [{"thing": "obj_12", "parent": "obj_2", "relation": "on", "reason": "x"}],
        "uncertain": [{"thing": "obj_10", "reason": "y"}],
    }
    (tmp_path / "s.json").write_text(json.dumps(data))
    assert load_corrections(tmp_path / "s.json")["scene"] == "s"
    out, report = apply_scene_corrections(make_graph(), tmp_path, "s")
    assert report is not None
    assert report["n_changed"] == 1 and ("obj_2", "obj_12", "on") in support_edges(out)
    graph = make_graph()
    same, none_report = apply_scene_corrections(graph, tmp_path, "other")
    assert same is graph and none_report is None


def test_load_rejects_unchecked_correction(tmp_path):
    data = {"scene": "s", "checked": [], "corrections": [{"thing": "obj_10", "parent": None, "relation": None}]}
    (tmp_path / "s.json").write_text(json.dumps(data))
    with pytest.raises(CorrectionError):
        load_corrections(tmp_path / "s.json")
