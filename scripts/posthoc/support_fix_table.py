"""Tables of the occlusion-aware support what-ifs ("fix 2") and of its check through the pipeline.

Usage: python support_fix_table.py [<dir holding out/ and pipe_out/>]   (default: SGC_POSTHOC/a13/v2)
Reads: <dir>/out/*.json (support_fix.py) and <dir>/pipe_out/*.json (support_fix_pipeline_check.py).
Writes: <dir>/agg.md, also printed. Standard library only.
Serves: report section 4.11 (fix 2), notebook 13.
"""

from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

from paths import POSTHOC

SEL = ["cc5237fd77", "acd95847c5", "f9f95681fd"]
DIAG = [
    "09c1414f1b", "5f99900f09", "f3685d06a9", "5942004064", "7bc286c1b6", "c5439f4607", "578511c8a9", "b0a08200c9",
    "c50d2d1d42", "f3d64c30f8", "f2dc06b1d2", "3f15a9266d", "38d58a7a31", "825d228aec", "40aec5fffa", "3e8bba0176",
    "25f3b7a318", "6115eddb86", "31a2c91c43", "13c3e046d7",
]  # fmt: skip
GROUPS = (("selection (3)", SEL), ("diagnosis half (20)", DIAG), ("both (23)", SEL + DIAG))


def seedf1(c):
    d = 2 * c["tp"] + c["fp"] + c["fn"]
    return 2 * c["tp"] / d if d else None


def scene_f1(r, v):
    f = [seedf1(c) for c in r["whatif"][v]["seeds"].values()]
    f = [x for x in f if x is not None]
    return sum(f) / len(f) if f else None


def stats(results, model, v, scenes):
    tp = fp = fn = 0
    f1s, skipped = [], []
    for s in scenes:
        r = results[(s, model)]
        for c in r["whatif"][v]["seeds"].values():
            tp, fp, fn = tp + c["tp"], fp + c["fp"], fn + c["fn"]
        f = scene_f1(r, v)
        if f is None:
            skipped.append(s)
        else:
            f1s.append(f)
    rc = tp / (tp + fn) if tp + fn else float("nan")
    pr = tp / (tp + fp) if tp + fp else float("nan")
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else float("nan")
    return dict(tp=tp, fp=fp, fn=fn, r=rc, p=pr, f1=f1, d6=sum(f1s) / len(f1s), n=len(f1s), skipped=skipped)


def cell(results, s, m, v):
    x = scene_f1(results[(s, m)], v)
    return "-" if x is None else f"{x:.3f}"


NAME = {"sam3": "SAM 3", "gdino_sam2": "GDINO + SAM 2.1"}
LABEL = {
    "a_frozen": "(a) frozen",
    "a1_fix1": "(a') fix 1 only (size rule)",
    "b_fix2": "(b) fix 2 only",
    "c_fix2_fix1": "(c) fix 2 + fix 1",
    "c_fix2_fix1_ms0.7": "(c) fix 2 + fix 1",
    "c_fix2_fix1_ms0.6": "(c) fix 2 + fix 1",
    "b_fix2_ms0.7": "(b) fix 2 only",
    "b_fix2_ms0.6": "(b) fix 2 only",
}
VARS = {
    "sam3": ["a_frozen", "a1_fix1", "b_fix2", "b_fix2_ms0.7", "b_fix2_ms0.6", "c_fix2_fix1", "c_fix2_fix1_ms0.7",
             "c_fix2_fix1_ms0.6"],
    "gdino_sam2": ["a_frozen", "a1_fix1", "b_fix2", "c_fix2_fix1"],
}  # fmt: skip


