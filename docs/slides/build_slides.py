"""Build ``scene-graph-c-slides.pdf`` from ``slides.html`` with headless Chrome::

    uv run --with pypdf python docs/slides/build_slides.py

The text of the slides is in ``slides.html``. Every ``<!-- chart:NAME -->`` in it is replaced by a vector drawing made
here from ``docs/tables/*.json``, ``examples/toy_graph.json`` or ``scene_graph_c.synthetic``. No ScanNet++ image, depth,
mesh or point cloud is read, and the PDF holds no raster image at all.
Set ``CHROME`` if the browser is not found.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

import numpy as np
from pypdf import PdfReader, PdfWriter

from scene_graph_c import lifting, synthetic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TABLES = ROOT / "docs" / "tables"
PDF = HERE / "scene-graph-c-slides.pdf"
CHROMES = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "google-chrome", "chromium")

SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
SCENES = (*SELECTION, "0d2ee665be", "9071e139d9")
MODELS = {"sam3": "SAM 3", "gdino_sam2": "Grounding DINO + SAM 2.1"}
COLOR = {"sam3": "#257de0", "gdino_sam2": "#f47230"}  # the model colours of docs/figures
INK, SOFT, GRID, FURNITURE = "#191919", "#555c63", "#e2e5e8", "#eef1f3"
BACK, MISSED, EXTRA, EXTRA_FILL = "#0b6a5a", "#a3324a", "#8a5a00", "#fdf1d6"

# Report section 4.11, full adjudication, large held-out set: label, final categories, size (None = any), colours.
FP_GROUPS = [
    ("real object, not labelled, under 0.5 m", ("real_unlabelled_object",), "small", "#0b6a5a", "#ffffff"),
    ("real, 0.5 m or more (outside our definition)", ("real_unlabelled_object",), "large", "#4fa393", INK),
    ("real object, labelled as something else", ("real_object_other_label",), None, "#a9d5cb", INK),
    ("duplicate or fragment", ("duplicate_or_fragment",), None, "#8b949c", INK),
    ("part of furniture", ("furniture_or_structure_part",), None, "#c3c9ce", INK),
    ("nothing there, beyond 0.25 m, or unsure", ("nothing_there", "right_object_wrong_place", "unsure"), None,
     "#e0a5b0", INK),
]  # fmt: skip


def load(name: str) -> dict:
    return json.loads((TABLES / name).read_text())


def text(x: float, y: float, s: str, size: int = 15, anchor: str = "start", fill: str = INK, weight: int = 400) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
        f'font-weight="{weight}">{escape(s)}</text>'
    )


def line(x1: float, y1: float, x2: float, y2: float, color: str = GRID, width: float = 1, dash: str = "") -> str:
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
        f'stroke-width="{width}"{extra}/>'
    )


def rect(
    x: float, y: float, w: float, h: float, fill: str, rx: float = 0, stroke: str = "none", extra: str = ""
) -> str:
    return (
        f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{rx}" fill="{fill}" '
        f'stroke="{stroke}" {extra}/>'
    )


def dot(x: float, y: float, color: str, hollow: bool = False, r: float = 7) -> str:
    fill, stroke, width = ("#ffffff", color, 3) if hollow else (color, "#ffffff", 1.5)
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def svg(w: int, h: int, label: str, parts: list[str], top: int = 0) -> str:
    head = f'<svg viewBox="0 {top} {w} {h - top}" role="img" aria-label="{escape(label, quote=True)}">'
    return head + "".join(parts) + "</svg>"


def scene_label(scene: str) -> tuple[str, str]:
    return scene[:6], "selection" if scene in SELECTION else "held out"


# ---------------------------------------------------------------------------------------------------- toy graph


def toy(w: int, h: int, size: int, cup: str, bottle: bool = False) -> str:
    """``examples/toy_graph.json`` as a tree. ``cup`` is removed, gone or back; ``bottle`` adds a node."""
    g = json.loads((ROOT / "examples" / "toy_graph.json").read_text())
    labels = {n["id"]: n["label"] for n in g["nodes"]}
    level = {n["id"]: n["level"] for n in g["nodes"]}
    edges = [(e["source"], e["target"], e["type"]) for e in g["edges"]]
    things = [n["id"] for n in g["nodes"] if n["level"] == "thing"]
    if bottle:
        labels["bottle"], level["bottle"] = "bottle", "thing"
        edges.append(("counter", "bottle", "on"))
        things.append("bottle")
    slots = 5  # the bottle's place stays free, so that the drawings line up
    box = w / slots
    xs = {t: (i + 0.5) * box for i, t in enumerate(things)}
    for lev in ("anchor", "room", "place"):
        for n in (k for k, v in level.items() if v == lev):
            kids = [xs[b] for a, b, _ in edges if a == n and b != "bottle"]
            xs[n] = sum(kids) / len(kids)
    xs["counter"] = xs["kitchen"] = 4 * box  # between the cup and the free place
    rows = {"place": 0.1, "room": 0.37, "anchor": 0.64, "thing": 0.91}
    ys = {n: rows[level[n]] * h for n in level}
    bh = size * 1.9
    out = []
    for a, b, kind in edges:
        if b == "cup" and cup == "gone":
            continue
        colour, width, dash = "#9aa3ab", 1.5, ""
        if b == "cup" and cup == "removed":
            colour, dash = MISSED, "5 4"
        elif b == "cup" and cup == "back":
            colour, width = BACK, 3
        elif b == "bottle":
            colour, width = EXTRA, 2
        y1, y2 = ys[a] + bh / 2, ys[b] - bh / 2
        out.append(line(xs[a], y1, xs[b], y2, colour, width, dash))
        if kind != "hierarchy":
            mx, my = (xs[a] + xs[b]) / 2, (y1 + y2) / 2
            out.append(rect(mx - size * 0.75, my - size * 0.65, size * 1.5, size * 1.3, "#ffffff"))
            out.append(text(mx, my + size * 0.33, kind, size - 1, "middle", SOFT))
    for n, lab in labels.items():
        if n == "cup" and cup == "gone":
            continue
        fill, stroke, ink, extra, weight = "#ffffff", "#7a848c", INK, 'stroke-width="1.5"', 400
        if level[n] != "thing":
            fill, stroke = FURNITURE, "none"
        if n == "cup" and cup == "removed":
            stroke, ink, extra = MISSED, MISSED, 'stroke-width="2" stroke-dasharray="5 4"'
        elif n == "cup" and cup == "back":
            fill = stroke = BACK
            ink, weight = "#ffffff", 700
        elif n == "bottle":
            fill, stroke, ink, extra = EXTRA_FILL, EXTRA, EXTRA, 'stroke-width="2"'
        bw = max(len(lab) * size * 0.58 + size * 1.2, size * 3.4)
        out.append(rect(xs[n] - bw / 2, ys[n] - bh / 2, bw, bh, fill, 6, stroke, extra))
        out.append(text(xs[n], ys[n] + size * 0.35, lab, size, "middle", ink, weight))
    return svg(w, h, "Toy scene graph: apartment, rooms, furniture and small objects", out)


# ---------------------------------------------------------------------------------------------- synthetic lifting


def lifting_figure() -> str:
    """Depth, mask and lifted points of the synthetic test scene (a box on a floor), as vector cells."""
    pose = synthetic.default_pose()
    depth, labels = synthetic.render(pose)
    mask = labels == synthetic.LABEL_BOX
    v, u = np.nonzero(mask)
    w, h = 60, 50
    u0, v0 = int(u.mean()) - w // 2, int(v.mean()) - h // 2
    view = depth[v0 : v0 + h, u0 : u0 + w]
    near, far = view.min(), view.max()
    cell, size = 5.0, (300, 250)
    out = []
    x0 = 0.0
    y0 = 34.0
    for j in range(h):  # runs of equal colour become one cell, which keeps the file small
        for field in ("depth", "mask"):
            ox = x0 if field == "depth" else 440.0
            colours = []
            for i in range(w):
                if field == "depth":
                    q = round(float((view[j, i] - near) / (far - near)) * 47) / 47
                    colours.append("#{:02x}{:02x}{:02x}".format(*(round(a + (b - a) * q) for a, b in
                                                                 ((20, 218), (74, 232), (92, 238)))))  # fmt: skip
                else:
                    colours.append(BACK if mask[v0 + j, u0 + i] else "#e6eaec")
            start = 0
            for i in range(1, w + 1):
                if i == w or colours[i] != colours[start]:
                    wide = (i - start) * cell + (0.4 if i < w else 0)
                    tall = cell + (0.4 if j < h - 1 else 0)
                    out.append(rect(ox + start * cell, y0 + j * cell, wide, tall, colours[start]))
                    start = i
    points = lifting.transform_points(pose, lifting.backproject(u, v, depth[mask], synthetic.K))
    # Orthographic view from another side, so that the points visibly are 3D and not the image again.
    side = synthetic.look_at(eye=(1.3, -0.45, 0.75), target=(0.0, 0.0, 0.1))
    scale, cx, cy = 720.0, 880.0 + size[0] / 2, y0 + size[1] / 2

    def flat(p: np.ndarray) -> np.ndarray:
        cam = lifting.transform_points(lifting.invert_pose(side), np.atleast_2d(p))
        return np.stack([cx + scale * cam[:, 0], cy + scale * cam[:, 1]], 1)

    out.append(rect(880, y0, *size, "#f7f9fa"))
    out += [f'<circle cx="{a:.1f}" cy="{b:.1f}" r="1.7" fill="{BACK}"/>' for a, b in flat(points)]
    low, high = synthetic.BOX_MIN, synthetic.BOX_MAX
    corners = np.array([[(low, high)[k >> d & 1][d] for d in range(3)] for k in range(8)])
    flat_corners = flat(corners)
    for a in range(8):
        for d in range(3):
            b = a | 1 << d
            if b != a:
                out.append(line(*flat_corners[a], *flat_corners[b], INK, 1.6))
    for ox, t in ((0, "depth image"), (440, "object mask"), (880, "3D points and box")):
        out.append(text(ox, 20, t, 17, weight=700))
    for ox, t in ((370, "+"), (810, "→")):
        out.append(text(ox, y0 + size[1] / 2 + 12, t, 38, "middle", SOFT))
    return svg(1180, 288, "Synthetic box: depth image, object mask, lifted 3D points with the box outline", out)


# ------------------------------------------------------------------------------------------------------- charts


def main_result(d: dict) -> str:
    w, h, top, bottom = 790, 440, 78, 370
    out = [dot(8, 14, SOFT, True, 6), text(22, 19, "ground-truth masks, same 3D steps", 15)]
    out += [dot(300, 14, SOFT, r=7), text(314, 19, "real masks, frozen settings", 15)]

    def y(f1: float) -> float:
        return bottom - f1 * (bottom - top)

    for tick in (0, 0.25, 0.5, 0.75, 1):
        out += [line(40, y(tick), w, y(tick)), text(32, y(tick) + 5, f"{tick:g}", 14, "end", SOFT)]
    for k, (m, name) in enumerate(MODELS.items()):
        x0 = 50 + k * 380
        out.append(text(x0, 54, name, 17, weight=700))
        out.append(line(x0 + 3 * 70 + 6, top - 8, x0 + 3 * 70 + 6, bottom, SOFT, 1, "4 4"))
        for i, scene in enumerate(SCENES):
            c = d["ceilings"][f"{scene}/{m}"]
            real, oracle = c["model"]["f1"], c["oracle"]["f1"]
            x = x0 + 18 + i * 70 + (12 if i > 2 else 0)
            out.append(line(x, y(real), x, y(oracle), "#cdd3d8", 2))
            out += [dot(x, y(oracle), COLOR[m], True), dot(x, y(real), COLOR[m], r=8)]
            out += [
                text(x + 12, y(oracle) + 5, f"{oracle:.2f}", 14, fill=SOFT),
                text(x + 12, y(real) + 5, f"{real:.2f}", 14),
            ]
            out.append(text(x, bottom + 22, scene_label(scene)[0], 13, "middle", SOFT))
        out.append(text(x0 + 88, bottom + 46, "selection", 15, "middle"))
        out.append(text(x0 + 275, bottom + 46, "held out", 15, "middle"))
    return svg(w, h, "F1 per scene with real masks and with ground-truth masks, for both models", out)


def three_sets(d: dict, extended: dict, large: dict, poses: dict) -> str:
    w, h = 1180, 366
    rows = [
        ("3 selection scenes", "settings were chosen here"),
        ("2 held-out scenes", "main test, audited edges"),
        ("5 more scenes", "audited, partly seen before"),
        ("40 more scenes", "blind, edges not audited"),
    ]
    panels = [("recall", 300, 330), ("precision", 670, 300), ("f1", 1010, 150)]
    top, step = 66, 74
    out = []
    for key, x0, width in panels[:2]:
        out.append(text(x0, 24, {"recall": "Recall", "precision": "Precision against the labels"}[key], 17, weight=700))
        for tick in (0, 0.2, 0.4, 0.6):
            x = x0 + tick / 0.6 * (width - 45)
            out += [line(x, 40, x, top + 4 * step - 26), text(x, top + 4 * step - 6, f"{tick:g}", 14, "middle", SOFT)]
    out.append(text(1010, 24, "F1 (pooled)", 17, weight=700))
    for i, (name, note) in enumerate(rows):
        y = top + i * step
        units = {}
        for k, m in enumerate(MODELS):
            sel = poses["models"][m]["selection"]["colmap"]
            r = [sel, extended["models"][m]["evaluation_pooled"], extended["models"][m]["extended_pooled"],
                 large["models"][m]["prefix_pooled"]][i]  # fmt: skip
            units[m] = r["tp"] + r["fn"]
            yy = y + k * 25
            for key, x0, width in panels[:2]:
                sx = (width - 45) / 0.6
                ci = r.get(f"{key}_ci95")
                if ci:
                    out.append(line(x0 + ci[0] * sx, yy, x0 + ci[1] * sx, yy, COLOR[m], 2.5))
                end = x0 + (ci[1] if ci else r[key]) * sx
                out += [dot(x0 + r[key] * sx, yy, COLOR[m]), text(end + 12, yy + 5, f"{r[key]:.3f}", 15)]
            out += [dot(1016, yy, COLOR[m]), text(1032, yy + 5, f"{r['f1']:.3f}", 15)]
        n = units["sam3"]
        out += [text(0, y + 4, name, 17, weight=700), text(0, y + 24, note, 14, fill=SOFT)]
        out.append(text(0, y + 41, f"{n} removed objects", 14, fill=SOFT))
        if i:
            out.append(line(0, y - 22, w, y - 22))
    return svg(w, h, "Pooled recall, precision and F1 on the selection scenes and the three held-out sets", out)


# Greys for the losses and green for "found": blue and orange stand for the two models in this deck.
STAGES = [
    ("a_never_segmented", "no usable mask", "#5b6670", "#ffffff"),
    ("c_lost_in_fusion", "lost in fusion", "#a3adb5", INK),
    ("d_lost_in_association", "lost in association", "#d3d9dd", INK),
    ("e_matched", "found", BACK, "#ffffff"),
]


def stage_loss(d: dict) -> str:
    w, h, full = 790, 440, 270
    out = []
    for k, (m, name) in enumerate(MODELS.items()):
        x0 = 90 + k * 390
        out.append(text(x0, 58, name, 17, weight=700))
        for i, scene in enumerate(SCENES):
            g = d["ceilings"][f"{scene}/{m}"]["decomposition_model"]
            n = sum(g.values())
            y = 78 + i * 66 + (18 if i > 2 else 0)
            if k == 0:
                a, b = scene_label(scene)
                out += [text(0, y + 15, a, 14), text(0, y + 32, b, 13, fill=SOFT)]
            x = float(x0)
            for key, _, colour, ink in STAGES:
                if not g[key]:
                    continue
                width = g[key] / n * full
                out.append(rect(x, y, max(width - 2, 1), 34, colour, 3))
                if width > 17:
                    out.append(text(x + width / 2 - 1, y + 22, str(g[key]), 14, "middle", ink))
                x += width
            out.append(text(x0 + full + 6, y + 22, f"of {n}", 13, fill=SOFT))
    return svg(w, h, "Stage at which each removed object was lost, per scene and model", out, top=38)


def frames_visible(d: dict) -> str:
    w, h, top, bottom = 790, 410, 50, 335
    bins = list(d["vis_recall"]["all/sam3"])
    out = []

    def y(r: float) -> float:
        return bottom - r / 0.5 * (bottom - top)

    for tick in (0, 0.1, 0.2, 0.3, 0.4, 0.5):
        out += [line(46, y(tick), w, y(tick)), text(38, y(tick) + 5, f"{tick:g}", 14, "end", SOFT)]
    for i, b in enumerate(bins):
        x = 98 + i * 106
        for k, m in enumerate(MODELS):
            r = d["vis_recall"][f"all/{m}"][b]
            v, xx = r["recall"] or 0, x + (k - 1) * 40
            if v:
                out.append(rect(xx + 1, y(v), 38, bottom - y(v), COLOR[m], 3))
            out.append(text(xx + 20, y(v) - 6, f"{r['tp']}/{r['n']}", 14, "middle"))
        out.append(text(x, bottom + 22, b.replace("-", "–").replace(">", "> "), 15, "middle"))
    out.append(
        text(418, bottom + 50, "stored frames in which the object covers at least 50 depth pixels", 15, "middle", SOFT)
    )
    return svg(
        w, h, "Recall by number of frames in which the object is visible, both models, five scenes pooled", out, top=32
    )


def fp_shares(verdicts: dict, model: str) -> tuple[int, list[int]]:
    """False positives of a model on the 40 scenes: their number and the rounded percentages of ``FP_GROUPS``."""
    rows = [(final, size, n) for m, where, final, size, _, n in verdicts["class_counts"]["rows"]
            if m == model and where == "large"]  # fmt: skip
    total = sum(n for *_, n in rows)
    counts = [sum(n for f, s, n in rows if f in cats and size in (None, s)) for _, cats, size, *_ in FP_GROUPS]
    assert sum(counts) == total
    return total, [round(100 * c / total) for c in counts]


def false_positives(verdicts: dict) -> str:
    w, h = 760, 400
    out = []
    for i, (name, _cats, _size, colour, _ink) in enumerate(FP_GROUPS):
        x, y = (i % 2) * 390, 14 + (i // 2) * 28
        out += [rect(x, y - 11, 14, 14, colour, 3), text(x + 22, y + 1, name, 15)]
    for k, (model, name) in enumerate(MODELS.items()):
        y = 150 + k * 122
        n, shares = fp_shares(verdicts, model)
        out += [text(0, y - 12, name, 17, weight=700), text(w, y - 12, f"{n:,} false positives", 15, "end", SOFT)]
        x = 0.0
        for share, (*_, colour, ink) in zip(shares, FP_GROUPS, strict=True):
            width = share / sum(shares) * w
            if not width:
                continue
            out.append(rect(x, y, width - 2, 52, colour, 4))
            out.append(text(x + width / 2 - 1, y + 32, f"{share} %" if width > 50 else str(share), 16, "middle", ink))
            x += width
        real = sum(shares[:3]) / sum(shares) * w
        out.append(line(1, y + 62, real - 3, y + 62, BACK, 2))
        out.append(text(real / 2, y + 82, f"{sum(shares[:3])} % judged to be real objects", 16, "middle", BACK, 700))
    return svg(w, h, "What the false positives on the 40 scenes are, as shares per model", out)


def input_swaps(d: dict, poses: dict) -> str:
    w, h, x0, scale = 640, 400, 250, 1300
    zero = x0 + 0.15 * scale
    rows = []
    for m in MODELS:
        for block, where in (("evaluation", "held out"), ("selection", "selection")):
            r = d["depth"][f"{m}/{block}/all"]["h1"]
            rows.append(("depth", m, where, r["mean_diff"], r["ci95"]))
    for m in MODELS:
        for block, where in (("evaluation", "held out"), ("selection", "selection")):
            r = poses["models"][m][block]["paired_recall"]
            rows.append(("pose", m, where, r["mean_diff"], r["ci95"]))
    out = []
    for tick in (-0.15, -0.1, -0.05, 0, 0.05, 0.1):
        x = zero + tick * scale
        out.append(line(x, 34, x, 368, INK if tick == 0 else GRID, 1))
        out.append(text(x, 390, f"{tick:+.2f}".replace("-", "−") if tick else "0", 14, "middle", SOFT))
    y = 20.0
    for i, (kind, m, where, diff, ci) in enumerate(rows):
        if i in (0, 4):
            y += 0 if i == 0 else 26
            head = {"depth": "Depth: mesh instead of iPhone", "pose": "Pose: ARKit instead of COLMAP"}[kind]
            out += [text(0, y, head, 16, weight=700)]
            y += 32
        out.append(text(0, y + 5, f"{'SAM 3' if m == 'sam3' else 'Grounding DINO'}, {where}", 15))
        a, b = (zero + c * scale for c in ci)
        if b > a:
            out.append(line(a, y, b, y, COLOR[m], 2.5))
        out.append(dot(zero + diff * scale, y, COLOR[m]))
        out.append(text(w, y + 5, f"{diff:+.3f}".replace("-", "−") if diff else "0.000", 14, "end"))
        y += 32
    return svg(w, h, "Difference in recall with 95 % intervals when the depth or the pose source is changed", out)


# -------------------------------------------------------------------------------------------------------- build


def charts() -> dict[str, str]:
    d, extended, large, poses = (load(f"{n}.json") for n in ("comparisons", "extended", "b3", "poses"))
    return {
        "toy_title": toy(560, 400, 17, "removed"),
        "toy_remove": toy(370, 250, 13, "removed"),
        "toy_detect": toy(370, 250, 13, "gone"),
        "toy_score": toy(370, 250, 13, "back", bottle=True),
        "lifting": lifting_figure(),
        "main_result": main_result(d),
        "three_sets": three_sets(d, extended, large, poses),
        "stage_loss": stage_loss(d),
        "frames_visible": frames_visible(d),
        "false_positives": false_positives(load("n13_verdicts.json")),
        "input_swaps": input_swaps(d, poses),
    }


def main() -> None:
    page = (HERE / "slides.html").read_text()
    drawings = charts()
    page, n = re.subn(r"<!-- chart:(\w+) -->", lambda m: drawings[m[1]], page)
    # Keep model names and percentages on one line.
    page = re.sub(r"SAM (?=[23])", "SAM\u00a0", re.sub(r"(?<=\d) %", "\u00a0%", page))
    if n != len(drawings):
        raise SystemExit(f"{n} placeholders in slides.html, {len(drawings)} drawings")
    chrome = os.environ.get("CHROME") or next((c for c in CHROMES if shutil.which(c)), None)
    if not chrome:
        raise SystemExit("Chrome not found; set CHROME to its path")
    with tempfile.TemporaryDirectory() as tmp:
        html, raw = Path(tmp) / "slides.html", Path(tmp) / "raw.pdf"
        html.write_text(page)
        subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp}/profile",
             "--no-pdf-header-footer", "--generate-pdf-document-outline", f"--print-to-pdf={raw}", html.as_uri()],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        writer = PdfWriter(clone_from=PdfReader(raw))
        # Replace the browser's own entries (user agent, time of printing) by the title and the author.
        writer.metadata = {
            "/Title": "Putting small objects back into a 3D scene graph",
            "/Author": "Nikolai Borovets",
            "/Subject": "DTL Track D, subproject C: public slides",
        }
        writer.pdf_header = "%PDF-1.7"
        writer.write(PDF)
    pages, size = len(PdfReader(PDF).pages), PDF.stat().st_size
    print(f"{PDF.relative_to(ROOT)}: {pages} pages, {size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
