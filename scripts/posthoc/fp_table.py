"""The full false-positive adjudication of report section 4.11 (notebook 13), recomputed from the published table.

    python scripts/posthoc/fp_table.py [--out full_large_boot.json]

Reads docs/tables/n13_verdicts.json, and docs/tables/b3.json for the true positives that the precision rows need.
Every share counts seed-level false positives (``n_fps``), not items. No server and no data set is needed.

Not in the table, so not recomputed here: the shares of seed 0 alone, the declared sample of 240, the check of 40
verdicts by a second Opus judge, the answers of the human check, and the two counts that need geometry or members
(items within 2 cm of the size cut, items that merge nodes of one seed).

Intervals: 95 % scene bootstrap, 4,000 resamples, ``random.Random(11)`` restarted for every row. "excl" leaves out the
scenes with fewer than 4 things or with one class above 40 % of the things. U, S, R are shares of the false positives:
real and absent from the labels, the same below 0.5 m, real with or without a label. Pl, Ps, Pu are precision with
nothing, S or U counted as correct.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

MODELS = ("sam3", "gdino_sam2")
UNLABELLED, OTHER_LABEL = "real_unlabelled_object", "real_object_other_label"
EVALUATION = ("0d2ee665be", "9071e139d9")
EXCLUDED = {
    "13c3e046d7", "286b55a2bf", "3f15a9266d", "45b0dac5e3", "5748ce6f01", "5f99900f09",
    "7831862f02", "a980334473", "ac48a9b736", "b0a08200c9", "e398684d27", "f2dc06b1d2",
}  # fmt: skip
RESAMPLES, SEED = 4000, 11


def kappa(pairs: list[tuple[str, str]]) -> dict:
    """Raw agreement and Cohen's kappa of two judges."""
    n = len(pairs)
    agree = sum(a == b for a, b in pairs)
    first, second = collections.Counter(a for a, _ in pairs), collections.Counter(b for _, b in pairs)
    chance = sum(first[c] / n * second[c] / n for c in set(first) | set(second))
    return {"n": n, "agree": agree, "raw": agree / n, "kappa": (agree / n - chance) / (1 - chance)}


def per_scene_counts(items: list[dict], judge: str) -> dict[str, collections.Counter]:
    per: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for i in items:
        w, c = i["n_fps"], i[judge]
        per[i["scene"]]["F"] += w
        per[i["scene"]]["U"] += w * (c == UNLABELLED)
        per[i["scene"]]["R"] += w * (c in (UNLABELLED, OTHER_LABEL))
        per[i["scene"]]["S"] += w * (c == UNLABELLED and i["size"] == "small")
    return per


def shares(scenes: list[str], tp: dict[str, int], per: dict[str, collections.Counter]) -> dict[str, float]:
    t = sum(tp[s] for s in scenes)
    f, u, small, real = (sum(per[s][k] for s in scenes) for k in ("F", "U", "S", "R"))
    return {"U": u / f, "S": small / f, "R": real / f,
            "Pl": t / (t + f), "Ps": (t + small) / (t + f), "Pu": (t + u) / (t + f)}  # fmt: skip


def with_interval(scenes: list[str], tp: dict[str, int], per: dict[str, collections.Counter]) -> dict[str, list[float]]:
    """Each share with the 2.5 % and 97.5 % points of the scene bootstrap, unrounded."""
    point = shares(scenes, tp, per)
    rng = random.Random(SEED)
    draws = collections.defaultdict(list)
    for _ in range(RESAMPLES):
        for k, v in shares([rng.choice(scenes) for _ in scenes], tp, per).items():
            draws[k].append(v)
    return {k: [point[k], sorted(v)[100], sorted(v)[3899]] for k, v in draws.items()}


def block_summary(items: list[dict]) -> dict:
    """Final categories and large items of a set of items, in seed-level false positives."""
    count: collections.Counter = collections.Counter()
    for i in items:
        count[i["final"]] += i["n_fps"]
    big = [i for i in items if i["size"] == "large"]
    return {
        "fps": sum(count.values()),
        "by_category": dict(count.most_common()),
        "large": sum(i["n_fps"] for i in big),
        "large_real": sum(i["n_fps"] for i in big if i["final"] in (UNLABELLED, OTHER_LABEL)),
    }


def results(table: dict, b3: dict) -> dict:
    """Everything the section says about the 767 items that follows from the published table."""
    items = table["items"]
    differ = collections.Counter(frozenset((i["sonnet"], i["opus"])) for i in items if i["sonnet"] != i["opus"])
    out: dict = {
        "sonnet_opus": kappa([(i["sonnet"], i["opus"]) for i in items]),
        "sonnet_sonnet": kappa([(i["sonnet"], i["sonnet_second"]) for i in items if i["sonnet_second"]]),
        "commonest_disagreement": [sorted(differ.most_common(1)[0][0]), differ.most_common(1)[0][1]],
        "bootstrap": {},
        "blocks": {},
        "small_unlabelled_classes": {},
    }
    for model in MODELS:
        pooled = {s: v["pooled"]["class_aware"] for s, v in b3["models"][model]["per_scene"].items()}
        tp = {s: v["tp"] for s, v in pooled.items()}
        mine = [i for i in items if i["model"] == model]
        large = [i for i in mine if i["scene"] in tp]
        for judge in ("opus", "sonnet"):
            per = per_scene_counts(large, judge)
            if any(v["fp"] != per[s]["F"] for s, v in pooled.items()):
                raise ValueError(f"{model}: the items do not add up to the false positives of b3.json")
            for name, scenes in (("all", sorted(tp)), ("excl", sorted(set(tp) - EXCLUDED))):
                out["bootstrap"][f"{model}|{judge}|{name}"] = with_interval(scenes, tp, per)
        rest = [i for i in mine if i["scene"] not in tp]
        out["blocks"][model] = {
            "large": block_summary(large),
            "evaluation": block_summary([i for i in rest if i["scene"] in EVALUATION]),
            "extended": block_summary([i for i in rest if i["scene"] not in EVALUATION]),
        }
        rows = [r for r in table["class_counts"]["rows"] if r[:4] == [model, "large", UNLABELLED, "small"]]
        out["small_unlabelled_classes"][model] = [[r[4], r[5]] for r in sorted(rows, key=lambda r: -r[5])]
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, help="write the bootstrap rows as JSON, rounded to 3 decimals")
    args = p.parse_args()
    table = json.loads((REPO / "docs/tables/n13_verdicts.json").read_text())
    res = results(table, json.loads((REPO / "docs/tables/b3.json").read_text()))
    print("Sonnet and Opus:", res["sonnet_opus"])
    print("Sonnet and second Sonnet:", res["sonnet_sonnet"])
    print("commonest disagreement:", *res["commonest_disagreement"])
    for key, row in res["bootstrap"].items():
        print(key, "  ".join(f"{k} {v:.2f} [{lo:.2f}, {hi:.2f}]" for k, (v, lo, hi) in row.items()))
    for model, blocks in res["blocks"].items():
        for block, b in blocks.items():
            print(f"{model} {block}: {b['fps']} FPs; 0.5 m or more {b['large']}, of them real {b['large_real']}")
            print("  " + ", ".join(f"{c} {n / b['fps']:.2f}" for c, n in b["by_category"].items()))
        print(f"{model} small unlabelled real objects:", res["small_unlabelled_classes"][model][:3])
    if args.out:
        rounded = {key: {k: [round(x, 3) for x in v] for k, v in row.items()} for key, row in res["bootstrap"].items()}
        args.out.write_text(json.dumps(rounded, indent=1) + "\n")


if __name__ == "__main__":
    main()