def main() -> None:
    v2_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else POSTHOC / "a13/v2"
    results = {}
    for p in sorted((v2_dir / "out").glob("*.json")):
        r = json.loads(p.read_text())
        results[(r["scene"], r["model"])] = r
    lines = []

    def emit(s=""):
        lines.append(s)

    missing = [(s, m) for s in SEL + DIAG for m in NAME if (s, m) not in results]
    emit(f"jobs: {len(results)} of {len(SEL + DIAG) * 2}; missing {missing}")
    chk = {
        k: all(r["checks"][k] for r in results.values())
        for k in ("fusion_frames_equal_json", "a_frozen_reproduces_frozen_counts")
    }
    max_ratio_diff = max(r["checks"]["max_old_ratio_diff_vs_json"] for r in results.values())
    unpaired = sum(r["checks"]["n_unpaired"] for r in results.values())
    emit(f"checks: {chk}; max old-ratio diff vs stored {max_ratio_diff}; unpaired {unpaired}")
    pn = {json.dumps(r["params_new"], sort_keys=True) for r in results.values()}
    emit(f"params_new: {pn}")
    res = {}
    for model in NAME:
        emit(f"\n### {NAME[model]}\n")
        emit(
            "| variant | min_support | scenes | TP / FP / FN | recall | precision | pooled F1 |"
            " D-6 criterion (mean scene F1) |"
        )
        emit("|---|---|---|---|---|---|---|---|")
        for gname, scenes in GROUPS:
            for v in VARS[model]:
                s = stats(results, model, v, scenes)
                ms = results[(scenes[0], model)]["whatif"][v]["min_support"]
                res[(model, v, gname)] = s
                sk = f" ({s['n']} scenes; skipped {s['skipped']})" if s["skipped"] else ""
                emit(
                    f"| {LABEL[v]} | {ms} | {gname} | {s['tp']} / {s['fp']} / {s['fn']} | {s['r']:.3f} |"
                    f" {s['p']:.3f} | {s['f1']:.3f} | {s['d6']:.4f}{sk} |"
                )

    # ---- decision
    emit("\n## Decision (D-6 criterion on both = 23 scenes)\n")
    both = "both (23)"
    sam_c = {0.8: "c_fix2_fix1", 0.7: "c_fix2_fix1_ms0.7", 0.6: "c_fix2_fix1_ms0.6"}
    vals = {ms: res[("sam3", v, both)]["d6"] for ms, v in sam_c.items()}
    best = max(vals.values())
    ties = [ms for ms, x in vals.items() if x == best]
    chosen = 0.8 if 0.8 in ties else max(ties)
    emit(f"SAM 3 (c) D-6 by min_support: { {k: round(x, 4) for k, x in vals.items()} } -> chosen {chosen}")
    # D-6 full rule: within 0.01 of best, min max-regret over scenes
    scene_best = {}
    for s in SEL + DIAG:
        fs = [scene_f1(results[(s, "sam3")], v) for v in sam_c.values()]
        fs = [f for f in fs if f is not None]
        scene_best[s] = max(fs) if fs else None
    regret = {}
    for ms, v in sam_c.items():
        rg = [
            scene_best[s] - scene_f1(results[(s, "sam3")], v)
            for s in SEL + DIAG
            if scene_f1(results[(s, "sam3")], v) is not None
        ]
        regret[ms] = max(rg)
    near = [ms for ms in sam_c if vals[ms] >= best - 0.01]
    max_regret = {k: round(x, 4) for k, x in regret.items()}
    emit(
        f"  D-6 tie-break (within 0.01 of best: {near}; max regret over scenes {max_regret})"
        f" -> {min(near, key=lambda m: (regret[m], -m))}"
    )
    for model, v in (("sam3", sam_c[chosen]), ("gdino_sam2", "c_fix2_fix1")):
        a, a1, b, c = (res[(model, x, both)]["d6"] for x in ("a_frozen", "a1_fix1", "b_fix2", v))
        emit(f"{NAME[model]}: D-6 both: (a) {a:.4f}, (a') {a1:.4f}, (b) {b:.4f}, (c chosen) {c:.4f}; "
          f"(c)-(a) {c - a:+.4f}, (c)-(a') {c - a1:+.4f}, (b)-(a) {b - a:+.4f}")  # fmt: skip

    # ---- how the expected frames changed
    emit("\n## Expected frames and ratios (surviving k objects, all 23 scenes)\n")
    for model in NAME:
        ne_o, ne_n, dr, crossed, n_obj, fewer = [], [], [], 0, 0, 0
        ms = 0.8 if model == "sam3" else 0.2
        for s in SEL + DIAG:
            for o in results[(s, model)]["objects"]:
                n_obj += 1
                ne_o.append(o["old"][2])
                ne_n.append(o["new"][2])
                dr.append(o["new"][0] - o["old"][0])
                fewer += o["new"][2] < o["old"][2]
                crossed += o["old"][0] < ms <= o["new"][0]
        drop = [(a - b) / a for a, b in zip(ne_o, ne_n, strict=True) if a]
        p75, p90 = sorted(drop)[int(0.75 * len(drop))], sorted(drop)[int(0.9 * len(drop))]
        emit(
            f"{NAME[model]}: {n_obj} objects; expected frames median {st.median(ne_o)} -> {st.median(ne_n)}; "
            f"objects with fewer expected frames {fewer} ({fewer / n_obj:.2f}); "
            f"median share of expected frames dropped "
            f"{st.median(drop):.3f} (p75 {p75:.3f}, p90 {p90:.3f}); "
            f"ratio change median {st.median(dr):+.3f}, p90 {sorted(dr)[int(0.9 * len(dr))]:+.3f}; "
            f"objects crossing min_support {ms} upwards: {crossed}"
        )
        for gname, scenes in GROUPS:
            n_k_old = sum(results[(s, model)]["whatif"]["a_frozen"]["n_objects"] for s in scenes)
            n_k_new = sum(results[(s, model)]["whatif"]["b_fix2"]["n_objects"] for s in scenes)
            emit(f"  kept objects at min_support {ms}, {gname}: frozen {n_k_old} -> fix 2 {n_k_new}")

    # ---- units gained and lost (chosen c vs a), and the bughunt examples
    emit("\n## Units gained / lost against (a) frozen, seeds pooled\n")
    for model, v in (
        ("sam3", sam_c[chosen]),
        ("gdino_sam2", "c_fix2_fix1"),
        ("sam3", "b_fix2"),
        ("gdino_sam2", "b_fix2"),
    ):
        for gname, scenes in GROUPS[2:]:
            g = lo = 0
            for s in scenes:
                r = results[(s, model)]
                for sd in r["whatif"]["a_frozen"]["seeds"]:
                    A = set(r["whatif"]["a_frozen"]["seeds"][sd]["tp_ids"])
                    C = set(r["whatif"][v]["seeds"][sd]["tp_ids"])
                    g += len(C - A)
                    lo += len(A - C)
            emit(f"{NAME[model]} {v} vs a_frozen, {gname}: TP units gained {g}, lost {lo}")
    for s, t in (("c50d2d1d42", "obj_20"), ("578511c8a9", "obj_103"), ("578511c8a9", "obj_120")):
        r = results[(s, "sam3")]
        row = {
            v: sum(t in r["whatif"][v]["seeds"][sd]["tp_ids"] for sd in r["whatif"][v]["seeds"]) for v in VARS["sam3"]
        }
        emit(f"bughunt example {s} {t}: seeds matched per variant {row}")

    # ---- per-scene D-6 table (both models, chosen)
    emit("\n## Per-scene seed-mean F1 (a) -> (c chosen)\n")
    emit("| scene | block | SAM 3 (a) | SAM 3 (c) | GDINO (a) | GDINO (c) |")
    emit("|---|---|---|---|---|---|")
    for s in SEL + DIAG:
        emit(f"| {s} | {'sel' if s in SEL else 'diag'} | {cell(results, s, 'sam3', 'a_frozen')} |"
          f" {cell(results, s, 'sam3', sam_c[chosen])} | {cell(results, s, 'gdino_sam2', 'a_frozen')} |"
          f" {cell(results, s, 'gdino_sam2', 'c_fix2_fix1')} |")  # fmt: skip

    # ---- pipeline check
    pp = sorted((v2_dir / "pipe_out").glob("*.json")) if (v2_dir / "pipe_out").exists() else []
    emit(f"\n## Pipeline check (selection scenes; {len(pp)} files)\n")
    for p in pp:
        q = json.loads(p.read_text())
        s = q["scene"]
        for model in NAME:
            z = q[model]
            fr = z["frozen"]
            emit(f"{s} {model}: frozen run {fr['run_id']}: same file set {fr['same_file_set']}, identical "
              f"{fr['n_identical']}/{fr['n_files']}, differing {fr['differing']}")  # fmt: skip
            r = results[(s, model)]
            for key, val in z.items():
                if not key.startswith("fix2_ms"):
                    continue
                ms = float(key.removeprefix("fix2_ms"))
                vb = "b_fix2" if ms == r["min_support_frozen"] else f"b_fix2_ms{ms}"
                vc = "c_fix2_fix1" if ms == r["min_support_frozen"] else f"c_fix2_fix1_ms{ms}"
                ok_b = all(
                    val["counts"][sd]["plain"] == [r["whatif"][vb]["seeds"][sd][k] for k in ("tp", "fp", "fn")]
                    for sd in val["counts"]
                )
                ok_c = all(
                    val["counts"][sd]["size_cut"] == [r["whatif"][vc]["seeds"][sd][k] for k in ("tp", "fp", "fn")]
                    for sd in val["counts"]
                )
                emit(
                    f"  {key} ({val['run_id']}): pipeline == what-if (b) {ok_b},"
                    f" pipeline + post-hoc size rule == (c) {ok_c}"
                )
            okf = all(
                fr["counts"][sd]["plain"] == [r["frozen_counts"][sd][k] for k in ("tp", "fp", "fn")]
                for sd in fr["counts"]
            )
            ok1 = all(
                fr["counts"][sd]["size_cut"] == [r["whatif"]["a1_fix1"]["seeds"][sd][k] for k in ("tp", "fp", "fn")]
                for sd in fr["counts"]
            )
            emit(f"  frozen counts == stored {okf}; frozen + post-hoc size rule == what-if (a') {ok1}")
    print("\n".join(lines))
    (v2_dir / "agg.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
