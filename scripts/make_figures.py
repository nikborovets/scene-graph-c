"""Report figures from ``docs/tables/comparisons.json`` (no number is typed by hand)::

    uv run --group figures python scripts/make_figures.py docs/tables/comparisons.json docs/figures

Writes ``stage_loss.png``, ``selection_vs_heldout.png``, ``recall_vs_frames_visible.png`` and, when
``extended.json`` (and ``b3.json``) lie next to the input, ``held_out_frames_visible.png``, and when
``n15_pr.json`` does, ``pr_curve.png`` (notebook 15; each also as ``.svg``).
Colours: a categorical palette in a fixed slot order; SAM 3 is always slot 1 and
Grounding DINO + SAM 2.1 slot 2. Light-mode slots below 3:1 contrast carry direct labels.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
EVALUATION = ("0d2ee665be", "9071e139d9")
SCENES = SELECTION + EVALUATION
MODELS = {"sam3": "SAM 3", "gdino_sam2": "Grounding DINO + SAM 2.1"}
SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # reference palette, light mode, slots 1-4
MODEL_COLOR = {"sam3": SLOT[0], "gdino_sam2": SLOT[1]}
TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
# Where a removed thing was lost: greys, and green for "matched", because blue and orange stand for the two models.
STAGE_COLOR = ["#5b6670", "#a3adb5", "#d3d9dd", "#0b6a5a"]


def style(ax: plt.Axes) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def label(sc: str) -> str:
    return f"{sc[:6]}\n{'selection' if sc in SELECTION else 'held out'}"


def save(fig: plt.Figure, out: Path, name: str) -> None:
    for ext in ("png", "svg"):
        meta = {"Date": None} if ext == "svg" else {}  # no timestamp: regenerating gives identical files
        fig.savefig(out / f"{name}.{ext}", dpi=200, bbox_inches="tight", facecolor=SURFACE, metadata=meta)
    plt.close(fig)


def stage_loss(d: dict, out: Path) -> None:
    stages = [
        ("a_never_segmented", "no usable mask (never segmented)"),
        ("c_lost_in_fusion", "lost in fusion"),
        ("d_lost_in_association", "lost in association"),
        ("e_matched", "matched"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, (m, name) in zip(axes, MODELS.items(), strict=True):
        style(ax)
        for i, sc in enumerate(SCENES):
            g = d["ceilings"][f"{sc}/{m}"]["decomposition_model"]
            n = sum(g.values())
            bottom = 0.0
            for j, (key, _) in enumerate(stages):
                share = g[key] / n
                if share > 0:
                    ax.bar(i, share, 0.62, bottom=bottom, color=STAGE_COLOR[j], edgecolor=SURFACE, linewidth=2)
                    if share >= 0.07:
                        ink = SURFACE if j in (0, 3) else TEXT
                        ax.text(i, bottom + share / 2, str(g[key]), ha="center", va="center", fontsize=8, color=ink)
                bottom += share
            ax.text(i, 1.02, f"n={n}", ha="center", va="bottom", fontsize=8, color=TEXT2)
        ax.axvline(2.5, color=TEXT2, linewidth=0.8, linestyle=(0, (3, 3)))
        ax.set_xticks(range(len(SCENES)), [label(s) for s in SCENES])
        ax.set_title(name, fontsize=11, color=TEXT, loc="left")
        ax.set_ylim(0, 1.1)
    axes[0].set_ylabel("share of removed things (3 seeds pooled)", color=TEXT2, fontsize=9)
    handles = [plt.Rectangle((0, 0), 1, 1, color=STAGE_COLOR[j]) for j in range(len(stages))]
    fig.legend(handles, [s for _, s in stages], loc="upper center", ncol=4, frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 1.04))  # fmt: skip
    fig.text(0.01, -0.03, "Lost in lifting is 0 everywhere. Segment labels are counts of (seed, thing) units.",
             fontsize=8, color=TEXT2)  # fmt: skip
    save(fig, out, "stage_loss")


def selection_vs_heldout(d: dict, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0), sharey=True)
    for ax, (m, name) in zip(axes, MODELS.items(), strict=True):
        style(ax)
        c = MODEL_COLOR[m]
        model = [d["ceilings"][f"{sc}/{m}"]["model"]["f1"] for sc in SCENES]
        oracle = [d["ceilings"][f"{sc}/{m}"]["oracle"]["f1"] for sc in SCENES]
        for i, (a, b) in enumerate(zip(model, oracle, strict=True)):
            ax.plot([i, i], [a, b], color=GRID, linewidth=2, zorder=1)
        ax.scatter(range(len(SCENES)), oracle, s=70, facecolor=SURFACE, edgecolor=c, linewidth=2, zorder=2)
        ax.scatter(range(len(SCENES)), model, s=70, color=c, edgecolor=SURFACE, linewidth=2, zorder=3)
        for i, (a, b) in enumerate(zip(model, oracle, strict=True)):
            ax.text(i + 0.12, a, f"{a:.2f}", va="center", fontsize=8, color=TEXT)
            ax.text(i + 0.12, b, f"{b:.2f}", va="center", fontsize=8, color=TEXT2)
        sel = sum(model[:3]) / 3
        ev = sum(model[3:]) / 2
        ax.axvline(2.5, color=TEXT2, linewidth=0.8, linestyle=(0, (3, 3)))
        ax.set_xticks(range(len(SCENES)), [label(s) for s in SCENES])
        ax.set_title(
            f"{name}\nmean F1 {sel:.3f} on selection scenes, {ev:.3f} held out", fontsize=10.5, color=TEXT, loc="left"
        )
        ax.set_xlim(-0.4, len(SCENES) - 0.4)
        ax.set_ylim(0, 1.08)
    axes[0].set_ylabel("F1 at τ 0.25 m, class-aware (mean of 3 seeds)", color=TEXT2, fontsize=9)
    marks = [("ground-truth masks, same 3D steps", SURFACE, TEXT2), ("real pipeline", TEXT2, SURFACE)]
    handles = [
        plt.Line2D([], [], linestyle="none", marker="o", markersize=8, mfc=face, mec=edge, mew=2, label=t)
        for t, face, edge in marks
    ]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.09))
    save(fig, out, "selection_vs_heldout")


def recall_vs_frames(d: dict, out: Path) -> None:
    bins = list(d["vis_recall"]["all/sam3"].keys())
    fig, ax = plt.subplots(figsize=(9, 4.0))
    style(ax)
    w = 0.38
    for k, (m, name) in enumerate(MODELS.items()):
        b = d["vis_recall"][f"all/{m}"]
        xs = [i + (k - 0.5) * w for i in range(len(bins))]
        ys = [b[x]["recall"] or 0.0 for x in bins]
        ax.bar(xs, ys, w, color=MODEL_COLOR[m], edgecolor=SURFACE, linewidth=2, label=name)
        for x, y, key in zip(xs, ys, bins, strict=True):
            ax.text(x, y + 0.015, f"{b[key]['tp']}/{b[key]['n']}", ha="center", va="bottom", fontsize=7, color=TEXT)
    ax.set_xticks(range(len(bins)), bins)
    ax.set_xlabel("stored frames in which the removed thing covers ≥ 50 depth pixels", color=TEXT2, fontsize=9)
    ax.set_ylabel("recall at τ 0.25 m (matched / removed)", color=TEXT2, fontsize=9)
    ax.set_ylim(0, 0.6)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    sel_min = min(r["frames_visible"] for sc in SELECTION for r in d["vis_rows"][f"{sc}/sam3"])
    ax.set_title(f"Five scenes pooled; every removed thing of the selection scenes is visible in ≥ {sel_min} frames",
                 fontsize=10, color=TEXT, loc="left")  # fmt: skip
    save(fig, out, "recall_vs_frames_visible")


def held_out_frames(d: dict, out: Path) -> None:
    """Recall by frames visible on all held-out scenes (notebooks 11 and 12), with the cluster-bootstrap intervals."""
    sets = [("_extended", "held_out_breakdowns", "held out: 2 evaluation + 5 extended scenes")]
    if "_b3" in d and d["_b3"]["prefix"]:
        n = len(d["_b3"]["prefix"])
        sets.append(("_b3", "all_held_out_breakdowns", f"+ {n} large held-out scenes (rule GT, not audited)"))
    groups = ("<=5", "6-25", ">25")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0), sharey=True)
    w = 0.8 / len(sets)
    for ax, (m, name) in zip(axes, MODELS.items(), strict=True):
        style(ax)
        for k, (src, field, lab) in enumerate(sets):
            g = d[src]["models"][m][field]["frames_visible_coarse"]
            xs = [i + (k - (len(sets) - 1) / 2) * w for i in range(len(groups))]
            ys = [g[x]["recall"] or 0.0 for x in groups]
            lo = [y - g[x]["ci95"][0] for x, y in zip(groups, ys, strict=True)]
            hi = [g[x]["ci95"][1] - y for x, y in zip(groups, ys, strict=True)]
            solid = k == 0
            fill, edge = (MODEL_COLOR[m], SURFACE) if solid else (SURFACE, MODEL_COLOR[m])
            ax.bar(xs, ys, w, color=fill, edgecolor=edge, linewidth=2, label=lab, zorder=2)
            ax.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor=TEXT2, elinewidth=1, capsize=3, zorder=3)
            for x, key in zip(xs, groups, strict=True):
                ax.text(x, g[key]["ci95"][1] + 0.012, f"{g[key]['tp']}/{g[key]['n_units']}", ha="center", va="bottom",
                        fontsize=7, color=TEXT)  # fmt: skip
        ax.set_xticks(range(len(groups)), ["≤ 5 frames", "6–25 frames", "> 25 frames"])
        ax.set_title(name, fontsize=11, color=TEXT, loc="left")
        ax.set_ylim(0, 0.5)
        ax.legend(frameon=False, fontsize=8, loc="upper left")
    axes[0].set_ylabel("recall at τ 0.25 m (matched / removed units)", color=TEXT2, fontsize=9)
    fig.text(0.01, -0.02, "Bars: pooled recall; whiskers: 95 % bootstrap over things (seeds resampled together).",
             fontsize=8, color=TEXT2)  # fmt: skip
    save(fig, out, "held_out_frames_visible")


PR_SWEEPS = {  # notebook 15: the declared sweeps as (name, keys "min_score|min_support"), frozen point included
    "sam3": [
        ("min_score (support 0.8)", [f"{x}|0.8" for x in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]),
        ("min_support (score 0.7)", [f"0.7|{x}" for x in (0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]),
        ("both loosened", ["0.7|0.8", "0.6|0.7", "0.5|0.6", "0.4|0.5"]),
    ],
    "gdino_sam2": [
        ("min_score (support 0.2)", [f"{x}|0.2" for x in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6)]),
        ("min_support (score 0.4)", [f"0.4|{x}" for x in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)]),
        ("both loosened", ["0.4|0.2", "0.3|0.1", "0.25|0.1"]),
    ],
}
PR_FROZEN = {"sam3": "0.7|0.8", "gdino_sam2": "0.4|0.2"}
PR_LABEL_AT = {  # free places for the labels of the frozen points, in axes coordinates
    "sam3": {"dev": (0.30, 0.93), "conf": (0.02, 0.10)},
    "gdino_sam2": {"dev": (0.45, 0.93), "conf": (0.02, 0.10)},
}


def pr_curve(d: dict, out: Path) -> None:
    """Notebook 15: pooled recall against label precision per model and sweep (development solid, confirmation
    dashed)."""
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    for ax, (m, name) in zip(axes, MODELS.items(), strict=True):
        style(ax)
        ax.xaxis.grid(True, color=GRID, linewidth=0.8)
        for which, ls, lab in (("dev", "-", "development"), ("conf", (0, (4, 3)), "confirmation")):
            r = d.get(which)
            if not r:
                continue
            pts = {p["key"]: p for p in r["models"][m]["points"]}
            for j, (_sweep, keys) in enumerate(PR_SWEEPS[m]):
                xs = [pts[k]["recall"] for k in keys]
                ys = [pts[k]["precision"] for k in keys]
                face = SLOT[j] if which == "dev" else SURFACE
                ax.plot(xs, ys, color=SLOT[j], linestyle=ls, linewidth=2, marker="o", markersize=5,
                        markerfacecolor=face, markeredgecolor=SLOT[j])  # fmt: skip
            f = pts[PR_FROZEN[m]]
            ax.plot(f["recall"], f["precision"], marker="*", markersize=15, color=TEXT, markeredgecolor=SURFACE,
                    linestyle="none", zorder=5)  # fmt: skip
            ax.annotate(f"frozen, {lab}", (f["recall"], f["precision"]), xytext=PR_LABEL_AT[m][which],
                        textcoords="axes fraction", fontsize=8, color=TEXT, zorder=6,
                        arrowprops={"arrowstyle": "-", "color": TEXT2, "linewidth": 0.8, "shrinkB": 7})  # fmt: skip
        ax.set_title(name, fontsize=11, color=TEXT, loc="left")
        ax.set_xlabel("pooled recall at τ 0.25 m (class-aware)", color=TEXT2, fontsize=9)
    axes[0].set_ylabel("pooled precision against the labels", color=TEXT2, fontsize=9)
    sweeps = ["score threshold varied", "support ratio varied", "both loosened together"]
    handles = [plt.Line2D([], [], color=SLOT[j], linewidth=2, label=t) for j, t in enumerate(sweeps)]
    handles += [
        plt.Line2D([], [], color=TEXT2, linewidth=2, marker="o", markersize=5, label="development (filled)"),
        plt.Line2D([], [], color=TEXT2, ls=(0, (4, 3)), marker="o", mfc=SURFACE, label="confirmation (open)"),
        plt.Line2D([], [], color=TEXT, marker="*", markersize=12, linestyle="none", label="frozen point"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=8, bbox_to_anchor=(0.5, -0.1))
    fig.text(0.01, -0.14, "Each point: one setting, 3 seeds, pooled over the scenes of its set. Development: 3 "
             "selection + 20 diagnosis-half scenes; confirmation: 20 confirmation-half scenes.",
             fontsize=8, color=TEXT2)  # fmt: skip
    save(fig, out, "pr_curve")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2 or {"-h", "--help"} & set(args):
        print(__doc__)
        return 0 if {"-h", "--help"} & set(args) else 2
    path = Path(args[0])
    d = json.loads(path.read_text())
    for key, name in (("_extended", "extended.json"), ("_b3", "b3.json"), ("_pr", "n15_pr.json")):
        if (path.parent / name).is_file():
            d[key] = json.loads((path.parent / name).read_text())
    out = Path(args[1])
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none", "svg.hashsalt": "scene-graph-c"})
    stage_loss(d, out)
    selection_vs_heldout(d, out)
    recall_vs_frames(d, out)
    written = "stage_loss,selection_vs_heldout,recall_vs_frames_visible"
    if "_extended" in d:
        held_out_frames(d, out)
        written += ",held_out_frames_visible"
    if "_pr" in d:
        pr_curve(d["_pr"], out)
        written += ",pr_curve"
    print(f"written {out}/{{{written}}}.{{png,svg}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
