"""Draw the 40 false-positive items of the human check (report section 4.11, notebook 13). Same draw every time.

    python scripts/posthoc/draw_check_sample.py [--table docs/tables/n13_verdicts.json] [--out sample.json]

The draw as the check page made it, without the page (which is not published). The 767 judged items are
split into strata, model x group of the final category, with a fixed number per stratum. In the order of
``CHECK_STRATA`` the ids of a stratum are sorted and ``rng.sample`` takes that number; then the same generator shuffles
the 40 items so that the categories come mixed. The allocation is fixed, not proportional, so counts over the sample
are not rates over the 767 items.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECK_SEED = 20261216
CHECK_N = 40
# (model, group, final categories, number to draw)
CHECK_STRATA = (
    ("sam3", "absent", ("real_unlabelled_object",), 8),
    ("sam3", "other_label", ("real_object_other_label",), 4),
    ("sam3", "duplicate", ("duplicate_or_fragment",), 3),
    ("sam3", "furniture", ("furniture_or_structure_part",), 1),
    ("sam3", "nothing", ("nothing_there",), 3),
    ("sam3", "other", ("right_object_wrong_place", "unsure"), 1),
    ("gdino_sam2", "absent", ("real_unlabelled_object",), 8),
    ("gdino_sam2", "other_label", ("real_object_other_label",), 4),
    ("gdino_sam2", "duplicate", ("duplicate_or_fragment",), 3),
    ("gdino_sam2", "furniture", ("furniture_or_structure_part",), 3),
    ("gdino_sam2", "nothing", ("nothing_there",), 0),  # this model has no such items
    ("gdino_sam2", "other", ("right_object_wrong_place", "unsure"), 2),
)


def draw(items: list[dict]) -> dict:
    """The sample and its allocation. ``items``: the ``items`` of the verdict table."""
    allocation, drawn = [], []
    rng = random.Random(CHECK_SEED)
    for model, group, categories, n in CHECK_STRATA:
        pool = sorted(i["id"] for i in items if i["model"] == model and i["final"] in categories)
        if len(pool) < n:
            raise ValueError(f"stratum {model}/{group} has {len(pool)} items, {n} asked")
        stratum = f"{model}|{group}"
        allocation.append({"stratum": stratum, "categories": list(categories), "n": n, "available": len(pool)})
        drawn += [{"id": i, "stratum": stratum} for i in (rng.sample(pool, n) if n else [])]
    if len(drawn) != CHECK_N or len({d["id"] for d in drawn}) != CHECK_N:
        raise ValueError(f"drew {len(drawn)} items, expected {CHECK_N} different ones")
    rng.shuffle(drawn)
    return {"seed": CHECK_SEED, "n": CHECK_N, "of": len(items), "allocation": allocation, "items": drawn}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--table", type=Path, default=REPO / "docs" / "tables" / "n13_verdicts.json")
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    sample = draw(json.loads(args.table.read_text())["items"])
    for a in sample["allocation"]:
        print(f"{a['stratum']:>24}  {a['n']} of {a['available']}")
    print("\n".join(d["id"] for d in sample["items"]))
    if args.out:
        args.out.write_text(json.dumps(sample, indent=1) + "\n")


if __name__ == "__main__":
    main()
