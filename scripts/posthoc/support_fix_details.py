"""Descriptive extras of the occlusion-aware support what-ifs ("fix 2").

Prints what the objects that cross min_support only under fix 2 are, the full D-6 rule (within 0.01 of the best mean,
the least maximum regret) for pairs of variants, and per-scene wins.

Usage: python support_fix_details.py [<dir holding out/>]   (default: SGC_POSTHOC/a13/v2)
Reads: <dir>/out/*.json (support_fix.py) and configs/held_out_b3.json. Writes: standard output only.
Serves: report section 4.11 (fix 2), notebook 13.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from paths import POSTHOC, REPO

SEL = ["cc5237fd77", "acd95847c5", "f9f95681fd"]


def sf1(r, v):
    f = []
    for c in r["whatif"][v]["seeds"].values():
        d = 2 * c["tp"] + c["fp"] + c["fn"]
        if d:
            f.append(2 * c["tp"] / d)
    return sum(f) / len(f) if f else None


def tiebreak(results, model, cells, sc):
    means = {}
    for v in cells:
        xs = [sf1(results[(s, model)], v) for s in sc]
        xs = [x for x in xs if x is not None]
        means[v] = sum(xs) / len(xs)
    best = max(means.values())
    near = [v for v in cells if means[v] >= best - 0.01]
    reg = {}
    for v in cells:
        rg = []
        for s in sc:
            vals = [sf1(results[(s, model)], w) for w in cells]
            vals = [x for x in vals if x is not None]
            x = sf1(results[(s, model)], v)
            if x is not None:
                rg.append(max(vals) - x)
        reg[v] = max(rg)
    pick = min(near, key=lambda v: (reg[v], cells.index(v)))
    print(
        model,
        {v: round(m, 4) for v, m in means.items()},
        "near",
        near,
        "max regret",
        {v: round(x, 4) for v, x in reg.items()},
        "-> D-6 full rule picks",
        pick,
    )


def main() -> None:
    v2_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else POSTHOC / "a13/v2"
    b3 = json.loads((REPO / "configs/held_out_b3.json").read_text())["order"]
    diag = b3[:20]
    results = {}
    for p in sorted((v2_dir / "out").glob("*.json")):
        r = json.loads(p.read_text())
        results[(r["scene"], r["model"])] = r
    for model, ms in (("sam3", 0.8), ("gdino_sam2", 0.2)):
        cross = [o for s in SEL + diag for o in results[(s, model)]["objects"] if o["old"][0] < ms <= o["new"][0]]
        lab = Counter(o["label"] for o in cross)
        big = sum(o["max_side"] >= 0.5 for o in cross)
        noinst = sum(not o["instance_ids"] for o in cross)
        nf = sorted(o["n_frames"] for o in cross)
        drop = sorted((o["old"][2] - o["new"][2]) / o["old"][2] for o in cross)
        print(
            model,
            "crossing",
            len(cross),
            "max_side>=0.5:",
            big,
            "no GT instance in views:",
            noinst,
            "n_frames median",
            nf[len(nf) // 2],
            "expected-frame drop median",
            round(drop[len(drop) // 2], 3),
        )
        print("  labels", lab.most_common(12))
        allo = [o for s in SEL + diag for o in results[(s, model)]["objects"]]
        print("  all objects: max_side>=0.5", sum(o["max_side"] >= 0.5 for o in allo), "of", len(allo))

    tiebreak(results, "sam3", ["a_frozen", "c_fix2_fix1"], SEL + diag)
    tiebreak(results, "sam3", ["a1_fix1", "c_fix2_fix1"], SEL + diag)
    tiebreak(results, "gdino_sam2", ["a_frozen", "c_fix2_fix1"], SEL + diag)
    tiebreak(results, "gdino_sam2", ["a1_fix1", "c_fix2_fix1"], SEL + diag)
    # per-scene wins
    for model, v, base in (
        ("sam3", "c_fix2_fix1", "a_frozen"),
        ("sam3", "c_fix2_fix1", "a1_fix1"),
        ("sam3", "b_fix2", "a_frozen"),
        ("gdino_sam2", "c_fix2_fix1", "a1_fix1"),
        ("gdino_sam2", "b_fix2", "a_frozen"),
    ):
        up = down = eq = 0
        for s in SEL + diag:
            a, b = sf1(results[(s, model)], base), sf1(results[(s, model)], v)
            if a is None or b is None:
                continue
            if b > a + 1e-12:
                up += 1
            elif b < a - 1e-12:
                down += 1
            else:
                eq += 1
        print(model, v, "vs", base, "scenes up/down/equal", up, down, eq)


if __name__ == "__main__":
    main()
