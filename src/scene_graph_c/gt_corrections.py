"""Corrections of the ground-truth on / in edges, judged by AI agents on rendered crops (D-3).

The frozen D-32 rule is not changed; edges that a visual check judged wrong are overridden from a file
``gt_corrections/<scene>.json``::

    {"scene": "0d2ee665be",
     "checked": ["obj_70", ...],                  # thing ids that were looked at
     "corrections": [{"thing": "obj_83", "parent": "obj_78", "relation": "in", "reason": "..."},
                     {"thing": "obj_20", "parent": null, "relation": null, "reason": "..."}],
     "uncertain": [{"thing": "obj_71", "reason": "..."}]}   # optional, never applied

Conventions: an edge goes from the parent anchor to the thing (type "on" or "in"); ``parent`` and ``relation`` are both
null to remove the thing's on / in edges. The thing keeps no other on / in edge after a correction.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from scene_graph_c.graph import validate_graph

SUPPORT_RELATIONS = ("on", "in")


class CorrectionError(ValueError):
    """A correction refers to an unknown node, a non-anchor parent or is malformed."""


def corrections_path(folder: str | Path, scene: str) -> Path:
    """Path ``<folder>/<scene>.json`` of a scene's corrections file."""
    return Path(folder) / f"{scene}.json"


def load_corrections(path: str | Path) -> dict:
    """Read a corrections file and check its shape (the graph is checked later, in ``apply_corrections``)."""
    data = json.loads(Path(path).read_text())
    for key in ("scene", "checked", "corrections"):
        if key not in data:
            raise CorrectionError(f"{path}: missing field {key!r}")
    things = [c["thing"] for c in data["corrections"]]
    if len(set(things)) != len(things):
        raise CorrectionError(f"{path}: a thing is corrected twice")
    missing = [t for t in things if t not in data["checked"]]
    if missing:
        raise CorrectionError(f"{path}: corrected things not in 'checked': {missing}")
    return data


def _check_correction(c: dict, nodes: dict[str, dict]) -> None:
    """Raise CorrectionError if one correction is malformed or does not fit the graph."""
    thing, parent, relation = c.get("thing"), c.get("parent"), c.get("relation")
    if thing not in nodes or nodes[thing]["level"] != "thing":
        raise CorrectionError(f"unknown thing {thing!r}")
    if (parent is None) != (relation is None):
        raise CorrectionError(f"{thing}: parent and relation must both be null or both set")
    if parent is None:
        return
    if relation not in SUPPORT_RELATIONS:
        raise CorrectionError(f"{thing}: relation must be one of {SUPPORT_RELATIONS} or null, got {relation!r}")
    if parent not in nodes:
        raise CorrectionError(f"{thing}: unknown parent {parent!r}")
    if nodes[parent]["level"] != "anchor":
        raise CorrectionError(f"{thing}: parent {parent!r} is not an anchor")


def _is_support_of(edge: dict, thing: str) -> bool:
    """True for an on / in edge whose target is ``thing``."""
    return edge["target"] == thing and edge["type"] in SUPPORT_RELATIONS


def apply_corrections(graph: dict, corrections: dict | list[dict]) -> tuple[dict, dict]:
    """Return a corrected copy of ``graph`` and a report; the input graph is not changed.

    ``corrections`` is the loaded file or just its list of corrections. Each thing's on / in edges are replaced by the
    corrected one (removed for a null parent). Other edge types are untouched. The applied list is stored in
    ``graph["gt_corrections"]``. The report has ``n_applied``, ``n_changed`` (the edge differs from before),
    ``n_added`` and ``n_removed`` (net change of the on / in edge count is added - removed) and ``changes``
    (thing, before, after).
    """
    items = corrections["corrections"] if isinstance(corrections, dict) else corrections
    out = copy.deepcopy(graph)
    nodes = {n["id"]: n for n in out["nodes"]}
    for c in items:
        _check_correction(c, nodes)
    changes = []
    for c in items:
        thing = c["thing"]
        old_edges = [e for e in out["edges"] if _is_support_of(e, thing)]
        old = [(e["source"], e["type"]) for e in old_edges]
        out["edges"] = [e for e in out["edges"] if not _is_support_of(e, thing)]
        new = (c["parent"], c["relation"]) if c["parent"] is not None else None
        if new is not None:
            out["edges"].append({"source": new[0], "target": thing, "type": new[1]})
        changes.append({"thing": thing, "before": old, "after": [new] if new else []})
    out["gt_corrections"] = [dict(c) for c in items]
    validate_graph(out)
    report = {
        "n_applied": len(items),
        "n_changed": sum(ch["before"] != ch["after"] for ch in changes),
        "n_added": sum(not ch["before"] and bool(ch["after"]) for ch in changes),
        "n_removed": sum(bool(ch["before"]) and not ch["after"] for ch in changes),
        "changes": changes,
    }
    return out, report


def apply_scene_corrections(graph: dict, folder: str | Path, scene: str) -> tuple[dict, dict | None]:
    """Apply ``<folder>/<scene>.json`` if it exists; otherwise return the graph unchanged and a None report."""
    path = corrections_path(folder, scene)
    if not path.exists():
        return graph, None
    return apply_corrections(graph, load_corrections(path)["corrections"])
