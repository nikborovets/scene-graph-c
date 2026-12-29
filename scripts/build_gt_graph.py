"""Build and save the ground-truth scene graph (D-32) of ScanNet++ scenes, with a short summary.

    just server-run 0 python scripts/build_gt_graph.py acd95847c5 cc5237fd77 --show 12

Applies ``gt_corrections/<scene>.json`` (D-3 corrections, agent-judged) when present; ``--corrections`` sets the folder.
Writes ``<out>/<scene>.json`` (the graph, validated, shared format) and ``<out>/<scene>_diagnostics.json`` (per thing:
candidates, chosen support plane, gap, rule branch). The summary lists anchors per class, things, edges on / in, things
without anchor and the rule branches. ``--show N`` prints N things with label, anchor label, relation and gap;
``--list-edges`` prints every "in" edge and every "highest_below" edge with labels and gap.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_graph_c.graph import save_graph  # noqa: E402
from scene_graph_c.gt_corrections import apply_scene_corrections  # noqa: E402
from scene_graph_c.gt_graph import OnInParams, build_gt_graph  # noqa: E402


def summarise(graph: dict, diagnostics: dict[str, dict]) -> dict:
    """Counts of anchors per class, things, on / in edges, things without anchor and rule branches."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    anchors = Counter(n["anchor_class"] for n in nodes.values() if n["level"] == "anchor")
    edges = Counter(e["type"] for e in graph["edges"] if e["type"] in ("on", "in"))
    branches = Counter(d["branch"] for d in diagnostics.values())
    n_things = sum(n["level"] == "thing" for n in nodes.values())
    return {
        "anchors": dict(anchors),
        "things": n_things,
        "on": edges["on"],
        "in": edges["in"],
        "things_without_anchor": n_things - edges["on"] - edges["in"],
        "branches": dict(branches),
        "gravity": graph["gravity"],
    }


def show_things(graph: dict, diagnostics: dict[str, dict], n: int) -> None:
    """Print up to n things spread over the scene: label, anchor label, relation, gap (cm) and branch."""
    labels = {node["id"]: node["label"] for node in graph["nodes"]}
    ids = list(diagnostics)
    for thing_id in ids[:: max(1, len(ids) // max(n, 1))][:n]:
        d = diagnostics[thing_id]
        anchor = labels[d["anchor"]] if d["anchor"] else "-"
        gap = f"{100 * d['gap']:.1f} cm" if d["gap"] is not None else "-"
        print(f"  {thing_id:>9} {d['label']:<18} {d['relation'] or '-':<3} {anchor:<18} gap {gap:<9} {d['branch']}")


def list_edges(graph: dict, diagnostics: dict[str, dict]) -> None:
    """Print every "in" edge and every "highest_below" edge: thing, anchor, relation, gap (cm) and branch."""
    labels = {node["id"]: node["label"] for node in graph["nodes"]}
    for thing_id, d in diagnostics.items():
        if d["relation"] == "in" or d["branch"] == "highest_below":
            gap = f"{100 * d['gap']:.1f} cm"
            anchor = f"{d['anchor']} {labels[d['anchor']]}"
            print(f"  {d['relation']:<2} {thing_id} {d['label']} -> {anchor}  gap {gap}  {d['branch']}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenes", nargs="+")
    p.add_argument("--data", default="/data/data", help="folder with one directory per scene")
    p.add_argument("--out", default="/outputs/gt_graphs")
    p.add_argument("--corrections", default=str(Path(__file__).resolve().parents[1] / "gt_corrections"))
    p.add_argument("--show", type=int, default=10, help="things to print per scene")
    p.add_argument("--list-edges", action="store_true", help="print every in and highest_below edge")
    p.add_argument(
        "--min-up-count", type=int, default=OnInParams.min_up_count, help="up-facing vertices per inner plane"
    )
    p.add_argument("--min-top-count", type=int, default=OnInParams.min_top_count, help="same, for the top plane")
    args = p.parse_args(argv)
    params = OnInParams(min_up_count=args.min_up_count, min_top_count=args.min_top_count)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for scene in args.scenes:
        graph, diagnostics = build_gt_graph(Path(args.data) / scene, params)
        graph, report = apply_scene_corrections(graph, args.corrections, scene)
        if report is not None:
            print(f"== {scene}: {report['n_changed']} of {report['n_applied']} GT edges corrected (D-3)")
        save_graph(graph, out / f"{scene}.json")
        (out / f"{scene}_diagnostics.json").write_text(json.dumps(diagnostics, indent=1) + "\n")
        print(f"== {scene}: {json.dumps(summarise(graph, diagnostics))}")
        show_things(graph, diagnostics, args.show)
        if args.list_edges:
            list_edges(graph, diagnostics)


if __name__ == "__main__":
    main()
