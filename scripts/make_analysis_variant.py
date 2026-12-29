"""Write a declared analysis variant of a frozen config into ``configs/frozen/analysis/`` (D-6).

Example::

    python scripts/make_analysis_variant.py --base configs/frozen/sam3.json --name sam3_mesh \\
        --set depth_source=mesh --purpose "H-1/H-2 depth source" --declared-in docs/notebook/08-required-comparisons.md

The variant is admitted on evaluation scenes only while its base is unchanged and its config is the base config with
exactly the declared changes (``pipeline.validate_frozen_file``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from scene_graph_c import pipeline


def _value(text: str) -> object:
    """A JSON number or literal (``0.8``, ``true``), else the text itself (``mesh``)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True, help="frozen operating point, e.g. configs/frozen/sam3.json")
    p.add_argument("--name", required=True, help="file name without .json")
    p.add_argument(
        "--set", action="append", required=True, metavar="FIELD=VALUE", help=f"one of {pipeline.ANALYSIS_CHANGES}"
    )
    p.add_argument("--purpose", required=True)
    p.add_argument("--declared-in", required=True, help="the notebook entry that declares the run")
    args = p.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9_]+", args.name):
        p.error("--name: lower-case letters, digits and underscores only")
    changes = {k: _value(v) for k, v in (item.split("=", 1) for item in args.set)}
    root = pipeline.FROZEN_CONFIG_DIR.resolve()
    doc = pipeline.make_analysis_variant(root.parents[1] / args.base, changes, args.purpose, args.declared_in)
    out = root / "analysis" / f"{args.name}.json"
    if out.exists():
        p.error(f"{out} exists; a declared variant is never overwritten")
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n")
    try:  # the guard must admit the file before it gets its name
        tmp.rename(out)
        clearance = pipeline.validate_frozen_file(out, root)
    except pipeline.EvaluationGuardError:
        out.unlink(missing_ok=True)
        raise
    finally:
        tmp.unlink(missing_ok=True)
    print(f"{out}: config hash {clearance.config_hash}, changes {dict(clearance.analysis_changes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
