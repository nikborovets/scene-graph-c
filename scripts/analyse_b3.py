"""Notebook 12 statistics (part B3): the large held-out set, rule GT, not audited.

The scenes are taken in the declared order of ``configs/held_out_b3.json``. The report includes exactly the prefix of
that order whose scenes were complete at the cutoff: a scene counts as complete if its CPU-stage state file
(``<a12>/state/<scene>``) says ``done`` and was written before the cutoff; a scene that failed before the cutoff is
listed with its failed step and is not replaced; the prefix ends at the first scene that was neither. Run inside the
container::

    python scripts/analyse_b3.py --runs /outputs/a12/runs --state /outputs/a12/state \
        --cutoff "2026-12-15 09:00" --out /outputs/a12/b3.json

The pooled-held-out breakdowns also read the frozen runs of the two evaluation scenes (``/outputs/runs``) and the five
extended scenes (``/outputs/a11/runs``). The statistics are the ones pre-declared in
``docs/notebook/12-large-held-out.md``; nothing here selects.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyse_comparisons as ac  # noqa: E402
import analyse_extended as ax  # noqa: E402

from scene_graph_c.pipeline import HELD_OUT_B3_SCENES  # noqa: E402

MSK = dt.timezone(dt.timedelta(hours=3))
CAVEAT = (
    "GT on/in edges of these scenes come from the frozen D-32 rule without a hand audit; on the audited scenes the "
    "rule agreed with the visual check on about 0.80 of the checked things (D-3: 51/64)."
)


def prefix(state: Path, cutoff: dt.datetime) -> tuple[list[str], list[dict[str, str]], str | None]:
    """(complete scenes, failed scenes with their step, first scene not finished at the cutoff)."""
    done: list[str] = []
    failed: list[dict[str, str]] = []
    for s in HELD_OUT_B3_SCENES:
        f = state / s
        if not f.is_file():
            return done, failed, s
        when = dt.datetime.fromtimestamp(f.stat().st_mtime, tz=MSK)
        st = f.read_text().strip()
        if when > cutoff or (st != "done" and not st.startswith("failed")):
            return done, failed, s
        if st == "done":
            done.append(s)
        else:
            failed.append({"scene": s, "state": st})
    return done, failed, None


def scene_row(run: Path) -> dict[str, Any]:
    r = ax.scene_rows(run)
    c = r["class_aware"]
    r["recall_in_vocab"] = c.get("recall_in_vocab")
    r["centroid_median"] = c.get("centroid_median")
    r["anchor_over_removed_unaudited"] = c.get("anchor_over_removed")
    return r


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", nargs="+", default=["/outputs/a12/runs"], help="roots holding the B3 runs")
    p.add_argument("--held-out-runs", nargs="+", default=["/outputs/runs", "/outputs/a11/runs"])
    p.add_argument("--state", default="/outputs/a12/state")
    p.add_argument("--cutoff", required=True, help='MSK time, e.g. "2026-12-15 09:00"')
    p.add_argument("--outputs", default="/outputs")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    cutoff = dt.datetime.strptime(a.cutoff, "%Y-%m-%d %H:%M").replace(tzinfo=MSK)
    roots, ho_roots, outputs = [Path(x) for x in a.runs], [Path(x) for x in a.held_out_runs], Path(a.outputs)
    scenes, failed, first_open = prefix(Path(a.state), cutoff)
    edges = tuple(json.loads(ax.BENCHMARK.read_text())["size_edges"])
    res: dict[str, Any] = {
        "cutoff_msk": a.cutoff,
        "order_file": "configs/held_out_b3.json",
        "prefix": scenes,
        "failed": failed,
        "first_scene_not_complete": first_open,
        "anchor_caveat": CAVEAT,
        "size_edges": edges,
        "models": {},
    }
    print(f"prefix {len(scenes)} scenes, {len(failed)} failed, next {first_open}", flush=True)
    held_out = (*ac.EVALUATION, *ax.EXTENDED)
    for model in ac.MODELS:
        runs = {s: ac.find_run(roots, s, model, "main") for s in scenes}
        ho_runs = {s: ac.find_run(ho_roots, s, model, "main") for s in held_out}
        rows = [r for s in scenes for r in ax.unit_rows(outputs, s, model, runs[s], edges)]
        ho_rows = [r for s in held_out for r in ax.unit_rows(outputs, s, model, ho_runs[s], edges)]
        res["models"][model] = {
            "per_scene": {s: scene_row(runs[s]) for s in scenes},
            "prefix_pooled": ax.pooled([runs[s] for s in scenes]) if scenes else None,
            "prefix_breakdowns": ax.breakdowns(rows) if rows else None,
            "all_held_out_breakdowns": ax.breakdowns(rows + ho_rows),
        }
        print(model, json.dumps(res["models"][model]["prefix_pooled"], default=str), flush=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
