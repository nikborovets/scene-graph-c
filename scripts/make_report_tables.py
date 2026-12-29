"""Markdown tables for notebook 08 and the report, generated from ``docs/tables/comparisons.json``.

``comparisons.json`` is written by ``scripts/analyse_comparisons.py`` from the run files; this script only formats it,
so no number in the tables is typed by hand::

    uv run python scripts/make_report_tables.py docs/tables/comparisons.json docs/tables/tables.md
    uv run python scripts/make_report_tables.py docs/tables/comparisons.json --fill docs/report.md
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
EVALUATION = ("0d2ee665be", "9071e139d9")
SCENES = SELECTION + EVALUATION
MODELS = {"sam3": "SAM 3", "gdino_sam2": "GDINO + SAM 2.1"}
SHORT = {"cc5237fd77": "cc5", "acd95847c5": "acd", "f9f95681fd": "f9f", "0d2ee665be": "0d2", "9071e139d9": "9071"}


def f3(x: float | None) -> str:
    return "–" if x is None else f"{x:.3f}"


def f2(x: float | None) -> str:
    return "–" if x is None else f"{x:.2f}"


def ci(c: list[float] | None) -> str:
    return "" if not c else f" [{c[0]:.2f}–{c[1]:.2f}]"


def table(head: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def pooled(v: dict) -> tuple[float, float, float | None]:
    """Pooled precision, recall and in-vocabulary recall (the point estimates of the pooled Wilson intervals)."""
    tp, fp, fn = v["tp"], v["fp"], v["fn"]
    iv = v["tp_in_vocab"] / v["n_removed_in_vocab"] if v.get("n_removed_in_vocab") else None
    return tp / max(tp + fp, 1), tp / max(tp + fn, 1), iv


def main_results(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for sc in SCENES:
            v = d["depth_table"][f"{sc}/{m}/main"]
            p, r, iv = pooled(v)
            kind = "selection" if sc in SELECTION else "evaluation"
            rows.append(
                [
                    name,
                    f"{sc} ({kind})",
                    f3(v["f1"]),
                    f2(p) + ci(v["precision_ci95"]),
                    f2(r) + ci(v["recall_ci95"]),
                    f2(iv) + ci(v["recall_in_vocab_ci95"]),
                    f"{v['tp']}/{v['fp']}/{v['fn']}",
                ]
            )
        sel = mean([d["depth_table"][f"{sc}/{m}/main"]["f1"] for sc in SELECTION])
        ev = mean([d["depth_table"][f"{sc}/{m}/main"]["f1"] for sc in EVALUATION])
        rows.append([name, "**mean: selection / evaluation**", f"**{sel:.3f} / {ev:.3f}**", "", "", "", ""])
    head = ["Model", "Scene", "F1 (seed mean)", "P pooled [95 % CI]", "R pooled [95 % CI]"]
    return table(head + ["In-vocab R pooled [95 % CI]", "TP/FP/FN pooled"], rows)


def ceilings(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for sc in SCENES:
            c = d["ceilings"][f"{sc}/{m}"]
            mo, orc = c["model"], c["oracle"]
            rows.append(
                [
                    name,
                    SHORT[sc],
                    f3(mo["f1"]),
                    f3(orc["f1"]),
                    f2(mo["recall"]),
                    f2(orc["recall"]),
                    f2(mo["anchor_over_removed"]),
                    f2(c["baseline_anchor"]),
                    f2(orc["anchor_over_removed"]),
                ]
            )
    return table(
        [
            "Downstream",
            "Scene",
            "F1 model",
            "F1 oracle masks",
            "R model",
            "R oracle",
            "Anchor acc. model",
            "Anchor acc. baseline",
            "Anchor acc. oracle",
        ],
        rows,
    )


def stage_loss(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for sc in SCENES:
            g = d["ceilings"][f"{sc}/{m}"]["decomposition_model"]
            n = sum(g.values())
            rows.append(
                [
                    name,
                    SHORT[sc],
                    str(n),
                    str(g["a_never_segmented"]),
                    str(g["b_lost_in_lifting"]),
                    str(g["c_lost_in_fusion"]),
                    str(g["d_lost_in_association"]),
                    str(g["e_matched"]),
                ]
            )
    return table(
        [
            "Model",
            "Scene",
            "Removed (3 seeds)",
            "Never segmented",
            "Lost in lifting",
            "Lost in fusion",
            "Lost in association",
            "Matched",
        ],
        rows,
    )


def depth(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for sc in SCENES:
            t = {v: d["depth_table"][f"{sc}/{m}/{v}"] for v in ("main", "mesh", "poserule", "mesh_poserule")}
            rows.append(
                [
                    name,
                    SHORT[sc],
                    f"{f2(t['main']['recall'])} / {f2(t['mesh']['recall'])}",
                    f"{f2(t['poserule']['recall'])} / {f2(t['mesh_poserule']['recall'])}",
                    f"{f3(t['main']['f1'])} / {f3(t['mesh']['f1'])}",
                    f"{f2(t['main']['recall_tau05'])} / {f2(t['mesh']['recall_tau05'])}",
                    f"{_cm(t['main']['centroid_median_tau05'])} / {_cm(t['mesh']['centroid_median_tau05'])}",
                ]
            )
    return table(
        [
            "Model",
            "Scene",
            "R@0.25 iPhone / mesh, all frames",
            "same, pose-rule frames",
            "F1@0.25 iPhone / mesh",
            "R@0.5 iPhone / mesh",
            "Centroid median @0.5 (cm) iPhone / mesh",
        ],
        rows,
    )


def _cm(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.1f}"


def verdicts(d: dict) -> str:
    rows = []
    for key, v in d["depth"].items():
        m, group, frames = key.split("/")
        h1, h2 = v["h1"], v["h2"]
        ci2 = h2["ci95_m"]
        primary = m == "sam3" and group == "evaluation"
        role = "**declared**" if primary else "secondary"
        rows.append(
            [
                MODELS[m],
                group,
                frames,
                role,
                f"{h1['mean_diff']:+.3f} [{h1['ci95'][0]:+.3f}, {h1['ci95'][1]:+.3f}]",
                h1["verdict_h1"] if primary else "– (no verdict)",
                str(h2["n_paired"]),
                "–"
                if h2["median_increase_m"] is None
                else f"{100 * h2['median_increase_m']:+.2f} [{100 * ci2[0]:+.2f}, {100 * ci2[1]:+.2f}]",
                f"{h2['recall_drop_points']:+.1f}",
                h2["verdict_h2"] if primary else "– (no verdict)",
            ]
        )
    return table(
        [
            "Model",
            "Scenes",
            "Frames",
            "Role",
            "H-1: ΔR@0.25 rendered − iPhone [95 % CI]",
            "H-1",
            "H-2: paired (seed, thing) units",
            "H-2: median Δcentroid iPhone − rendered, cm [95 % CI]",
            "R@0.5 drop, points",
            "H-2",
        ],
        rows,
    )


def h3(d: dict) -> str:
    """Pooled recall and precision at tau 0.25, class-aware and class-agnostic, per model and scene group (H-3)."""
    rows = []
    for group, scenes in (("selection", SELECTION), ("evaluation", EVALUATION)):
        for m, name in MODELS.items():
            r: list[str] = [group, name]
            for kind in ("class_aware", "class_agnostic"):
                tp = sum(d["by_tau"][f"{sc}/{m}/0.25/{kind}"]["tp"] for sc in scenes)
                fp = sum(d["by_tau"][f"{sc}/{m}/0.25/{kind}"]["fp"] for sc in scenes)
                fn = sum(d["by_tau"][f"{sc}/{m}/0.25/{kind}"]["fn"] for sc in scenes)
                r += [f"{tp / (tp + fn):.3f} ({tp}/{tp + fn})", f"{tp / (tp + fp):.3f} ({tp}/{tp + fp})"]
            rows.append(r)
    return table(
        ["Scenes", "Model", "R aware (pooled)", "P aware (pooled)", "R agnostic (pooled)", "P agnostic (pooled)"],
        rows,
    )


def vis(d: dict) -> str:
    keys = [("all", "5 scenes"), ("selection", "selection"), ("evaluation", "evaluation")]
    keys += [(sc, SHORT[sc]) for sc in SCENES]
    bins = list(d["vis_recall"]["all/sam3"].keys())
    rows = []
    for m, name in MODELS.items():
        for k, label in keys:
            b = d["vis_recall"][f"{k}/{m}"]
            rows.append([name, label] + [f"{b[x]['tp']}/{b[x]['n']}" if b[x]["n"] else "–" for x in bins])
    return table(["Model", "Scenes"] + [f"{x} frames" for x in bins], rows)


def sizes(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for group, scenes in (("selection", SELECTION), ("evaluation", EVALUATION)):
            agg: dict[str, list[int]] = {}
            for sc in scenes:
                for g, x in d["per_size"][f"{sc}/{m}"].items():
                    a = agg.setdefault(g, [0, 0])
                    a[0] += x["tp"]
                    a[1] += x["n_removed"]
            rows.append([name, group] + [f"{agg[g][0]}/{agg[g][1]}" for g in ("small", "medium", "large")])
    return table(["Model", "Scenes", "small", "medium", "large"], rows)


def taus(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for sc in SCENES:
            r: list[str] = [name, SHORT[sc]]
            for t in ("0.1", "0.25", "0.5"):
                a = d["by_tau"][f"{sc}/{m}/{t}/class_aware"]
                g = d["by_tau"][f"{sc}/{m}/{t}/class_agnostic"]
                r.append(f"{f3(a['f1'])} / {f3(g['f1'])}")
            a = d["by_tau"][f"{sc}/{m}/0.25/class_aware"]
            r.append(f"{f2(a['recall'])} / {f2(a['recall_in_vocab'])}")
            rows.append(r)
    return table(
        [
            "Model",
            "Scene",
            "F1 τ 0.1 aware / agnostic",
            "F1 τ 0.25 aware / agnostic",
            "F1 τ 0.5 aware / agnostic",
            "R@0.25 all / in-vocab (seed means)",
        ],
        rows,
    )


# ---- Part B: notebooks 10 (poses.json), 11 (extended.json) and 12 (b3.json), read next to comparisons.json ----
EXTENDED = ("7b6477cb95", "3864514494", "5eb31827b7", "3db0a1c8f3", "27dd4da69e")
VIS_BINS = ("0", "1-2", "3-5", "6-10", "11-25", "26-50", ">50")
COARSE = ("<=5", "6-25", ">25")
SIZE3 = ("small", "medium", "large")


def _ci2(c: list[float] | None) -> str:
    return "" if not c else f" [{c[0]:.2f}, {c[1]:.2f}]"


def _cell(g: dict) -> str:
    return f"{g['tp']}/{g['n_units']} = {g['recall']:.2f}{_ci2(g['ci95'])}" if g["n_units"] else "–"


def arkit(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        for group in ("selection", "evaluation"):
            r = d["_poses"]["models"][m][group]
            c, a, pr, ce = r["colmap"], r["arkit"], r["paired_recall"], r["centroid_tau05"]
            rows.append(
                [
                    name,
                    group,
                    f"{f3(c['recall'])} / {f3(c['precision'])} / {f3(c['f1'])}",
                    f"{f3(a['recall'])} / {f3(a['precision'])} / {f3(a['f1'])}",
                    f"{f3(c['anchor_over_removed'])} → {f3(a['anchor_over_removed'])}",
                    f"{pr['mean_diff']:+.3f} [{pr['ci95'][0]:+.3f}, {pr['ci95'][1]:+.3f}]",
                    pr["reading"],
                    f"{ce['median_diff_m'] * 100:+.2f} [{ce['ci95_m'][0] * 100:+.2f}, {ce['ci95_m'][1] * 100:+.2f}]",
                ]
            )
    head = ["Model", "Scenes", "COLMAP R / P / F1", "ARKit R / P / F1", "Anchor over removed"]
    head += ["Paired ΔR ARKit − COLMAP [95 % CI]", "Reading", "Δcentroid @0.5, cm [95 % CI]"]
    return table(head, rows)


def arkit_frames(d: dict) -> str:
    rows = []
    for sc, v in d["_poses"]["poses"].items():
        b = d["_poses"]["bad_frames"][sc]["d33_rule"]
        rows.append(
            [
                SHORT.get(sc, sc),
                f"{v['rot_deg']['median']:.2f} / {v['rot_deg']['max']:.1f}",
                f"{v['trans_cm']['median']:.1f} / {v['trans_cm']['max']:.1f}",
                str(b["n_bad"]),
                f"{b['median_depth_cm_colmap']:.1f} → {b['median_depth_cm_arkit']:.1f}",
                str(b["n_bad_fixed_by_arkit"]),
                f"{b['n_other_broken_by_arkit']} of {b['n_other']}",
            ]
        )
    head = ["Scene", "Rotation ARKit vs COLMAP, median / max °", "Translation, median / max cm", "D-33 frames"]
    head += ["Their depth residual COLMAP → ARKit, cm", "Repaired by ARKit", "Good frames broken by ARKit"]
    return table(head, rows)


def _scene_table(per_scene: dict, scenes: tuple[str, ...] | list[str], anchor_label: str) -> list[list[str]]:
    rows = []
    for sc in scenes:
        r = per_scene[sc]
        p, a = r["pooled"]["class_aware"], r["pooled"]["class_agnostic"]
        rows.append(
            [
                sc,
                str(r["n_things"]),
                str(r["n_removed_units"]),
                f"{p['tp']} / {p['fp']} / {p['fn']}",
                f"{f3(p['recall'])} / {f3(p['precision'])} / {f3(p['f1'])}",
                f3(r["class_aware"]["anchor_over_removed"]),
                f"{f3(a['recall'])} / {f3(a['precision'])}",
            ]
        )
    return rows


def _pooled_row(name: str, label: str, e: dict) -> list[str]:
    rd = e["recall_decomposition"]
    n = sum(rd.values())
    pct = lambda k: f"{rd[k] / n:.0%}"  # noqa: E731
    return [
        name,
        label,
        f"{e['tp']} / {e['fp']} / {e['fn']}",
        f"{e['recall']:.3f}{_ci2(e['recall_ci95'])}",
        f"{e['precision']:.3f}{_ci2(e['precision_ci95'])}",
        f"{e['f1']:.3f}",
        f"{pct('a_never_segmented')} / {pct('c_lost_in_fusion')} / {pct('d_lost_in_association')}",
    ]


POOLED_HEAD = ["Model", "Scenes", "TP / FP / FN", "Recall [95 % CI]", "Precision [95 % CI]", "F1"]
POOLED_HEAD += ["Lost: never segmented / fusion / association"]


def extended(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        e = d["_extended"]["models"][m]
        rows.append(_pooled_row(name, "evaluation (2)", e["evaluation_pooled"]))
        rows.append(_pooled_row(name, "extended (5)", e["extended_pooled"]))
    return table(POOLED_HEAD, rows)


def extended_scenes(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        rows += [[name, *r] for r in _scene_table(d["_extended"]["models"][m]["per_scene"], EXTENDED, "anchor")]
    head = ["Model", "Scene", "Things", "Removed units", "TP / FP / FN", "R / P / F1", "Anchor over removed"]
    return table(head + ["Class-agnostic R / P"], rows)


def _breakdown(d: dict, sets: list[tuple[str, str, str]], key: str, groups: tuple[str, ...]) -> str:
    rows = []
    for m, name in MODELS.items():
        for src, field, label in sets:
            if src not in d:
                continue
            g = d[src]["models"][m][field]
            if g is None:
                continue
            rows.append([name, label] + [_cell(g[key][x]) for x in groups])
    return table(["Model", "Scenes"] + list(groups), rows)


def held_out_vis(d: dict) -> str:
    sets = [
        ("_extended", "extended_breakdowns", "extended (5)"),
        ("_extended", "held_out_breakdowns", "held out (2 + 5)"),
    ]
    return _breakdown(d, sets, "frames_visible_coarse", COARSE)


def held_out_sizes(d: dict) -> str:
    sets = [
        ("_extended", "extended_breakdowns", "extended (5)"),
        ("_extended", "held_out_breakdowns", "held out (2 + 5)"),
    ]
    return _breakdown(d, sets, "size", SIZE3)


def _b3_set(b: dict, short: bool = False) -> str:
    """Label of the B3 block: the whole order once no scene is left incomplete, else the prefix."""
    n = len(b["prefix"])
    if b.get("first_scene_not_complete") is None:
        return f"large set ({n})" if short else f"large held-out set ({n})"
    return f"large prefix ({n})" if short else f"large held-out prefix ({n})"


def b3(d: dict) -> str:
    b = d["_b3"]
    rows = []
    for m, name in MODELS.items():
        e = b["models"][m]["prefix_pooled"]
        if e is not None:
            rows.append(_pooled_row(name, _b3_set(b), e))
    return table(POOLED_HEAD, rows)


def b3_breakdowns(d: dict) -> str:
    n = len(d["_b3"]["prefix"])
    sets = [
        ("_b3", "prefix_breakdowns", _b3_set(d["_b3"], short=True)),
        ("_b3", "all_held_out_breakdowns", f"all held out, descriptive (2 + 5 + {n})"),
    ]
    vis_t = _breakdown(d, sets, "frames_visible_coarse", COARSE)
    size_t = _breakdown(d, sets, "size", SIZE3)
    return f"Frames visible:\n\n{vis_t}\n\nSize terciles:\n\n{size_t}"


def b3_scenes(d: dict) -> str:
    rows = []
    for m, name in MODELS.items():
        ps = d["_b3"]["models"][m]["per_scene"]
        rows += [[name, *r] for r in _scene_table(ps, d["_b3"]["prefix"], "anchor")]
    head = ["Model", "Scene", "Things", "Removed units", "TP / FP / FN", "R / P / F1"]
    return table(head + ["Anchor over removed (rule GT, not audited)", "Class-agnostic R / P"], rows)


SECTIONS: dict[str, tuple[str, Any]] = {
    "main": ("Main results (frozen configs, iPhone depth, τ 0.25 class-aware)", main_results),
    "ceilings": ("Oracle-mask ceilings with the same downstream", ceilings),
    "stage": ("Stage loss of removed things (pooled over seeds)", stage_loss),
    "depth": ("Depth source", depth),
    "verdicts": ("H-1 / H-2", verdicts),
    "h3": ("H-3: pooled recall and precision, class-aware and class-agnostic", h3),
    "vis": ("Recall vs frames visible (matched / removed, pooled over seeds)", vis),
    "sizes": ("Recall by size group (R-8 terciles; matched / removed)", sizes),
    "taus": ("τ and class-aware vs class-agnostic", taus),
    "arkit": ("B1: ARKit aligned poses vs COLMAP (τ 0.25 class-aware, pooled over seeds)", arkit),
    "arkit_frames": ("B1: pose difference and the D-33 bad-pose frames", arkit_frames),
    "extended": ("B2: extended held-out scenes, pooled", extended),
    "extended_scenes": ("B2: extended held-out scenes, per scene", extended_scenes),
    "held_out_vis": ("B2: recall by frames visible, held-out scenes", held_out_vis),
    "held_out_sizes": ("B2: recall by size tercile, held-out scenes", held_out_sizes),
    "b3": ("B3: large held-out set (rule GT, not audited), pooled", b3),
    "b3_breakdowns": ("B3: recall by frames visible and size, large held-out set", b3_breakdowns),
    "b3_scenes": ("B3: large held-out set, per scene", b3_scenes),
}
NEEDS = {"arkit": "_poses", "arkit_frames": "_poses", "extended": "_extended", "extended_scenes": "_extended"}
NEEDS |= {"held_out_vis": "_extended", "held_out_sizes": "_extended"}
NEEDS |= {"b3": "_b3", "b3_breakdowns": "_b3", "b3_scenes": "_b3"}
EXTRA = {"_poses": "poses.json", "_extended": "extended.json", "_b3": "b3.json"}


def load(path: Path) -> dict:
    """``comparisons.json`` plus the part B files found next to it (``poses.json``, ``extended.json``, ``b3.json``)."""
    d = json.loads(path.read_text())
    for key, name in EXTRA.items():
        if (path.parent / name).is_file():
            d[key] = json.loads((path.parent / name).read_text())
    return d


OPEN = re.compile(r"^<!-- table:(\w+) -->$")
CLOSE = "<!-- /table -->"


def fill(doc: str, d: dict) -> str:
    """Replace the lines between every ``<!-- table:KEY -->`` and the next ``<!-- /table -->`` line of ``doc``."""
    out: list[str] = []
    lines = doc.split("\n")
    k = 0
    while k < len(lines):
        m = OPEN.match(lines[k])
        out.append(lines[k])
        k += 1
        if not m:
            continue
        end = lines.index(CLOSE, k)  # ValueError if a block is not closed
        if any(OPEN.match(x) for x in lines[k:end]):
            raise ValueError(f"table block {m.group(1)!r} is not closed before the next block")
        out += SECTIONS[m.group(1)][1](d).split("\n")
        out.append(CLOSE)
        k = end + 1
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """``comparisons.json tables.md`` writes all tables; ``comparisons.json --fill doc.md`` fills marked blocks."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2 or {"-h", "--help"} & set(args):
        print(__doc__)
        return 0 if {"-h", "--help"} & set(args) else 2
    d = load(Path(args[0]))
    if args[1] == "--fill":
        for name in args[2:]:
            path = Path(name)
            path.write_text(fill(path.read_text(), d))
            print(f"filled {name}")
        return 0
    parts = ["<!-- generated by scripts/make_report_tables.py from docs/tables/comparisons.json; do not edit -->"]
    for key, (title, fn) in SECTIONS.items():
        if NEEDS.get(key, "comparisons") in d or key not in NEEDS:
            parts += [f"### {title}", "", fn(d), ""]
    Path(args[1]).write_text("\n".join(parts))
    print(f"written {args[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
