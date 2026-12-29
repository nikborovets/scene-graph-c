"""Aggregate the per-scene score files of vocab_score.py: recall, precision, paired scene bootstrap, GPU time.

usage: python scripts/posthoc/vocab_aggregate.py <score dir> <result.json> [--resamples N]

Reads <score dir>/<scene>.json (POSTHOC/n14/score); writes <result.json> (POSTHOC/n14/result_12.json). The numbers of
report section 4.13 and notebook 14 used --resamples 200000; the default is 2000. Pure Python.

Old = the notebook-12 frozen SAM 3 run (24 classes); new = the same frozen config with vocabulary_n14 (56 classes).
Units are (seed, removed thing); recall is pooled over scenes and seeds; the paired scene bootstrap resamples scenes.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

SCENES = ["09c1414f1b", "5f99900f09", "f3685d06a9", "5942004064", "7bc286c1b6", "c5439f4607", "578511c8a9",
          "b0a08200c9", "c50d2d1d42", "f3d64c30f8", "f2dc06b1d2", "3f15a9266d"]  # fmt: skip
EXCLUDED = {"5f99900f09", "b0a08200c9", "f2dc06b1d2", "3f15a9266d"}


def q(v: list[float]) -> list[float]:
    v = sorted(v)
    return [round(v[int(0.025 * len(v))], 4), round(v[min(len(v) - 1, int(0.975 * len(v)))], 4)]


def counts(data: dict, scenes: list[str], fix: bool) -> dict:
    key = "counts_fix1" if fix else "counts"
    out = {}
    for w in ("old", "new"):
        t = collections.Counter()
        for s in scenes:
            for sd in data[s]["runs"][w]["seeds"].values():
                t.update(sd[key])
        out[w] = dict(t)
    return out


def unit_recall(data: dict, scenes: list[str], cat: str | None, fix: bool) -> tuple[int, int, int]:
    o, n = ("old_fix1", "new_fix1") if fix else ("old", "new")
    us = [u for s in scenes for u in data[s]["units"] if cat is None or u["cat"] == cat]
    return len(us), sum(u[o] for u in us), sum(u[n] for u in us)


def block(data: dict, scenes: list[str], fix: bool, resamples: int) -> dict:
    res = {"n_scenes": len(scenes)}
    for cat in (None, "base_in_vocab", "newly_in_vocab", "oov_both"):
        n, a, b = unit_recall(data, scenes, cat, fix)
        rng = random.Random(14)
        diffs = []
        for _ in range(resamples):
            ss = [rng.choice(scenes) for _ in scenes]
            n2, a2, b2 = unit_recall(data, ss, cat, fix)
            if n2:
                diffs.append((b2 - a2) / n2)
        res[cat or "all"] = {
            "units": n,
            "tp_old": a,
            "tp_new": b,
            "recall_old": round(a / n, 4) if n else None,
            "recall_new": round(b / n, 4) if n else None,
            "diff": round((b - a) / n, 4) if n else None,
            "diff_ci": q(diffs) if diffs else None,
        }
    c = counts(data, scenes, fix)
    for w in ("old", "new"):
        tp, fp = c[w]["tp"], c[w]["fp"]
        res[f"precision_{w}"] = round(tp / (tp + fp), 4) if tp + fp else None
        res[f"fp_{w}"] = fp
        res[f"tp_{w}"] = tp
    if fix:
        res["fp_new_new_class"] = sum(
            sd["fps_fix1_new_class"] for s in scenes for sd in data[s]["runs"]["new"]["seeds"].values()
        )
    else:
        res["fp_new_new_class"] = sum(
            f["new_class"] for s in scenes for sd in data[s]["runs"]["new"]["seeds"].values() for f in sd["fps"]
        )
    # unit-level transitions old -> new on base in-vocab units (does the wider vocabulary cost any?)
    o, n = ("old_fix1", "new_fix1") if fix else ("old", "new")
    base = [u for s in scenes for u in data[s]["units"] if u["cat"] == "base_in_vocab"]
    res["base_units_lost"] = sum(u[o] and not u[n] for u in base)
    res["base_units_gained"] = sum(u[n] and not u[o] for u in base)
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("score_dir", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--resamples", type=int, default=2000, help="bootstrap resamples (published: 200000)")
    args = parser.parse_args()
    score_dir, resamples = args.score_dir, args.resamples
    data = {s: json.loads((score_dir / f"{s}.json").read_text()) for s in SCENES if (score_dir / f"{s}.json").exists()}
    missing = [s for s in SCENES if s not in data]

    checks = {s: d["checks"] for s, d in data.items()}
    all_ok = all(all(v for v in c.values()) for c in checks.values())
    kept = [s for s in SCENES if s in data and s not in EXCLUDED]
    sel = [s for s in SCENES if s in data]
    result = {
        "scenes": sel,
        "missing": missing,
        "checks_all_true": all_ok,
        "checks": checks,
        "all12": {"main": block(data, sel, False, resamples), "fix1": block(data, sel, True, resamples)},
        "without_excluded": {
            "main": block(data, kept, False, resamples),
            "fix1": block(data, kept, True, resamples),
        },
    }
    gain = collections.Counter(
        u["n14_class"] for s in sel for u in data[s]["units"] if u["cat"] == "newly_in_vocab" and u["new"]
    )
    units_new = collections.Counter(
        u["n14_class"] for s in sel for u in data[s]["units"] if u["cat"] == "newly_in_vocab"
    )
    fp_new_cls = collections.Counter(
        f["label"] for s in sel for sd in data[s]["runs"]["new"]["seeds"].values() for f in sd["fps"] if f["new_class"]
    )
    result["newly_in_vocab_units_by_class"] = dict(units_new.most_common())
    result["newly_in_vocab_tp_by_class"] = dict(gain.most_common())
    result["new_class_fps_by_label"] = dict(fp_new_cls.most_common())
    g = [data[s]["gpu"] for s in sel]
    result["gpu"] = {
        "seconds_total": round(sum(x["gpu_seconds_total"] for x in g), 1),
        "frames": sum(x["n_frames"] for x in g),
        "per_scene": {s: data[s]["gpu"] for s in sel},
    }
    result["gpu"]["seconds_per_frame"] = round(result["gpu"]["seconds_total"] / result["gpu"]["frames"], 3)
    args.result.write_text(json.dumps(result, indent=1))
    print("missing", missing, "checks ok", all_ok)
    for name in ("all12", "without_excluded"):
        for v in ("main", "fix1"):
            r = result[name][v]
            newly, base = r["newly_in_vocab"], r["base_in_vocab"]
            print(
                name, v, "| all", r["all"]["recall_old"], "->", r["all"]["recall_new"], r["all"]["diff_ci"],
                "| newly", newly["units"], newly["recall_old"], "->", newly["recall_new"],
                "| base", base["recall_old"], "->", base["recall_new"],
                "lost", r["base_units_lost"], "gained", r["base_units_gained"],
                "| P", r["precision_old"], "->", r["precision_new"], "FP", r["fp_old"], "->", r["fp_new"],
                "new-class FP", r["fp_new_new_class"],
            )  # fmt: skip
    print(
        "gpu", result["gpu"]["seconds_total"], "s,", result["gpu"]["frames"], "frames,",
        result["gpu"]["seconds_per_frame"], "s/frame",
    )  # fmt: skip


if __name__ == "__main__":
    main()
