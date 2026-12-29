"""Check of the occlusion-aware support ("fix 2") through the real pipeline, on the selection scenes only.

1. The frozen config (fix off) must reproduce every result file of the frozen selection run byte for byte.
2. The fix-2 configs (support.min_expected_px = 20; SAM 3 min_support 0.6 / 0.7 / 0.8, GDINO 0.2) give per-seed
   TP/FP/FN that support_fix.py must reproduce (without and with the post-hoc size rule).

Needs the pipeline change in scripts/posthoc/support_fix.patch (see support_fix.py).

Usage: python support_fix_pipeline_check.py <scene>
Reads: SGC_DATA; SGC_OUTPUTS/a8/o/runs (frozen runs); configs/frozen/. The pipeline takes its inputs from
SGC_POSTHOC/a13/v2/pipe: before the first run put there seg, gt_graphs, visibility, pose_flags and emb_nodes, each a
symlink to the folder of the same name under SGC_OUTPUTS.
Writes: SGC_POSTHOC/a13/v2/pipe/runs/ and SGC_POSTHOC/a13/v2/pipe_out/<scene>.json.
Serves: report section 4.11 (fix 2), notebook 13.
"""

from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import copy  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from paths import DATA, OUTPUTS, POSTHOC, REPO  # noqa: E402

from scene_graph_c import pipeline  # noqa: E402
from scene_graph_c.benchmark import score  # noqa: E402
from scene_graph_c.classes import load_gt_class_map  # noqa: E402

SELECTION = ("cc5237fd77", "acd95847c5", "f9f95681fd")
V2_DIR = POSTHOC / "a13/v2"
FROZEN_RUNS = OUTPUTS / "a8/o/runs"
TAU, CUT = "0.25", 0.5


def files(run_dir: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(run_dir)): p.read_bytes()
        for p in sorted(run_dir.rglob("*"))
        if p.is_file() and p.name not in ("manifest.json", "detections.npz")
    }


def drop_big(g_out: dict, g_prime: dict) -> dict:
    prime = {n["id"] for n in g_prime["nodes"]}
    drop = {
        n["id"]
        for n in g_out["nodes"]
        if n["id"] not in prime and n["level"] == "thing" and max(n["bbox_3d"]["size"]) >= CUT
    }
    g = copy.deepcopy(g_out)
    g["nodes"] = [n for n in g["nodes"] if n["id"] not in drop]
    g["edges"] = [e for e in g["edges"] if e["source"] not in drop and e["target"] not in drop]
    return g


def counts(run_dir: Path, config: pipeline.PipelineConfig, gt: dict) -> dict:
    _, class_map = load_gt_class_map()
    out = {}
    b = config.benchmark
    for seed in b.seeds:
        d = run_dir / "removal" / str(seed)
        sc = json.loads((d / "score.json").read_text())["by_tau"][TAU]["class_aware"]
        gp, go = json.loads((d / "g_prime.json").read_text()), json.loads((d / "g_out.json").read_text())
        rem = json.loads((d / "removed.json").read_text())["removed_ids"]
        s2 = score(
            gt, rem, gp, drop_big(go, gp), size_edges=b.size_edges, taus=b.taus, gate_g=config.score_gate,
            label_map=config.synonyms, gt_class_map=class_map, in_vocab_labels=frozenset(class_map),
        )["by_tau"][TAU]["class_aware"]  # fmt: skip
        out[str(seed)] = {"plain": [sc["tp"], sc["fp"], sc["fn"]], "size_cut": [s2["tp"], s2["fp"], s2["fn"]]}
    return out


def main(scene: str) -> None:
    assert Path(pipeline.__file__).is_relative_to(REPO / "src"), pipeline.__file__
    assert scene in SELECTION, scene  # development scenes only: no evaluation clearance is used or needed
    dirs = pipeline.Dirs(data=DATA, outputs=V2_DIR / "pipe", repo=REPO)
    res = {"scene": scene}
    for model in ("sam3", "gdino_sam2"):
        t0 = time.time()
        frozen_file = REPO / "configs/frozen" / f"{model}.json"
        frozen = pipeline.load_frozen_config(frozen_file)
        prepared = pipeline.prepare(scene, frozen, dirs)
        memo = pipeline.GridMemo(prepared)
        gt = prepared.gt
        r = {}
        run_dir = pipeline.run(scene, frozen, dirs, prepared=prepared, memo=memo)
        ref = FROZEN_RUNS / run_dir.name
        a, b = files(run_dir), files(ref)
        r["frozen"] = {
            "run_id": run_dir.name,
            "same_file_set": sorted(a) == sorted(b),
            "n_files": len(a),
            "n_identical": sum(a[k] == b.get(k) for k in a),
            "differing": [k for k in a if a[k] != b.get(k)][:20],
            "counts": counts(run_dir, frozen, gt),
        }
        ms_values = (0.6, 0.7, 0.8) if model == "sam3" else (0.2,)
        for ms in ms_values:
            cfg = pipeline.apply_settings(frozen, {"support.min_expected_px": 20, "support.min_support": ms})
            rd = pipeline.run(scene, cfg, dirs, prepared=prepared, memo=memo)
            r[f"fix2_ms{ms}"] = {
                "run_id": rd.name,
                "config_support": pipeline.config_to_dict(cfg)["support"],
                "counts": counts(rd, cfg, gt),
            }
        r["seconds"] = time.time() - t0
        res[model] = r
        print(scene, model, r["frozen"]["same_file_set"], r["frozen"]["n_identical"], "/", r["frozen"]["n_files"],
              round(r["seconds"]), flush=True)  # fmt: skip
    (V2_DIR / "pipe_out").mkdir(parents=True, exist_ok=True)
    (V2_DIR / "pipe_out" / f"{scene}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
