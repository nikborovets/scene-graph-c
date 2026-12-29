"""The scene-graph JSON format shared by all subprojects of Track D.

A graph is a plain dict, exactly as it is stored in JSON::

    {
      "scene_id": "toy",                      # optional
      "nodes": [
        {"id": "desk", "level": "anchor", "label": "desk",
         "bbox_3d": {"center": [x, y, z], "size": [dx, dy, dz]},
         "centroid": [x, y, z],
         "embedding": [...], "confidence": 1.0, "last_seen": null}   # optional
      ],
      "edges": [
        {"source": "desk", "target": "book", "type": "on"}
      ]
    }

Fixed by the task text: the field names, the four levels and the four edge
types. Choices made here (see docs/decisions.md):

* ``bbox_3d`` is an axis-aligned box in world coordinates, given by its centre
  and full side lengths in metres. It may be null (e.g. for a room).
* ``centroid`` is the mean of the object's points, in world coordinates, metres.
* Edges point from the parent to the child: room -> anchor ("hierarchy"),
  anchor -> thing ("on" / "in").
* Fields this module does not know are kept untouched.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import networkx as nx

LEVELS = ("place", "room", "anchor", "thing")
EDGE_TYPES = ("hierarchy", "on", "in", "next_to")

REQUIRED_NODE_FIELDS = ("id", "level", "label", "bbox_3d", "centroid")
REQUIRED_EDGE_FIELDS = ("source", "target", "type")


class GraphFormatError(ValueError):
    """The graph dict does not follow the shared format."""


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_vector3(value) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(_is_number(x) for x in value)


def _validate_node(node: dict) -> None:
    for field in REQUIRED_NODE_FIELDS:
        if field not in node:
            raise GraphFormatError(f"node {node.get('id', '?')!r} has no field {field!r}")
    node_id = node["id"]
    if not isinstance(node_id, str) or not node_id:
        raise GraphFormatError(f"node id must be a non-empty string, got {node_id!r}")
    if node["level"] not in LEVELS:
        raise GraphFormatError(f"node {node_id!r}: level must be one of {LEVELS}")
    if not isinstance(node["label"], str):
        raise GraphFormatError(f"node {node_id!r}: label must be a string")
    if not _is_vector3(node["centroid"]):
        raise GraphFormatError(f"node {node_id!r}: centroid must be a list of 3 numbers")

    bbox = node["bbox_3d"]
    if bbox is not None:
        if not isinstance(bbox, dict) or not _is_vector3(bbox.get("center")):
            raise GraphFormatError(f"node {node_id!r}: bbox_3d.center must be a list of 3 numbers")
        if not _is_vector3(bbox.get("size")) or min(bbox["size"]) < 0:
            raise GraphFormatError(f"node {node_id!r}: bbox_3d.size must be 3 numbers >= 0")

    embedding = node.get("embedding")
    embedding_ok = embedding is None or (isinstance(embedding, list) and all(_is_number(x) for x in embedding))
    if not embedding_ok:
        raise GraphFormatError(f"node {node_id!r}: embedding must be a list of numbers")
    confidence = node.get("confidence")
    if confidence is not None and not _is_number(confidence):
        raise GraphFormatError(f"node {node_id!r}: confidence must be a number")


def validate_graph(graph: dict) -> None:
    """Raise GraphFormatError if ``graph`` does not follow the shared format."""
    if not isinstance(graph, dict):
        raise GraphFormatError("graph must be a dict with 'nodes' and 'edges'")
    for key in ("nodes", "edges"):
        if not isinstance(graph.get(key), list):
            raise GraphFormatError(f"graph must contain a list {key!r}")

    node_ids = set()
    for node in graph["nodes"]:
        _validate_node(node)
        if node["id"] in node_ids:
            raise GraphFormatError(f"duplicate node id {node['id']!r}")
        node_ids.add(node["id"])

    seen_edges = set()
    for edge in graph["edges"]:
        for field in REQUIRED_EDGE_FIELDS:
            if field not in edge:
                raise GraphFormatError(f"edge {edge!r} has no field {field!r}")
        if edge["type"] not in EDGE_TYPES:
            raise GraphFormatError(f"edge {edge!r}: type must be one of {EDGE_TYPES}")
        for end in ("source", "target"):
            if edge[end] not in node_ids:
                raise GraphFormatError(f"edge {edge!r}: unknown {end} node {edge[end]!r}")
        if edge["source"] == edge["target"]:
            raise GraphFormatError(f"edge {edge!r} connects a node to itself")
        key = (edge["source"], edge["target"], edge["type"])
        if key in seen_edges:
            raise GraphFormatError(f"duplicate edge {key}")
        seen_edges.add(key)


def load_graph(path: str | Path) -> dict:
    """Read a graph JSON file and validate it."""
    graph = json.loads(Path(path).read_text())
    validate_graph(graph)
    return graph


def save_graph(graph: dict, path: str | Path) -> None:
    """Validate a graph and write it as JSON."""
    validate_graph(graph)
    Path(path).write_text(json.dumps(graph, indent=2) + "\n")


def to_networkx(graph: dict) -> nx.MultiDiGraph:
    """Convert a graph dict to a NetworkX graph.

    Node ids become NetworkX nodes and the other node fields become node
    attributes. Each edge is keyed by its type, so one pair of nodes can be
    linked by several edges of different types.
    """
    validate_graph(graph)
    G = nx.MultiDiGraph(**{k: v for k, v in graph.items() if k not in ("nodes", "edges")})
    for node in graph["nodes"]:
        G.add_node(node["id"], **{k: v for k, v in node.items() if k != "id"})
    for edge in graph["edges"]:
        extra = {k: v for k, v in edge.items() if k not in ("source", "target")}
        G.add_edge(edge["source"], edge["target"], key=edge["type"], **extra)
    return G


def from_networkx(G: nx.MultiDiGraph) -> dict:
    """Convert a NetworkX graph made by :func:`to_networkx` back to a graph dict."""
    graph = dict(G.graph)
    graph["nodes"] = [{"id": node_id, **attrs} for node_id, attrs in G.nodes(data=True)]
    graph["edges"] = [{"source": source, "target": target, **attrs} for source, target, attrs in G.edges(data=True)]
    validate_graph(graph)
    return graph
