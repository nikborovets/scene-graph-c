"""Tests of the pipeline glue: config, matching report, failure attribution, the run directory and its summary.

No data, mesh or GPU: a hand-made GT graph (one desk, four cups/books on it), hand-made detections and a
``pipeline.Prepared`` without a mesh (the relation rule then runs without mesh evidence).
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from scene_graph_c import pipeline
from scene_graph_c.association import Association, Match
from scene_graph_c.benchmark import sample_removal, score
from scene_graph_c.classes import VOCABULARY_JSON
from scene_graph_c.detections import Detection, load_detections
from scene_graph_c.fusion import FusedObject, FusionParams
from scene_graph_c.pipeline import BenchmarkSettings, Dirs, PipelineConfig, Prepared
from scene_graph_c.visibility import InstanceVisibility

REPO = Path(__file__).resolve().parents[1]
EDGES = (0.001, 0.005)


def thing(oid: int, label: str, xyz) -> dict:
    return {
        "id": f"obj_{oid}",
        "level": "thing",
        "label": label,
        "bbox_3d": {"center": list(xyz), "size": [0.1, 0.1, 0.1]},
        "centroid": list(xyz),
        "confidence": 1.0,
        "last_seen": None,
    }


def make_gt() -> dict:
    """A desk (top at z = 0.75) with four things on it: two cups 1 m apart, a book and a bottle."""
    desk = {
        "id": "obj_1",
        "level": "anchor",
        "label": "desk",
        "anchor_class": "desk",
        "bbox_3d": {"center": [0, 0, 0.375], "size": [3, 1.2, 0.75]},
        "centroid": [0, 0, 0.5],
        "confidence": 1.0,
        "last_seen": None,
        "support_planes": [0.75],
    }
    things = [
        thing(10, "cup", (-1.0, 0.0, 0.80)),
        thing(11, "cup", (0.0, 0.0, 0.80)),
        thing(12, "book", (0.5, 0.2, 0.80)),
        thing(13, "bottle", (1.0, -0.2, 0.80)),
    ]
    edges = [{"source": "obj_1", "target": t["id"], "type": "on"} for t in things]
    return {"scene_id": "toy", "nodes": [desk, *things], "edges": edges}


def detections_of(oid: int, label: str, xyz, n: int = 3) -> list[Detection]:
    """``n`` detections (frames 0..n-1) of one thing: 40 points in a 6 cm cube around ``xyz``."""
    rng = np.random.default_rng(oid)
    out = []
    for f in range(n):
        pts = (np.asarray(xyz) + rng.uniform(-0.03, 0.03, size=(40, 3))).astype(np.float32)
        out.append(Detection(f, label, 1.0, pts, 40, oid, np.zeros(4, np.float32)))
    return out


def visibility_row(oid: int, frames: int = 5, depth_frames: int = 5, max_area: int = 30) -> InstanceVisibility:
    return InstanceVisibility(oid, "x", frames, depth_frames, 20.0, 40, 10.0, max_area, 0)


def make_config(**kw) -> PipelineConfig:
    bench = BenchmarkSettings(size_edges=EDGES, fraction=1.0, seeds=(0,), taus=(0.1, 0.25))
    return dataclasses.replace(PipelineConfig(benchmark=bench, fusion=FusionParams(k=2)), **kw)


def make_prepared(gt: dict, detections: list[Detection], visibility: dict, config: PipelineConfig) -> Prepared:
    return Prepared(
        scene="toy",
        gt=gt,
        visibility=visibility,
        detections=detections,
        key=pipeline.detection_key(config),
        seconds={"load_inputs": 0.5},
        input_files={"gt_graph": Path("/nonexistent/toy.json")},
        stats={"n_frames_used": 3},
    )


def fused(idx: int, label: str, xyz, instance_ids=(), frames=(0, 1)) -> FusedObject:
    pts = (np.asarray(xyz) + np.random.default_rng(idx).uniform(-0.02, 0.02, size=(30, 3))).astype(np.float32)
    box = np.stack([pts.min(0), pts.max(0)]).astype(np.float64)
    return FusedObject(idx, label, pts, pts.mean(0, dtype=np.float64), box, 2, frames, 1.0, tuple(instance_ids))


# ---------------------------------------------------------------- config


def test_config_dict_round_trip_and_hash() -> None:
    config = make_config(gate=0.4, synonyms={"mug": "cup"})
    again = pipeline.config_from_dict(pipeline.config_to_dict(config))
    assert again == config
    assert pipeline.config_hash(again) == pipeline.config_hash(config)
    assert pipeline.config_hash(dataclasses.replace(config, gate=0.15)) != pipeline.config_hash(config)
    run_id = pipeline.make_run_id("toy", config)
    assert run_id == f"toy_oracle_iphone_{pipeline.config_hash(config)}"
    assert len(pipeline.config_hash(config)) == 8


def test_config_rejects_unknown_choices() -> None:
    with pytest.raises(ValueError, match="depth_source"):
        make_config(depth_source="lidar")
    with pytest.raises(ValueError, match="fusion_mode"):
        make_config(fusion_mode="magic")
    with pytest.raises(ValueError, match="segmenter"):
        make_config(segmenter="magic")


def test_frames_policy_config_round_trip_and_validation() -> None:
    config = make_config(frames_policy_eval="pose_rule", frames_policy_infer="pose_flag")
    d = pipeline.config_to_dict(config)
    assert d["frames_policy_eval"] == "pose_rule" and d["frames_policy_infer"] == "pose_flag"
    assert "exclude_frames" not in d["fusion"]  # computed at run time, never stored
    assert pipeline.config_from_dict(d) == config
    old = {k: v for k, v in d.items() if not k.startswith("frames_policy")}
    assert pipeline.config_from_dict(old).frames_policy_eval == "all"
    with pytest.raises(ValueError, match="frames_policy_eval"):
        make_config(frames_policy_eval="some")
    with pytest.raises(ValueError, match="frames_policy_infer"):
        make_config(frames_policy_infer="some")
    assert pipeline.config_hash(config) != pipeline.config_hash(make_config())


def test_kind_follows_depth_source() -> None:
    assert make_config().kind == "pipeline"
    assert make_config(depth_source="mesh").kind == "gt_geometry_reference"


def test_detection_key_includes_eval_policy_but_not_infer_policy() -> None:
    config = make_config()
    assert pipeline.detection_key(dataclasses.replace(config, frames_policy_eval="pose_rule")) != (
        pipeline.detection_key(config)
    )
    assert pipeline.detection_key(dataclasses.replace(config, frames_policy_infer="pose_flag")) == (
        pipeline.detection_key(config)
    )


def test_apply_settings_and_grid_settings() -> None:
    config = make_config()
    out = pipeline.apply_settings(
        config, {"fusion.k": 4, "gate": 0.15, "cleaning.max_range": 3.0, "benchmark.seeds": [5]}
    )
    assert (out.fusion.k, out.gate, out.cleaning.max_range, out.benchmark.seeds) == (4, 0.15, 3.0, (5,))
    assert config.fusion.k == 2  # the original is untouched
    with pytest.raises(ValueError, match="unknown config field"):
        pipeline.apply_setting(config, "fusion.nope", 1)
    with pytest.raises(ValueError, match="unknown config group"):
        pipeline.apply_setting(config, "weird.k", 1)
    cells = pipeline.grid_settings({"fusion.k": [2, 3], "gate": [0.1, 0.2]})
    assert cells == [
        {"fusion.k": 2, "gate": 0.1},
        {"fusion.k": 2, "gate": 0.2},
        {"fusion.k": 3, "gate": 0.1},
        {"fusion.k": 3, "gate": 0.2},
    ]
    with pytest.raises(ValueError, match="at least one"):
        pipeline.grid_settings({"gate": []})


# ---------------------------------------------------------------- frame policy (D-33)


def write_csv(path: Path, header: str, rows: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n" + "\n".join(rows) + "\n")
    return path


def test_pose_rule_drops_frames_above_six_cm(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "q.csv", "frame,depth_med_cm,shift_px", ["0,2.0,1", "10,6.0,1", "20,6.01,1", "30,,1"])
    assert pipeline.pose_rule_dropped_frames(path) == {20}  # 6.0 is kept, a blank (NaN) is not judged


def test_pose_flag_is_max_of_rot_over_3_and_trans_over_10(tmp_path: Path) -> None:
    rows = ["0,2.9,9.9", "10,3.1,1.0", "20,0.5,10.1", "30,,", "40,3.0,10.0"]
    path = write_csv(tmp_path / "f.csv", "frame,rot_deg,trans_cm,n_fit", [r + ",100" for r in rows])
    assert pipeline.pose_flagged_frames(path) == {10, 20}


def test_missing_policy_csv_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="pose-quality CSV"):
        pipeline.pose_rule_dropped_frames(tmp_path / "none.csv")
    config = make_config(frames_policy_infer="pose_flag")
    with pytest.raises(FileNotFoundError, match="pose-flag CSV"):
        pipeline.excluded_frames_for_inference("toy", config, Dirs(outputs=tmp_path))
    assert pipeline.excluded_frames_for_inference("toy", make_config(), Dirs(outputs=tmp_path)) == (set(), {})


def test_with_exclude_frames_needs_the_fusion_field() -> None:
    if "exclude_frames" in {f.name for f in dataclasses.fields(FusionParams)}:
        assert pipeline.with_exclude_frames(FusionParams(), {3, 1}).exclude_frames == frozenset({1, 3})
    else:
        with pytest.raises(RuntimeError, match="exclude_frames"):
            pipeline.with_exclude_frames(FusionParams(), {1})


def test_infer_policy_excludes_flagged_frames_and_records_them(tmp_path: Path) -> None:
    """Oracle fusion (needs no FusionParams field): frames 0 and 1 flagged, so only frame 2 of each thing is left."""
    config = make_config(fusion_mode="oracle", fusion=FusionParams(k=2), frames_policy_infer="pose_flag")
    gt = make_gt()
    dets = detections_of(10, "cup", (-1.0, 0.0, 0.8)) + detections_of(11, "cup", (0.0, 0.0, 0.8))
    prepared = dataclasses.replace(
        make_prepared(gt, dets, {10: visibility_row(10), 11: visibility_row(11)}, config),
        used_frames=frozenset({0, 1, 2}),
    )
    write_csv(tmp_path / "pose_flags" / "toy.csv", "frame,rot_deg,trans_cm", ["0,4.0,1", "1,0.1,11", "2,0.1,1"])
    run_dir = tmp_path / "runs" / "r"
    summary = pipeline.execute(run_dir, "toy", config, prepared, Dirs(outputs=tmp_path, repo=tmp_path))
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["frames"]["frames_excluded_infer"] == [0, 1] and manifest["frames"]["n_frames_excluded_infer"] == 2
    assert manifest["counts"] == {
        "n_detections": 6,
        "n_detections_after_infer_policy": 2,
        "n_fused_objects": 0,
        "n_removed_by_support": 0,
    }
    assert summary["n_detections"] == 2 and summary["n_objects"] == 0  # k = 2 and one frame left
    assert summary["frames_policy_infer"] == "pose_flag"
    assert {r["role"] for r in manifest["inputs"]} == {"gt_graph", "pose_flags_csv"}
    # the saved detections stay complete: the policy is applied after detection
    assert len(load_detections(run_dir / "detections.npz")) == 6


def test_infer_policy_without_csv_fails_before_writing(tmp_path: Path) -> None:
    config = make_config(frames_policy_infer="pose_flag")
    prepared = make_prepared(make_gt(), [], {}, config)
    with pytest.raises(FileNotFoundError):
        pipeline.execute(tmp_path / "run", "toy", config, prepared, Dirs(outputs=tmp_path))
    assert not (tmp_path / "run").exists()


def test_detection_key_ignores_fusion_and_association() -> None:
    config = make_config()
    other = dataclasses.replace(config, gate=0.4, fusion=FusionParams(k=3), fusion_mode="oracle")
    assert pipeline.detection_key(other) == pipeline.detection_key(config)
    assert pipeline.detection_key(dataclasses.replace(config, depth_offset=1)) != pipeline.detection_key(config)


def test_frozen_benchmark_file_is_read_by_load_config() -> None:
    config = pipeline.load_config(REPO / "configs" / "benchmark.json")
    b = config.benchmark
    assert (b.fraction, b.seeds, b.taus, b.duplicate_gate) == (0.25, (0, 1, 2), (0.1, 0.25, 0.5), 0.25)
    assert 0 < b.size_edges[0] < b.size_edges[1]
    assert pipeline.load_config(gate=0.4).gate == 0.4
    assert pipeline.load_config(gate=0.4).score_gate == 0.25  # D-9: the duplicate gate does not follow g
    assert config.score_gate == 0.25


# ---------------------------------------------------------------- matching report


def run_chain(gt: dict, objects: list[FusedObject], config: PipelineConfig, seed: int = 0):
    """Removal -> association -> insertion for the tests of the matching report."""
    from scene_graph_c.association import associate
    from scene_graph_c.insertion import insert
    from scene_graph_c.relation import predict_parents

    g_prime, removed = sample_removal(gt, config.benchmark.fraction, seed)
    assoc = associate(objects, g_prime, config.gate)
    rest = [objects[i] for i in assoc.unmatched]
    g_out = insert(g_prime, rest, predict_parents(rest, g_prime), assoc.matches, objects)
    return g_prime, removed, g_out, assoc


def test_match_report_agrees_with_score_and_types_false_positives() -> None:
    gt = make_gt()
    config = make_config()
    config = dataclasses.replace(config, benchmark=dataclasses.replace(config.benchmark, fraction=0.5))
    g_prime, removed = sample_removal(gt, 0.5, 0)
    kept = next(n for n in g_prime["nodes"] if n["level"] == "thing")
    gone = gt["nodes"][1:]
    gone = next(n for n in gone if n["id"] in removed)
    objects = [
        fused(0, gone["label"], gone["centroid"]),  # a true positive
        fused(1, gone["label"], np.array(gone["centroid"]) + [0.0, 0.0, 0.08]),  # a fragment of it
        fused(2, kept["label"], np.array(kept["centroid"]) + [0.05, 0, 0]),  # next to a remaining node, same class
        fused(3, "toaster", [2.0, 2.0, 0.8]),  # nothing near it
    ]
    # hand-made g_out: every object inserted (no association), so the duplicate / fragment logic is what is tested
    from scene_graph_c.insertion import insert
    from scene_graph_c.relation import Parent

    g_out = insert(g_prime, objects, [Parent(None, None, "none")] * 4)
    scored = score(gt, removed, g_prime, g_out, EDGES, (0.1, 0.25), gate_g=0.25)
    for aware in (True, False):
        rep = pipeline.match_report(gt, removed, g_prime, g_out, 0.1, aware, 0.25)
        s = scored["by_tau"]["0.1"]["class_aware" if aware else "class_agnostic"]
        assert (len(rep["tp"]), len(rep["fp"]), len(rep["fn"])) == (s["tp"], s["fp"], s["fn"])
    rep = pipeline.match_report(gt, removed, g_prime, g_out, 0.1, True, 0.25)
    types = {f["pred_id"]: (f["type"], f["of"]) for f in rep["fp"]}
    assert rep["tp"][0]["removed_id"] == gone["id"] and rep["tp"][0]["pred_id"] == "pred_0"
    assert types["pred_1"] == ("fragment", gone["id"])
    assert types["pred_2"] == ("duplicate", kept["id"])
    assert types["pred_3"] == ("other", None)
    matches = pipeline.matches_by_tau(gt, removed, g_prime, g_out, config)
    pipeline.check_matches_against_score(matches, scored)


def test_check_matches_against_score_raises_on_disagreement() -> None:
    gt = make_gt()
    config = make_config()
    g_prime, removed = sample_removal(gt, 1.0, 0)
    scored = score(gt, removed, g_prime, g_prime, EDGES, (0.1, 0.25))
    matches = pipeline.matches_by_tau(gt, removed, g_prime, g_prime, config)
    matches["0.1"]["class_aware"]["fn"].pop()
    with pytest.raises(RuntimeError, match="disagree"):
        pipeline.check_matches_against_score(matches, scored)


# ---------------------------------------------------------------- failure attribution


def test_attribute_failures_assigns_each_cause() -> None:
    """Six removed things, one per cause (and one TP), with hand-made objects and association."""
    cx = {i: (float(i), 0.0, 0.8) for i in range(20, 27)}
    gt = {"nodes": [thing(i, "cup", xyz) for i, xyz in cx.items()], "edges": []}
    removed = [f"obj_{i}" for i in cx]
    objects = [
        fused(0, "cup", cx[20], (20,)),  # TP
        fused(1, "cup", cx[22], (22,)),  # absorbed: matched to a remaining node
        fused(2, "cup", (cx[24][0] + 1.0, 0, 0.8), (24,)),  # 1 m off: centroid_off
        fused(3, "cup", cx[25], (25,)),  # inserted, but the class-agnostic match exists only for 25: wrong_class
    ]
    g_out = {"nodes": [thing(900, "cup", cx[20]), thing(901, "cup", (24.0 + 1.0, 0, 0.8)), thing(902, "plate", cx[25])]}
    g_out["nodes"] = [{**n, "id": f"pred_{i}"} for i, n in enumerate(g_out["nodes"])]
    inserted_as = {0: "pred_0", 2: "pred_1", 3: "pred_2"}
    association = Association([Match(1, "obj_99", 0.0)], [0, 2, 3])
    matches = {
        "class_aware": {"tp": [{"removed_id": "obj_20", "pred_id": "pred_0", "distance": 0.0}], "fp": [],
                        "fn": [f"obj_{i}" for i in range(21, 27)]},
        "class_agnostic": {"tp": [{"removed_id": "obj_25", "pred_id": "pred_2", "distance": 0.0}], "fp": [], "fn": []},
    }  # fmt: skip
    visibility = {21: visibility_row(21, 0, 0)}
    detected = {20, 22, 24, 25, 26}  # 21 never detected; 23 has detections only in objects dropped by k; 26 undetected
    detected.discard(26)
    detected.add(23)
    res = pipeline.attribute_failures(
        removed, matches, visibility, detected, objects, association, inserted_as, g_out, gt, 0.25
    )
    assert res["per_removed"] == {
        "obj_20": "tp",
        "obj_21": "not_visible",
        "obj_22": "absorbed_by_association",
        "obj_23": "lost_by_k",
        "obj_24": "centroid_off",
        "obj_25": "wrong_class",
        "obj_26": "lost_in_cleaning",
    }
    assert sum(res["counts"].values()) == 6
    assert res["fp_origin"] == {"counts": dict.fromkeys(pipeline.FP_ORIGINS, 0), "per_pred": {}}
    assert all(res["counts"][c] == 1 for c in pipeline.FAILURE_CATEGORIES if c != "other")


def test_fp_origin_and_fusion_stats() -> None:
    one_removed, one_remaining = fused(0, "cup", (0, 0, 0), (10,)), fused(1, "cup", (1, 0, 0), (11,))
    merged, nothing = fused(2, "cup", (2, 0, 0), (10, 11)), fused(3, "cup", (3, 0, 0), ())
    got = [pipeline.fp_origin(o, {10}) for o in (one_removed, one_remaining, merged, nothing)]
    assert got == ["extra_part_of_removed", "extra_part_of_remaining", "merged_instances", "no_instance"]
    stats = pipeline.fusion_stats([one_removed, one_remaining, merged, nothing])
    assert stats == {
        "n_objects": 4, "n_single_instance": 2, "n_multi_instance": 1, "n_instances": 2,
        "mean_objects_per_instance": 2.0,
    }  # fmt: skip
    assert pipeline.fusion_stats([])["mean_objects_per_instance"] is None


def test_recall_bound_counts_and_shares() -> None:
    vis = {
        1: visibility_row(1, 3, 3, 40),
        2: visibility_row(2, 2, 0, 0),
        3: visibility_row(3, 0, 0, 0),
        4: visibility_row(4, 4, 4, 5),
    }
    out = pipeline.recall_bound(["obj_1", "obj_2", "obj_3", "obj_4"], vis, {1, 4}, {1})
    assert out["n_removed"] == 4
    assert out["visible_frame"]["n"] == 3
    assert out["visible_depth_px"]["n"] == 2
    assert out["visible_16px"] == {"n": 1, "share": 0.25}
    assert out["has_detection"]["n"] == 2 and out["in_kept_object"]["n"] == 1
    assert pipeline.recall_bound([], vis, set(), set())["visible_frame"]["share"] is None


# ---------------------------------------------------------------- the run directory


def make_run(tmp_path: Path, config: PipelineConfig | None = None) -> tuple[Path, dict]:
    """All four things removed; 10 and 11 detected 3 times, 12 once (k = 2 drops it), 13 never."""
    gt = make_gt()
    config = config or make_config()
    dets = detections_of(10, "cup", (-1.0, 0.0, 0.8)) + detections_of(11, "cup", (0.0, 0.0, 0.8))
    dets += detections_of(12, "book", (0.5, 0.2, 0.8), n=1)
    vis = {i: visibility_row(i) for i in (10, 11, 12)} | {13: visibility_row(13, 0, 0, 0)}
    prepared = make_prepared(gt, dets, vis, config)
    (tmp_path / "repo").mkdir(parents=True)
    (tmp_path / "repo" / "REVISION").write_text("abc123-dirty-ffff\n")
    run_dir = tmp_path / "runs" / pipeline.make_run_id("toy", config)
    summary = pipeline.execute(run_dir, "toy", config, prepared, Dirs(repo=tmp_path / "repo"))
    return run_dir, summary


def test_run_directory_layout_and_manifest(tmp_path: Path) -> None:
    run_dir, _ = make_run(tmp_path)
    for name in ("manifest.json", "summary.json", "detections.npz", "fused_objects.json", "fused_points.npz"):
        assert (run_dir / name).exists()
    seed_dir = run_dir / "removal" / "0"
    expected = {
        "g_prime", "removed", "g_out", "g_out_baseline", "associations", "parents", "parents_baseline",
        "matches", "score", "score_baseline", "failures",
    }  # fmt: skip
    assert {p.stem for p in seed_dir.glob("*.json")} == expected
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["revision"] == "abc123-dirty-ffff"
    assert manifest["scene"] == "toy" and manifest["run_id"] == run_dir.name
    assert manifest["config"]["segmenter"] == "oracle" and manifest["config"]["fusion"]["k"] == 2
    assert manifest["inputs"] == [{"role": "gt_graph", "path": "/nonexistent/toy.json", "size_bytes": None}]
    listed = {f["path"] for f in manifest["files"]}
    on_disk = {p.relative_to(run_dir).as_posix() for p in run_dir.rglob("*") if p.is_file()}
    assert listed == on_disk
    assert all(f["description"] for f in manifest["files"])
    assert {"fusion_and_shared_files", "per_seed", "prepare"} <= set(manifest["wall_clock_s"])
    assert set(manifest["wall_clock_s"]["per_seed"]["0"]) == {
        "removal", "association", "relation", "insertion", "scoring", "write",
    }  # fmt: skip
    assert "numpy" in manifest["libraries"]


def test_run_outputs_content(tmp_path: Path) -> None:
    run_dir, summary = make_run(tmp_path)
    fused = json.loads((run_dir / "fused_objects.json").read_text())["objects"]
    assert sorted(o["label"] for o in fused) == ["cup", "cup"]  # the single book detection fails k = 2
    assert len(load_detections(run_dir / "detections.npz")) == 7
    with np.load(run_dir / "fused_points.npz") as z:
        assert z["offsets"][-1] == len(z["points"]) and len(z["object_id"]) == 2
    seed_dir = run_dir / "removal" / "0"
    assert json.loads((seed_dir / "removed.json").read_text())["removed_ids"] == [
        "obj_10",
        "obj_11",
        "obj_12",
        "obj_13",
    ]
    assoc = json.loads((seed_dir / "associations.json").read_text())
    assert assoc["object_to_node"] == {} and sorted(assoc["inserted_as"].values()) == ["pred_0", "pred_1"]
    parents = json.loads((seed_dir / "parents.json").read_text())["parents"]
    assert {p["anchor_id"] for p in parents.values()} == {"obj_1"} and {p["relation"] for p in parents.values()} == {
        "on"
    }
    m = summary["by_tau"]["0.25"]["class_aware"]
    assert m["tp"]["mean"] == 2 and m["fp"]["mean"] == 0 and m["fn"]["mean"] == 2
    assert m["precision"]["mean"] == 1.0 and m["recall"]["mean"] == 0.5
    assert m["anchor_type_aware_over_tp"]["mean"] == 1.0
    assert summary["kind"] == "pipeline" and summary["frames_policy_eval"] == "all"
    assert summary["tp_purity"]["0.25"]["class_aware"] == {
        "n_tp": 2, "n_pure": 2, "share": 1.0, "per_seed": {"0": 1.0}
    }  # fmt: skip
    pooled = summary["pooled_over_seeds"]["0.25"]["class_aware"]
    assert (pooled["tp"], pooled["fp"], pooled["fn"]) == (2, 0, 2)
    assert pooled["precision"] == 1.0 and pooled["recall"] == 0.5
    assert pooled["precision_ci95"][1] == 1.0 and 0.3 < pooled["precision_ci95"][0] < 0.4  # Wilson, n = 2
    assert summary["failures"]["0.25"]["fp_scorer_total_over_seeds"] == {"duplicate": 0, "fragment": 0, "other": 0}
    assert summary["failures"]["0.25"]["total_over_seeds"]["lost_by_k"] == 1
    assert summary["fusion"]["n_objects"] == 2 and summary["fusion"]["n_multi_instance"] == 0
    assert summary["failures"]["0.25"]["total_over_seeds"]["not_visible"] == 1
    assert summary["recall_bound"]["visible_frame"]["mean"] == 0.75
    assert summary["recall_bound"]["in_kept_object"]["mean"] == 0.5
    fail = json.loads((seed_dir / "failures.json").read_text())
    assert fail["by_tau"]["0.25"]["per_removed"]["obj_13"] == "not_visible"
    assert fail["by_tau"]["0.25"]["per_removed"]["obj_12"] == "lost_by_k"


def test_manifest_records_kind_and_detection_file(tmp_path: Path) -> None:
    run_dir, _ = make_run(tmp_path)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["kind"] == "pipeline" and manifest["detections_file"] == "detections.npz"
    assert manifest["frames"]["frames_policy_infer"] == "all" and manifest["frames"]["n_frames_excluded_infer"] == 0


def test_shared_detections_file_is_referenced_not_written(tmp_path: Path) -> None:
    config = make_config()
    prepared = make_prepared(make_gt(), detections_of(10, "cup", (-1.0, 0.0, 0.8)), {10: visibility_row(10)}, config)
    shared = tmp_path / "shared" / "abc.npz"
    run_dir = tmp_path / "runs" / "r"
    pipeline.execute(run_dir, "toy", config, prepared, Dirs(repo=tmp_path), detections_file=shared)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert not (run_dir / "detections.npz").exists()
    assert manifest["detections_file"] == str(shared)
    assert "detections.npz" not in {f["path"] for f in manifest["files"]}


def test_tp_purity_counts_objects_of_one_instance() -> None:
    objects = [fused(0, "cup", (0, 0, 0), (10,)), fused(1, "cup", (1, 0, 0), (11, 12)), fused(2, "cup", (2, 0, 0), ())]
    matches = {
        "0.25": {
            "class_aware": {"tp": [{"pred_id": "pred_0"}, {"pred_id": "pred_1"}, {"pred_id": "pred_2"}]},
            "class_agnostic": {"tp": []},
        }
    }
    out = pipeline.tp_purity(matches, objects, {0: "pred_0", 1: "pred_1", 2: "pred_2"})
    assert out["0.25"]["class_aware"] == {"n_tp": 3, "n_pure": 1}  # merged and instance-free objects are not pure
    assert out["0.25"]["class_agnostic"] == {"n_tp": 0, "n_pure": 0}


def test_wilson_interval() -> None:
    interval = pipeline.wilson_interval(8, 10)  # textbook value: 0.490 to 0.943
    assert interval is not None
    assert (round(interval[0], 3), round(interval[1], 3)) == (0.49, 0.943)
    none_right, all_right = pipeline.wilson_interval(0, 10), pipeline.wilson_interval(10, 10)
    assert none_right is not None and all_right is not None
    assert none_right[0] == 0.0 and all_right[1] == 1.0
    assert pipeline.wilson_interval(0, 0) is None


def test_oracle_fusion_ceiling_and_k(tmp_path: Path) -> None:
    config = make_config(fusion_mode="oracle", fusion=FusionParams(k=1))
    run_dir, summary = make_run(tmp_path, config)
    assert summary["n_objects"] == 3  # k = 1 keeps the single-detection book
    assert summary["by_tau"]["0.25"]["class_aware"]["tp"]["mean"] == 3


def test_rerun_is_deterministic(tmp_path: Path) -> None:
    run_dir, summary = make_run(tmp_path / "a")
    (tmp_path / "b").mkdir()
    _, summary2 = make_run(tmp_path / "b")
    assert summary == summary2
    assert (run_dir / "summary.json").read_text() == json.dumps(summary, indent=1) + "\n"


def test_execute_refuses_detections_of_another_config(tmp_path: Path) -> None:
    config = make_config()
    prepared = make_prepared(make_gt(), [], {}, dataclasses.replace(config, depth_offset=2))
    with pytest.raises(ValueError, match="detection config"):
        pipeline.execute(tmp_path / "run", "toy", config, prepared)


def test_describe_files_rejects_unknown_file(tmp_path: Path) -> None:
    (tmp_path / "mystery.txt").write_text("x")
    with pytest.raises(KeyError, match="mystery"):
        pipeline.describe_files(tmp_path)


# ---------------------------------------------------------------- summary helpers


def test_mean_and_per_seed_skips_undefined_values() -> None:
    assert pipeline.mean_and_per_seed({0: 1.0, 1: None, 2: 3.0}) == {
        "mean": 2.0,
        "per_seed": {"0": 1.0, "1": None, "2": 3.0},
    }
    assert pipeline.mean_and_per_seed({0: None})["mean"] is None


def test_format_summary_mentions_every_tau(tmp_path: Path) -> None:
    _, summary = make_run(tmp_path)
    text = pipeline.format_summary(summary)
    assert summary["run_id"] in text
    assert all(f"\n{tau} " in text for tau in ("0.1", "0.25"))
    assert "recall bound" in text and "FN causes tau=0.25" in text and "fusion: 2 objects" in text
    assert "kind: pipeline" in text and "TP purity 1.000 (2/2)" in text and "Wilson 95" in text
    assert "FP scorer tau=0.25" in text and "FP origin tau=0.25" in text


def test_write_json_converts_numpy(tmp_path: Path) -> None:
    pipeline.write_json(tmp_path / "x.json", {"a": np.float32(1.5), "b": np.int64(2), "c": np.arange(2)})
    assert json.loads((tmp_path / "x.json").read_text()) == {"a": 1.5, "b": 2, "c": [0, 1]}


def load_script():
    spec = importlib.util.spec_from_file_location("run_pipeline_script", REPO / "scripts" / "run_pipeline.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_choose_best_takes_max_f1_and_breaks_ties_by_listed_order() -> None:
    module = load_script()
    rows = [{"f1": 0.4}, {"f1": 0.5}, {"f1": 0.5}, {"f1": None}]
    assert module.choose_best(rows) is rows[1]
    assert module.choose_best([{"f1": None}, {"f1": 0.0}]) == {"f1": 0.0}
    assert module.choose_best([{"f1": None}, {"f1": None}]) == {"f1": None}


def test_parse_axes_rejects_bad_json() -> None:
    module = load_script()
    assert module.parse_axes('{"fusion.k": [2, 3], "gate": [0.15]}') == {"fusion.k": [2, 3], "gate": [0.15]}
    for bad in ("not json", "[1, 2]", '{"gate": 0.2}', "{}", '{"gate": []}'):
        with pytest.raises(ValueError):
            module.parse_axes(bad)


def test_config_from_args_applies_overrides_and_policies() -> None:
    module = load_script()
    args = module.build_parser().parse_args(
        [
            "--scene",
            "x",
            "--k",
            "4",
            "--gate",
            "0.4",
            "--max-range",
            "3",
            "--frames-policy-eval",
            "pose_rule",
            "--seeds",
            "7",
        ]
    )
    config = module.config_from_args(args)
    assert (config.fusion.k, config.gate, config.cleaning.max_range) == (4, 0.4, 3.0)
    assert (config.frames_policy_eval, config.frames_policy_infer, config.benchmark.seeds) == ("pose_rule", "all", (7,))
    assert config.benchmark.duplicate_gate == 0.25


# ---------------------------------------------------------------- real segmenters: config


def test_real_segmenter_config_hash_key_and_round_trip() -> None:
    oracle = make_config()
    sam = make_config(segmenter="sam3")
    assert sam.real_segmenter and not oracle.real_segmenter
    assert pipeline.make_run_id("toy", sam) == f"toy_sam3_iphone_{pipeline.config_hash(sam)}"
    d = pipeline.config_to_dict(sam)
    assert d["segdet"] == {
        "min_score": 0.3, "same_class_nms_iou": 0.5, "cross_class_nms_iou": 0.7, "min_mask_px": 20,
        "containment_keep": "off", "containment_frac": 0.8, "class_merges": [["mug", "cup"]],
    }  # fmt: skip
    old = {k: v for k, v in d["segdet"].items() if k != "class_merges"}  # a file written before the field existed
    assert pipeline.config_from_dict({**d, "segdet": old}).segdet.class_merges == ()
    assert pipeline.config_from_dict(d) == sam
    # the oracle config dict, hash and detection key do not know the segdet settings (old run ids stay valid)
    assert "segdet" not in pipeline.config_to_dict(oracle) and "segdet" not in json.loads(
        pipeline.detection_key(oracle)
    )
    loud = dataclasses.replace(oracle, segdet=dataclasses.replace(oracle.segdet, min_score=0.9))
    assert pipeline.config_hash(loud) == pipeline.config_hash(oracle)
    assert pipeline.detection_key(loud) == pipeline.detection_key(oracle)
    # for a real segmenter every segdet field changes the hash, the manifest config and the detection key
    for field, value in (
        ("min_score", 0.5),
        ("same_class_nms_iou", 0.4),
        ("cross_class_nms_iou", 1.0),
        ("min_mask_px", 5),
    ):
        other = pipeline.apply_setting(sam, f"segdet.{field}", value)
        assert pipeline.config_hash(other) != pipeline.config_hash(sam)
        assert pipeline.detection_key(other) != pipeline.detection_key(sam)
    assert pipeline.detection_key(sam) != pipeline.detection_key(make_config(segmenter="gdino_sam2"))
    assert pipeline.detection_key(dataclasses.replace(sam, gate=0.4)) == pipeline.detection_key(sam)  # fusion etc. no


def test_chunked_gdino_variant_is_a_real_segmenter_with_its_own_seg_dir() -> None:
    cfg = make_config(segmenter="gdino_sam2_c3")
    assert cfg.real_segmenter
    assert pipeline.detection_key(cfg) != pipeline.detection_key(make_config(segmenter="gdino_sam2"))
    assert pipeline.make_run_id("s", cfg).startswith("s_gdino_sam2_c3_")


def test_real_segmenter_takes_the_pose_rule_for_analysis_but_refuses_oracle_fusion() -> None:
    make_config(segmenter="sam3", frames_policy_eval="pose_rule")  # depth-source analysis only (D-33, D-6)
    with pytest.raises(ValueError, match="oracle"):
        make_config(segmenter="gdino_sam2", fusion_mode="oracle")
    make_config(segmenter="sam3", frames_policy_infer="pose_flag")  # the GT-free flag works for all


def test_grid_axes_accept_segdet_fields() -> None:
    sam = make_config(segmenter="sam3")
    out = pipeline.apply_settings(sam, {"segdet.min_score": 0.5, "segdet.min_mask_px": 40, "fusion.k": 3})
    assert (out.segdet.min_score, out.segdet.min_mask_px, out.fusion.k) == (0.5, 40, 3)
    with pytest.raises(ValueError, match="unknown config field"):
        pipeline.apply_setting(sam, "segdet.nope", 1)
    with pytest.raises(ValueError, match="min_score"):
        pipeline.apply_setting(sam, "segdet.min_score", 1.5)


# ---------------------------------------------------------------- evaluation guard


@pytest.fixture(autouse=True)
def _test_operating_points(monkeypatch) -> None:
    """The guard tests build their own frozen dirs: admit their file names as operating points (any sha1)."""
    names = ("ops.json", "ok.json", "none.json", "other.json", "bad.json")
    monkeypatch.setattr(pipeline, "OPERATING_POINTS", {**pipeline.OPERATING_POINTS, **dict.fromkeys(names)})


def test_evaluation_scenes_need_frozen_config_and_flag(tmp_path: Path) -> None:
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    cfg = frozen / "ops.json"
    cfg.write_text(json.dumps({"vocabulary_sha1": VOCAB_SHA1, "config": pipeline.config_to_dict(make_config())}))
    outside = tmp_path / "other.json"
    outside.write_text("{}")
    bad = frozen / "bad.json"
    bad.write_text("{}")
    check = pipeline.check_evaluation_access
    assert check("cc5237fd77", None, False, frozen) is None  # development scene: nothing needed
    for scene in ("0d2ee665be", "9071e139d9", " 0D2EE665BE ", "outputs/seg/sam3/9071e139d9"):
        with pytest.raises(pipeline.EvaluationGuardError):
            check(scene, None, False, frozen)
        with pytest.raises(pipeline.EvaluationGuardError, match="evaluation-run"):
            check(scene, cfg, False, frozen)  # the file alone is not enough
        with pytest.raises(pipeline.EvaluationGuardError, match="frozen-config"):
            check(scene, None, True, frozen)  # the flag alone is not enough
        with pytest.raises(pipeline.EvaluationGuardError, match="does not exist"):
            check(scene, frozen / "missing.json", True, frozen)
        with pytest.raises(pipeline.EvaluationGuardError, match="not under"):
            check(scene, outside, True, frozen)
    clearance = check("0d2ee665be", cfg, True, frozen)
    assert clearance is not None and clearance.frozen_config == cfg.resolve() and len(clearance.sha1) == 40
    assert clearance.config_hash == pipeline.config_hash(make_config())
    with pytest.raises(pipeline.EvaluationGuardError, match="not a valid frozen config"):
        check("0d2ee665be", bad, True, frozen)
    with pytest.raises(pipeline.EvaluationGuardError, match="not under"):  # no escape through ..
        check("0d2ee665be", frozen / ".." / "other.json", True, frozen)


def test_prepare_and_run_refuse_evaluation_scenes_before_reading_anything(tmp_path: Path) -> None:
    config = make_config()
    dirs = Dirs(
        data=tmp_path / "nodata", outputs=tmp_path / "noout", repo=tmp_path
    )  # nothing exists: a read would fail
    for scene in pipeline.EVALUATION_SCENES:
        with pytest.raises(pipeline.EvaluationGuardError):
            pipeline.prepare(scene, config, dirs)
        with pytest.raises(pipeline.EvaluationGuardError):
            pipeline.run(scene, make_config(segmenter="sam3"), dirs)
    assert not (tmp_path / "noout").exists()
    # a development scene gets past the guard and then fails on the missing input, not on the guard
    with pytest.raises(FileNotFoundError):
        pipeline.prepare("cc5237fd77", config, dirs)


VOCAB_SHA1 = hashlib.sha1(VOCABULARY_JSON.read_bytes()).hexdigest()


def test_a_clearance_needs_the_vocabulary_it_was_frozen_with(tmp_path: Path) -> None:
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    config = {"config": pipeline.config_to_dict(make_config(segmenter="sam3"))}
    for name, extra in (("none.json", {}), ("other.json", {"vocabulary_sha1": "0" * 40})):
        (frozen / name).write_text(json.dumps({**config, **extra}))
        with pytest.raises(pipeline.EvaluationGuardError, match="vocabulary"):
            pipeline.check_evaluation_access("0d2ee665be", frozen / name, True, frozen)
    (frozen / "ok.json").write_text(json.dumps({**config, "vocabulary_sha1": VOCAB_SHA1}))
    assert pipeline.check_evaluation_access("0d2ee665be", frozen / "ok.json", True, frozen) is not None


def test_a_clearance_admits_only_the_frozen_config(tmp_path: Path) -> None:
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    cfg = frozen / "ops.json"
    cfg.write_text(
        json.dumps({"vocabulary_sha1": VOCAB_SHA1, "config": pipeline.config_to_dict(make_config(segmenter="sam3"))})
    )
    clearance = pipeline.check_evaluation_access("0d2ee665be", cfg, True, frozen)
    dirs = Dirs(data=tmp_path / "nodata", outputs=tmp_path / "noout", repo=tmp_path)
    other = make_config(segmenter="sam3", gate=0.4)
    with pytest.raises(pipeline.EvaluationGuardError, match="not the frozen one"):
        pipeline.prepare("0d2ee665be", other, dirs, clearance=clearance)
    with pytest.raises(pipeline.EvaluationGuardError, match="not the frozen one"):
        pipeline.run("0d2ee665be", other, dirs, clearance=clearance)
    with pytest.raises(FileNotFoundError):  # the frozen config itself passes the guard (then the input is missing)
        pipeline.prepare("0d2ee665be", make_config(segmenter="sam3"), dirs, clearance=clearance)


def test_cli_exits_with_code_4_before_any_input_is_read(tmp_path: Path, monkeypatch, capsys) -> None:
    module = load_script()
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    cfg = frozen / "ops.json"
    cfg.write_text(json.dumps({"vocabulary_sha1": VOCAB_SHA1, "config": pipeline.config_to_dict(make_config())}))
    monkeypatch.setattr(pipeline, "FROZEN_CONFIG_DIR", frozen)

    def boom(*a, **k):
        raise AssertionError("an input was read")

    for name in ("load_config", "prepare", "run", "load_mesh"):
        monkeypatch.setattr(pipeline, name, boom)
    base = ["--outputs", str(tmp_path / "out"), "--data", str(tmp_path / "data"), "--scene"]
    for scene in ("0d2ee665be", "9071e139d9"):
        assert module.main([*base, scene]) == 4
        assert module.main([*base, scene, "--frozen-config", str(cfg)]) == 4
        assert module.main([*base, scene, "--evaluation-run"]) == 4
        assert module.main([*base, scene, "--evaluation-run", "--frozen-config", str(tmp_path / "x.json")]) == 4
        assert module.main([*base, scene, "--segmenter", "sam3", "--grid", '{"gate": [0.1]}']) == 4
    ok = ["--frozen-config", str(cfg), "--evaluation-run"]
    for extra in (["--k", "3"], ["--gate", "0.4"], ["--min-score", "0.2"], ["--seeds", "5"], ["--grid", "{}"]):
        assert module.main([*base, "0d2ee665be", *ok, *extra]) == 4  # no overrides and no grid under a clearance
    assert "evaluation guard" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
    # with both, the guard lets the run start (here: into the stub, which proves nothing was read before it)
    with pytest.raises(AssertionError, match="an input was read"):
        module.main([*base, "0d2ee665be", "--frozen-config", str(cfg), "--evaluation-run"])
    # a development scene is not guarded
    with pytest.raises(AssertionError, match="an input was read"):
        module.main([*base, "cc5237fd77"])


def test_config_from_args_segmenter_and_segdet_flags() -> None:
    module = load_script()
    args = module.build_parser().parse_args(
        [
            "--scene", "x", "--segmenter", "sam3", "--min-score", "0.4", "--same-class-nms-iou", "0.6",
            "--cross-class-nms-iou", "1.0", "--min-mask-px", "30", "--merge-iou", "0.35",
            "--frames-policy-infer", "pose_flag",
        ]
    )  # fmt: skip
    config = module.config_from_args(args)
    assert config.segmenter == "sam3" and config.fusion.merge_iou == 0.35
    assert config.segdet == pipeline.SegDetParams(0.4, 0.6, 1.0, 30)
    default = module.config_from_args(module.build_parser().parse_args(["--scene", "x"]))
    assert default.segmenter == "oracle" and default.segdet == pipeline.SegDetParams()
    analysis = module.build_parser().parse_args(
        ["--scene", "x", "--segmenter", "sam3", "--frames-policy-eval", "pose_rule"]
    )  # the depth-source analysis (D-33, D-6)
    assert module.config_from_args(analysis).frames_policy_eval == "pose_rule"


# ---------------------------------------------------------------- recall decomposition


def decomposition_case():
    """Removed cups 30..38, one per stage; 39 is a remaining cup next to 35 (touching, and dominating their object)."""
    from scene_graph_c.fusion import RejectedView

    cx = {i: (float(i), 0.0, 0.8) for i in (*range(30, 39), 40)}
    cx[39] = (35.1, 0.0, 0.8)  # touching 35: 10 cm boxes, centres 10 cm apart
    gt = {"nodes": [thing(i, "cup", xyz) for i, xyz in cx.items() if i != 40], "edges": []}
    removed = [f"obj_{i}" for i in range(30, 39)]
    rejected = RejectedView(0, np.zeros(3), 0.5, 0.1, 10, instance_id=34)
    objects = [
        fused(0, "cup", cx[30], (30,)),  # TP
        fused(1, "cup", cx[36], (36,)),  # matched to a remaining node: absorbed
        fused(2, "cup", cx[35], (35, 39)),  # 39 dominates: 35 is merged into another instance
        fused(3, "cup", cx[37], (37,)),  # inserted, class-agnostic TP only
        fused(4, "cup", (cx[38][0] + 1.0, 0, 0.8), (38,)),  # inserted 1 m off
        dataclasses.replace(fused(5, "cup", cx[40], (40,)), rejected=(rejected,)),  # holds 34 only as a rejected view
    ]
    g_out = {
        "nodes": [
            {**thing(900, "cup", cx[30]), "id": "pred_0"},
            {**thing(901, "cup", cx[35]), "id": "pred_1"},
            {**thing(902, "plate", cx[37]), "id": "pred_2"},
            {**thing(903, "cup", (39.0, 0, 0.8)), "id": "pred_3"},
            {**thing(904, "cup", cx[40]), "id": "pred_4"},
        ],
        "edges": [],
    }
    inserted_as = {0: "pred_0", 2: "pred_1", 3: "pred_2", 4: "pred_3", 5: "pred_4"}
    association = Association([Match(1, "obj_99", 0.0)], [0, 2, 3, 4, 5])
    matches = {
        "class_aware": {"tp": [{"removed_id": "obj_30", "pred_id": "pred_0", "distance": 0.0}], "fp": [], "fn": []},
        "class_agnostic": {
            "tp": [
                {"removed_id": "obj_30", "pred_id": "pred_0", "distance": 0.0},
                {"removed_id": "obj_37", "pred_id": "pred_2", "distance": 0.0},
            ],
            "fp": [],
            "fn": [],
        },
    }
    dets = []
    for inst in (30, 33, 34, 35, 36, 37, 38, 40):
        dets += detections_of(inst, "cup", cx[inst], n=2)
    dets += detections_of(39, "cup", cx[39], n=3)  # more detections than 35 in the frames of their object
    dets = [dataclasses.replace(d, frame=d.frame % 2) for d in dets]
    masked = frozenset({30, 32, 33, 34, 35, 36, 37, 38, 39, 40})  # 31: no 2D mask at all; 32: masks, no detection
    config = make_config()
    prepared = dataclasses.replace(make_prepared(gt, dets, {}, config), mask_instances={0: masked, 1: frozenset()})
    return removed, matches, prepared, objects, association, inserted_as, g_out


def test_recall_decomposition_assigns_the_first_lost_stage() -> None:
    removed, matches, prepared, objects, association, inserted_as, g_out = decomposition_case()
    res = pipeline.recall_decomposition(removed, matches, prepared, objects, association, inserted_as, g_out, 0.25)
    assert res["per_removed"] == {
        "obj_30": "matched",
        "obj_31": "never_segmented",
        "obj_32": "lost_in_lifting",
        "obj_33": "fusion_filtered_by_k_support",
        "obj_34": "fusion_all_views_rejected",
        "obj_35": "fusion_merged_into_other_instance",
        "obj_36": "association_absorbed_by_remaining",
        "obj_37": "association_wrong_class",
        "obj_38": "association_centroid_off",
    }
    assert sum(res["counts"].values()) == 9 and all(
        res["counts"][c] == 1 for c in res["counts"] if c != "association_other"
    )
    groups = {g: sum(res["counts"][c] for c in members) for g, members in pipeline.DECOMPOSITION_GROUPS.items()}
    assert groups == {
        "a_never_segmented": 1, "b_lost_in_lifting": 1, "c_lost_in_fusion": 3,
        "d_lost_in_association": 3, "e_matched": 1,
    }  # fmt: skip
    # the touching same-class merge: the object of 35 and the remaining 39, boxes 0 apart
    touch = res["touching_same_class_merge"]
    assert touch["n_objects"] == 1 and touch["objects"] == {"2": [[35, 39]]}
    assert touch["removed_stage"] == {"obj_35": "fusion_merged_into_other_instance"}
    assert res["anchor_wrong_given_tp"] == {"n_tp": 1, "type_agnostic": 0, "type_aware": 0}


def test_recall_decomposition_splits_in_vocabulary_things() -> None:
    removed, matches, prepared, objects, association, inserted_as, g_out = decomposition_case()
    prepared = dataclasses.replace(prepared, in_vocab_labels=frozenset({"cup"}))
    for n in prepared.gt["nodes"]:
        if n["id"] in ("obj_31", "obj_32"):
            n["label"] = "vase"  # out of vocabulary
    res = pipeline.recall_decomposition(removed, matches, prepared, objects, association, inserted_as, g_out, 0.25)
    assert res["n_removed_in_vocab"] == 7
    assert res["counts"]["never_segmented"] == 1 and res["counts_in_vocab"]["never_segmented"] == 0
    assert res["counts_in_vocab"]["lost_in_lifting"] == 0 and res["counts_in_vocab"]["matched"] == 1


def test_recall_decomposition_is_in_every_run_and_pooled(tmp_path: Path) -> None:
    run_dir, summary = make_run(tmp_path)  # oracle run with hand-made detections (no mask_instances recorded)
    fail = json.loads((run_dir / "removal" / "0" / "failures.json").read_text())
    dec = fail["by_tau"]["0.25"]["recall_decomposition"]
    assert dec["per_removed"]["obj_10"] == "matched" and sum(dec["counts"].values()) == 4
    pooled = summary["failures"]["0.25"]["recall_decomposition"]
    assert pooled["total_over_seeds"] == dec["counts"] and pooled["per_seed"]["0"] == dec["counts"]
    assert sum(pooled["groups_over_seeds"].values()) == 4
    text = pipeline.format_summary(summary)
    assert "recall decomposition tau=0.25" in text and "never_segmented" in text and "touching same-class merge" in text
    assert "R in-vocab" in text


def test_pooled_decomposition_sums_over_seeds() -> None:
    removed, matches, prepared, objects, association, inserted_as, g_out = decomposition_case()
    one = pipeline.recall_decomposition(removed, matches, prepared, objects, association, inserted_as, g_out, 0.25)
    pooled = pipeline.pooled_decomposition({0: one, 1: one})
    assert pooled["total_over_seeds"]["matched"] == 2 and pooled["groups_over_seeds"]["c_lost_in_fusion"] == 6
    assert pooled["touching_same_class_merge"]["n_objects_per_seed"] == {"0": 1, "1": 1}
    assert (
        pooled["touching_same_class_merge"]["removed_in_them_by_stage_over_seeds"]["fusion_merged_into_other_instance"]
        == 2
    )


# ---------------------------------------------------------------- real segmenter run: map, leakage, manifest


def real_run(tmp_path: Path, erase_ids: bool = False, name: str = "r") -> tuple[Path, dict]:
    """A 'sam3' run on the toy scene: three vocabulary things are detected, the bottle (out of vocabulary) is not."""
    gt = make_gt()
    config = make_config(segmenter="sam3")
    dets = detections_of(10, "cup", (-1.0, 0.0, 0.8)) + detections_of(11, "cup", (0.0, 0.0, 0.8))
    dets += detections_of(12, "book", (0.5, 0.2, 0.8))
    if erase_ids:
        dets = [dataclasses.replace(d, instance_id=-1) for d in dets]
    prepared = dataclasses.replace(
        make_prepared(gt, dets, {i: visibility_row(i) for i in (10, 11, 12, 13)}, config),
        gt_class_map={"cup": "cup", "book": "book"},
        in_vocab_labels=frozenset({"cup", "book"}),
        mask_instances={0: frozenset({10, 11, 12})},
    )
    run_dir = tmp_path / name / pipeline.make_run_id("toy", config)
    return run_dir, pipeline.execute(run_dir, "toy", config, prepared, Dirs(repo=tmp_path))


def test_real_segmenter_run_applies_gt_class_map_and_records_it(tmp_path: Path) -> None:
    run_dir, summary = real_run(tmp_path)
    m = summary["by_tau"]["0.25"]["class_aware"]
    assert m["tp"]["mean"] == 3 and m["recall"]["mean"] == 0.75  # 13 (a bottle, out of vocabulary) is never found
    assert m["n_removed_in_vocab"]["mean"] == 3 and m["recall_in_vocab"]["mean"] == 1.0
    assert summary["pooled_over_seeds"]["0.25"]["class_aware"]["recall_in_vocab"] == 1.0
    assert summary["gt_class_map_applied"] is True and summary["segmenter"] == "sam3"
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["gt_class_map_applied"] is True and manifest["config"]["segdet"]["min_score"] == 0.3
    assert manifest["vocabulary"]["sha1"] and manifest["kind"] == "pipeline"
    matches = json.loads((run_dir / "removal" / "0" / "matches.json").read_text())
    assert len(matches["0.25"]["class_aware"]["tp"]) == 3
    dec = json.loads((run_dir / "removal" / "0" / "failures.json").read_text())["by_tau"]["0.25"][
        "recall_decomposition"
    ]
    assert dec["per_removed"] == {
        "obj_10": "matched",
        "obj_11": "matched",
        "obj_12": "matched",
        "obj_13": "never_segmented",
    }
    assert dec["counts_in_vocab"]["never_segmented"] == 0


def test_oracle_run_applies_no_class_map_but_reports_in_vocab_recall(tmp_path: Path) -> None:
    run_dir, summary = make_run(tmp_path)
    assert summary["gt_class_map_applied"] is False
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["gt_class_map_applied"] is False and manifest["segmentation"] is None
    assert "segdet" not in manifest["config"]
    m = summary["by_tau"]["0.25"]["class_aware"]
    assert m["n_removed_in_vocab"]["mean"] == 4 and m["recall_in_vocab"]["mean"] == m["recall"]["mean"]  # unset: all


def test_leakage_erasing_diagnostic_instance_ids_leaves_g_out_identical(tmp_path: Path) -> None:
    run_a, _ = real_run(tmp_path, name="a")
    run_b, _ = real_run(tmp_path, erase_ids=True, name="b")
    for name in ("g_out", "g_out_baseline", "g_prime", "associations", "parents", "matches", "score"):
        a = (run_a / "removal" / "0" / f"{name}.json").read_text()
        b = (run_b / "removal" / "0" / f"{name}.json").read_text()
        assert a == b, name
    assert (run_a / "fused_points.npz").read_bytes() == (run_b / "fused_points.npz").read_bytes()


# ---------------------------------------------------------------- support filter


def with_cameras(prepared: Prepared, n_frames: int = 10) -> Prepared:
    """Identity cameras looking along +z at the toy things (f = 30 px), constant 5 m depth: nothing occludes."""
    K = np.array([[30.0, 0, 128.0], [0, 30.0, 96.0], [0, 0, 1.0]])
    depth = {f: np.full((192, 256), 5.0, np.float32) for f in range(n_frames)}
    poses = {f: np.eye(4) for f in range(n_frames)}
    return dataclasses.replace(prepared, depth_maps=depth, poses=poses, K_depth=K)


def test_support_settings_are_in_config_hash_dict_and_grid() -> None:
    config = make_config()
    assert config.support.min_support == 0.0
    d = pipeline.config_to_dict(config)
    assert d["support"]["min_support"] == 0.0 and pipeline.config_from_dict(d) == config
    on = pipeline.apply_setting(config, "support.min_support", 0.3)
    assert on.support.min_support == 0.3 and pipeline.config_hash(on) != pipeline.config_hash(config)
    assert pipeline.detection_key(on) == pipeline.detection_key(config)  # a fusion-side setting
    with pytest.raises(ValueError):
        pipeline.apply_setting(config, "support.nonsense", 1)


def test_apply_support_records_ratios_and_filters_without_renumbering() -> None:
    config = make_config(support=pipeline.SupportSettings(min_support=0.5))
    gt = make_gt()
    prepared = with_cameras(make_prepared(gt, [], {}, config))
    good = fused(1, "cup", (0.0, 0.0, 0.8), frames=tuple(range(10)))
    frag = fused(2, "cup", (0.1, 0.0, 0.8), frames=(0, 1))
    kept, stats, removed = pipeline.apply_support([good, frag], config, prepared, set())
    assert [o.id for o in kept] == [1] and [o.id for o in removed] == [2]
    assert stats[1] == {"ratio": 1.0, "n_detected": 10, "n_expected": 10}
    assert stats[2]["ratio"] == 0.2 and stats[2]["n_expected"] == 10
    # flagged frames count neither as expected nor (the caller drops their detections) as detected
    _, stats_ex, _ = pipeline.apply_support([frag], config, prepared, set(range(2, 10)))
    assert stats_ex[2] == {"ratio": 1.0, "n_detected": 2, "n_expected": 2}
    off = dataclasses.replace(config, support=pipeline.SupportSettings())
    kept_off, stats_off, removed_off = pipeline.apply_support([good, frag], off, prepared, set())
    assert len(kept_off) == 2 and not removed_off and stats_off[2]["ratio"] == 0.2
    oracle = dataclasses.replace(config, fusion_mode="oracle")
    assert pipeline.apply_support([good, frag], oracle, prepared, set()) == ([good, frag], {}, [])


def test_run_records_support_and_filters(tmp_path: Path) -> None:
    def run_with(min_support: float, name: str):
        config = make_config(support=pipeline.SupportSettings(min_support=min_support))
        gt = make_gt()
        dets = detections_of(10, "cup", (-1.0, 0.0, 0.8)) + detections_of(11, "cup", (0.0, 0.0, 0.8))
        prepared = with_cameras(make_prepared(gt, dets, {i: visibility_row(i) for i in (10, 11)}, config))
        (tmp_path / "repo").mkdir(parents=True, exist_ok=True)
        run_dir = tmp_path / name
        summary = pipeline.execute(run_dir, "toy", config, prepared, Dirs(repo=tmp_path / "repo"))
        return run_dir, summary

    run_dir, summary = run_with(0.0, "off")
    rec = json.loads((run_dir / "fused_objects.json").read_text())
    assert len(rec["objects"]) == 2 and rec["removed_by_support"] == []
    assert all(
        o["support_ratio"] == 0.3 and o["n_frames_detected"] == 3 and o["n_frames_expected"] == 10
        for o in rec["objects"]
    )
    assert summary["support"]["n_removed"] == 0 and summary["support"]["ratio_quantiles"]["p50"] == 0.3
    assert "support: min 0" in pipeline.format_summary(summary)
    run_dir, summary = run_with(0.5, "on")
    rec = json.loads((run_dir / "fused_objects.json").read_text())
    assert rec["objects"] == [] and len(rec["removed_by_support"]) == 2
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["counts"]["n_fused_objects"] == 0 and manifest["counts"]["n_removed_by_support"] == 2
    assert summary["n_objects"] == 0 and summary["support"]["n_removed"] == 2


# ---------------------------------------------------------------- containment settings in the config


def test_containment_settings_are_in_hash_key_and_manifest() -> None:
    sam = make_config(segmenter="sam3")
    assert pipeline.config_to_dict(sam)["segdet"]["containment_keep"] == "off"  # defaults are written out too
    for setting, value in (
        ("containment_keep", "larger"),
        ("containment_keep", "higher_score"),
        ("containment_frac", 0.6),
    ):
        other = pipeline.apply_setting(sam, f"segdet.{setting}", value)
        assert pipeline.config_hash(other) != pipeline.config_hash(sam)
        assert pipeline.detection_key(other) != pipeline.detection_key(sam)
        assert json.loads(pipeline.detection_key(other))["segdet"][setting] == value
        assert pipeline.config_to_dict(other)["segdet"][setting] == value
        assert pipeline.config_from_dict(pipeline.config_to_dict(other)) == other
    larger = pipeline.apply_setting(sam, "segdet.containment_keep", "larger")
    assert pipeline.config_hash(larger) != pipeline.config_hash(
        pipeline.apply_setting(larger, "segdet.containment_keep", "higher_score")
    )
    with pytest.raises(ValueError, match="containment_keep"):
        pipeline.apply_setting(sam, "segdet.containment_keep", "smaller")
    oracle = make_config()  # the oracle config does not know any segdet setting
    assert pipeline.config_hash(pipeline.apply_setting(oracle, "segdet.containment_keep", "larger")) == (
        pipeline.config_hash(oracle)
    )


def test_containment_flags_reach_the_config_and_the_evaluation_guard() -> None:
    module = load_script()
    args = module.build_parser().parse_args(
        ["--scene", "toy", "--segmenter", "sam3", "--containment-keep", "larger", "--containment-frac", "0.7"]
    )
    config = module.config_from_args(args)
    assert (config.segdet.containment_keep, config.segdet.containment_frac) == ("larger", 0.7)
    assert module.config_flags_given(args) == ["--segmenter", "--containment-keep", "--containment-frac"]
    default = module.config_from_args(module.build_parser().parse_args(["--scene", "toy", "--segmenter", "sam3"]))
    assert default.segdet == pipeline.SegDetParams()


# ---------------------------------------------------------------- grid memoisation


MEMO_GRID = {
    "fusion.k": [1, 2, 3, 4],
    "support.min_support": [0.0, 0.25],
    "gate": [0.15, 0.25],
    "fusion.fuse_overlap": [0.25, 0.1],
}


def memo_prepared(config: PipelineConfig) -> Prepared:
    """Six things seen in 1 to 4 frames of 10 (k renumbers the objects; support thresholds drop some)."""
    dets = (
        detections_of(10, "cup", (-1.0, 0.0, 0.8), n=4)
        + detections_of(11, "cup", (0.0, 0.0, 0.8), n=3)
        + detections_of(12, "book", (0.5, 0.2, 0.8), n=2)
        + detections_of(13, "bottle", (1.0, -0.2, 0.8), n=1)
        + detections_of(14, "cup", (-0.5, 0.3, 0.8), n=2)
        + detections_of(15, "book", (0.2, -0.3, 0.8), n=4)
    )
    vis = {i: visibility_row(i) for i in range(10, 16)}
    return with_cameras(make_prepared(make_gt(), dets, vis, config))


def run_files(run_dir: Path) -> dict[str, bytes]:
    """The result files of a run directory (not the manifest: it holds times and the shared-file path)."""
    return {
        str(p.relative_to(run_dir)): p.read_bytes()
        for p in sorted(run_dir.rglob("*"))
        if p.is_file() and p.name not in ("manifest.json", "detections.npz")
    }


def test_grid_memo_fuse_equals_plain_fuse_for_every_k_and_excluded_frames() -> None:
    config = make_config(segmenter="sam3")
    prepared = memo_prepared(config)
    memo = pipeline.GridMemo(prepared)
    for exclude in (set(), {0, 1}):
        for k in (1, 2, 3, 4, 5):
            cell = pipeline.apply_setting(config, "fusion.k", k)
            plain = pipeline.fuse(prepared.detections, cell, exclude)
            got = memo.fuse(cell, exclude)
            assert [o.id for o in got] == list(range(len(plain)))
            assert len(got) == len(plain)
            for a, b in zip(got, plain, strict=True):
                assert (a.id, a.label, a.frames, a.n_detections, a.instance_ids) == (
                    b.id, b.label, b.frames, b.n_detections, b.instance_ids,
                )  # fmt: skip
                np.testing.assert_array_equal(a.points, b.points)
                np.testing.assert_array_equal(a.bbox, b.bbox)
    assert memo.n_fusions == 2  # one fusion per set of excluded frames, whatever k


def test_grid_memo_support_equals_plain_and_computes_each_object_once() -> None:
    config = make_config(segmenter="sam3", support=pipeline.SupportSettings(min_support=0.3))
    prepared = memo_prepared(config)
    memo = pipeline.GridMemo(prepared)
    for k in (1, 2, 3):
        cell = pipeline.apply_setting(config, "fusion.k", k)
        objs = memo.fuse(cell, set())
        got = memo.support(objs, cell, set())
        plain = pipeline.apply_support(pipeline.fuse(prepared.detections, cell, set()), cell, prepared, set())
        assert got[1] == plain[1]  # the stats per object id
        assert [o.id for o in got[0]] == [o.id for o in plain[0]] and [o.id for o in got[2]] == [o.id for o in plain[2]]
    assert memo.n_support_calls == len(memo._fused[next(iter(memo._fused))])  # k = 1 fused set: each object once


def test_grid_equals_plain_runs_cell_by_cell(tmp_path: Path, monkeypatch) -> None:
    module = load_script()
    config = make_config(segmenter="sam3")
    prepared = memo_prepared(config)
    monkeypatch.setattr(pipeline, "prepare", lambda *a, **k: prepared)
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / "REVISION").write_text("rev\n")
    grid_dirs = Dirs(data=tmp_path, outputs=tmp_path / "grid_out", repo=tmp_path / "repo")
    plain_dirs = Dirs(data=tmp_path, outputs=tmp_path / "plain_out", repo=tmp_path / "repo")
    args = module.build_parser().parse_args(["--scene", "toy", "--segmenter", "sam3", "--grid", json.dumps(MEMO_GRID)])
    assert module.run_grid(args, config, grid_dirs) == 0
    grid = json.loads((grid_dirs.runs / "toy_grid_sam3_iphone_greedy.json").read_text())
    cells = pipeline.grid_settings(MEMO_GRID)
    assert [r["settings"] for r in grid["rows"]] == cells and grid["n_detection_configs"] == 1
    assert grid["memo"] == {"n_fusions": 2, "n_cells": len(cells)}  # k and the support filter share a fusion
    plain_dirs.runs.mkdir(parents=True)
    n_distinct_objects = set()
    for settings, row in zip(cells, grid["rows"], strict=True):
        cell = pipeline.apply_settings(config, settings)
        plain_run = pipeline.run("toy", cell, plain_dirs, prepared)
        grid_run = Path(row["run_dir"])
        assert grid_run.name == plain_run.name
        got, want = run_files(grid_run), run_files(plain_run)
        assert got.keys() == want.keys() and all(got[k] == want[k] for k in want), settings
        summary = json.loads((plain_run / "summary.json").read_text())
        assert row == module.grid_row(summary, settings, grid_run)
        n_distinct_objects.add(summary["n_objects"])
    assert len(n_distinct_objects) > 2  # the cells really differ (k and support change the object set)


def test_grid_row_carries_the_three_scene_rule_numbers(tmp_path: Path) -> None:
    module = load_script()
    _, summary = real_run(tmp_path)
    row = module.grid_row(summary, {"gate": 0.25}, tmp_path)
    assert row["f1"] == summary["by_tau"]["0.25"]["class_aware"]["f1"]["mean"]
    assert row["recall_in_vocab"] == 1.0 and row["n_objects"] == summary["n_objects"]
    assert row["f1_per_seed"] == {"0": row["f1"]} and row["n_detections"] == summary["n_detections"]


def _frozen_with_variant(tmp_path: Path, changes: dict) -> tuple[Path, Path, Path]:
    """A repo-like tree tmp/configs/frozen/{ops.json, analysis/v.json}; returns (root, ops, variant)."""
    root = tmp_path / "configs" / "frozen"
    (root / "analysis").mkdir(parents=True)
    ops = root / "ops.json"
    ops.write_text(
        json.dumps({"vocabulary_sha1": VOCAB_SHA1, "config": pipeline.config_to_dict(make_config(segmenter="sam3"))})
    )
    doc = {
        "analysis_variant": True,
        "base": "configs/frozen/ops.json",
        "base_sha1": hashlib.sha1(ops.read_bytes()).hexdigest(),
        "changes": changes,
        "vocabulary_sha1": VOCAB_SHA1,
        "config": pipeline.config_to_dict(
            pipeline.apply_settings(make_config(segmenter="sam3"), changes)
            if changes
            else make_config(segmenter="sam3")
        ),
    }
    variant = root / "analysis" / "v.json"
    variant.write_text(json.dumps(doc))
    return root, ops, variant


def test_a_declared_analysis_variant_is_admitted_on_evaluation_scenes(tmp_path: Path) -> None:
    for changes in ({"depth_source": "mesh"}, {"frames_policy_eval": "pose_rule", "depth_source": "mesh"},
                    {"segmenter": "oracle"}):  # fmt: skip
        root, _, variant = _frozen_with_variant(tmp_path / str(len(changes)) / changes.get("segmenter", "r"), changes)
        clearance = pipeline.check_evaluation_access("0d2ee665be", variant, True, root)
        assert clearance is not None and dict(clearance.analysis_changes) == changes
        assert clearance.config_hash == pipeline.config_hash(
            pipeline.apply_settings(make_config(segmenter="sam3"), changes)
        )


def test_an_analysis_variant_is_refused_if_it_does_more_than_it_declares(tmp_path: Path) -> None:
    check = pipeline.check_evaluation_access
    root, ops, variant = _frozen_with_variant(tmp_path / "a", {"depth_source": "mesh"})
    doc = json.loads(variant.read_text())
    doc["config"]["gate"] = 0.4  # an undeclared change
    variant.write_text(json.dumps(doc))
    with pytest.raises(pipeline.EvaluationGuardError, match="exactly the declared"):
        check("0d2ee665be", variant, True, root)
    root, ops, variant = _frozen_with_variant(tmp_path / "b", {"gate": 0.4})  # not an allowed field
    with pytest.raises(pipeline.EvaluationGuardError, match="may change only"):
        check("0d2ee665be", variant, True, root)
    root, ops, variant = _frozen_with_variant(tmp_path / "c", {"segmenter": "gdino_sam2"})
    with pytest.raises(pipeline.EvaluationGuardError, match="only change to"):
        check("0d2ee665be", variant, True, root)
    root, ops, variant = _frozen_with_variant(tmp_path / "d", {"depth_source": "mesh"})
    ops.write_text(ops.read_text() + " ")  # the base changed after the variant was declared
    with pytest.raises(pipeline.EvaluationGuardError, match="changed since"):
        check("0d2ee665be", variant, True, root)


def test_cli_takes_a_frozen_file_on_development_scenes_without_overrides(tmp_path: Path, monkeypatch) -> None:
    module = load_script()
    root, ops, variant = _frozen_with_variant(tmp_path, {"depth_source": "mesh"})
    monkeypatch.setattr(pipeline, "FROZEN_CONFIG_DIR", root)
    seen = {}

    def fake_run(scene, config, dirs, clearance=None, allow_incomplete_seg=False):
        seen["config"], seen["clearance"] = config, clearance
        raise FileNotFoundError("stop here")

    monkeypatch.setattr(pipeline, "run", fake_run)
    base = ["--outputs", str(tmp_path / "out"), "--data", str(tmp_path / "data"), "--scene", "cc5237fd77"]
    assert module.main([*base, "--frozen-config", str(variant)]) == module.EXIT_MISSING_INPUT
    assert seen["config"].depth_source == "mesh" and dict(seen["clearance"].analysis_changes) == {
        "depth_source": "mesh"
    }
    assert module.main([*base, "--frozen-config", str(variant), "--gate", "0.4"]) == 4


def test_only_operating_points_and_flagged_variants_are_admitted(tmp_path: Path) -> None:
    check = pipeline.check_evaluation_access
    root, ops, variant = _frozen_with_variant(tmp_path, {"depth_source": "mesh"})
    tuned = json.loads(ops.read_text())
    tuned["config"]["gate"] = 0.6
    for where in (root / "tuned.json", root / "analysis" / "tuned.json"):  # an unlisted file, even an exact copy
        where.write_text(json.dumps(tuned))
        with pytest.raises(pipeline.EvaluationGuardError, match="neither an operating point"):
            check("0d2ee665be", where, True, root)
    for flag in (False, 0, "", "yes", 1):  # only the literal true marks a variant
        doc = json.loads(variant.read_text()) | {"analysis_variant": flag}
        (root / "analysis" / "f.json").write_text(json.dumps(doc))
        with pytest.raises(pipeline.EvaluationGuardError, match="neither an operating point"):
            check("0d2ee665be", root / "analysis" / "f.json", True, root)
    doc = json.loads(variant.read_text()) | {"base": "configs/frozen/analysis/tuned.json"}  # no laundering via base
    doc["base_sha1"] = hashlib.sha1((root / "analysis" / "tuned.json").read_bytes()).hexdigest()
    (root / "analysis" / "l.json").write_text(json.dumps(doc))
    with pytest.raises(pipeline.EvaluationGuardError, match="not one of the operating points"):
        check("0d2ee665be", root / "analysis" / "l.json", True, root)


def test_fields_the_hash_drops_and_no_op_variants_are_refused(tmp_path: Path) -> None:
    check = pipeline.check_evaluation_access
    root, ops, variant = _frozen_with_variant(tmp_path / "a", {"depth_source": "mesh"})
    doc = json.loads(variant.read_text())
    doc["config"]["fusion"]["exclude_frames"] = [0, 2, 4]
    variant.write_text(json.dumps(doc))
    with pytest.raises(pipeline.EvaluationGuardError, match="exclude_frames"):
        check("0d2ee665be", variant, True, root)
    root, ops, variant = _frozen_with_variant(tmp_path / "b", {"depth_source": "iphone"})
    with pytest.raises(pipeline.EvaluationGuardError, match="do not change"):
        check("0d2ee665be", variant, True, root)
    root, ops, variant = _frozen_with_variant(tmp_path / "c", {"segmenter": "oracle"})
    doc = json.loads(variant.read_text())
    doc["config"]["segdet"] = pipeline.config_to_dict(make_config(segmenter="sam3"))["segdet"]  # dropped for oracle
    variant.write_text(json.dumps(doc))
    with pytest.raises(pipeline.EvaluationGuardError, match="canonical"):
        check("0d2ee665be", variant, True, root)
    (root / "analysis" / "junk.json").write_text("[1, 2]")
    with pytest.raises(pipeline.EvaluationGuardError, match="not a JSON object"):
        check("0d2ee665be", root / "analysis" / "junk.json", True, root)


def test_the_clearance_compares_the_full_config_digest(tmp_path: Path) -> None:
    root, ops, _ = _frozen_with_variant(tmp_path, {"depth_source": "mesh"})
    clearance = pipeline.check_evaluation_access("0d2ee665be", ops, True, root)
    assert clearance is not None and len(clearance.config_digest) == 40
    forged = dataclasses.replace(clearance, config_digest="0" * 40)  # same 8-hex run hash, other digest
    dirs = Dirs(data=tmp_path / "nodata", outputs=tmp_path / "noout", repo=tmp_path)
    with pytest.raises(pipeline.EvaluationGuardError, match="not the frozen one"):
        pipeline.prepare("0d2ee665be", make_config(segmenter="sam3"), dirs, clearance=forged)


def test_the_committed_frozen_files_pass_the_guard() -> None:
    files = [pipeline.FROZEN_CONFIG_DIR / n for n in pipeline.OPERATING_POINTS if n.endswith(".json")]
    files = [f for f in files if f.is_file()] + sorted((pipeline.FROZEN_CONFIG_DIR / "analysis").glob("*.json"))
    assert len(files) >= 2
    for f in files:
        assert pipeline.check_evaluation_access("0d2ee665be", f, True) is not None


# ---------------------------------------------------------------- embedding term (notebook 09)


def test_embedding_off_leaves_config_dicts_and_hashes_unchanged_and_on_round_trips() -> None:
    base = make_config(segmenter="sam3")
    assert "embedding" not in pipeline.config_to_dict(base)
    on = pipeline.apply_settings(base, {"embedding.weight": 1.0, "embedding.min_cos": 0.8})
    d = pipeline.config_to_dict(on)
    assert d["embedding"] == {"weight": 1.0, "min_cos": 0.8, "node_views": 3}
    assert pipeline.config_from_dict(d) == on and pipeline.config_hash(on) != pipeline.config_hash(base)
    with pytest.raises(ValueError, match="real segmenters"):
        pipeline.apply_settings(make_config(), {"embedding.min_cos": 0.8})
    for f in ("sam3.json", "gdino_sam2.json"):
        cfg = pipeline.load_frozen_config(pipeline.FROZEN_CONFIG_DIR / f)
        assert pipeline.config_hash(cfg) == {"sam3.json": "d6dcbbcf", "gdino_sam2.json": "3c2bf3a5"}[f]


def test_an_embedding_variant_is_admitted_and_a_type_change_is_refused(tmp_path: Path) -> None:
    changes = {"embedding.weight": 1.0, "embedding.min_cos": 0.8}
    root, _, variant = _frozen_with_variant(tmp_path / "a", changes)
    clearance = pipeline.check_evaluation_access("0d2ee665be", variant, True, root)
    assert clearance is not None and dict(clearance.analysis_changes) == changes
    root, _, variant = _frozen_with_variant(tmp_path / "b", {"embedding.node_views": 5})
    with pytest.raises(pipeline.EvaluationGuardError, match="may change only"):
        pipeline.check_evaluation_access("0d2ee665be", variant, True, root)


def test_object_embeddings_average_the_kept_views_and_read_the_node_file(tmp_path: Path) -> None:
    from scene_graph_c.fusion import FusedObject

    dirs = pipeline.Dirs(outputs=tmp_path)
    emb_dir = tmp_path / "emb" / "sam3" / "sc"
    emb_dir.mkdir(parents=True)
    (emb_dir / "manifest.json").write_text(json.dumps({"complete": True}))
    e = np.eye(4, dtype=np.float16)
    np.savez(emb_dir / "frame_000010.npz", det_index=np.array([0, 2], np.int32), embeddings=e[[0, 1]])
    np.savez(emb_dir / "frame_000020.npz", det_index=np.array([5], np.int32), embeddings=e[[0]])
    (tmp_path / "emb_nodes").mkdir()
    np.savez(
        tmp_path / "emb_nodes" / "sc.npz",
        node_ids=np.array(["obj_1"]), embeddings=e[[3]].astype(np.float32), node_views=np.int64(3),
    )  # fmt: skip
    c = np.zeros(3)

    def fo(i: int, views: tuple) -> FusedObject:
        return FusedObject(i, "cup", np.zeros((1, 3), np.float32), c, np.stack([c, c]), 2, (10, 20), 0.9, views=views)

    objs = [fo(0, ((10, 0), (10, 2))), fo(1, ((10, 1), (20, 9))), fo(2, ((20, 5),))]
    cfg = pipeline.apply_settings(make_config(segmenter="sam3"), {"embedding.min_cos": 0.5})
    out = pipeline.object_embeddings(objs, "sc", cfg, dirs)
    assert np.allclose(out.objects[0], [2**-0.5, 2**-0.5, 0, 0]) and np.isnan(out.objects[1]).all()
    assert np.allclose(out.objects[2], [1, 0, 0, 0]) and set(out.nodes) == {"obj_1"}
    assert out.stats["n_views"] == 5 and out.stats["n_views_with_embedding"] == 3


def test_select_cells_applies_the_three_scene_rule() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "select_cells", Path(__file__).resolve().parents[1] / "scripts" / "select_cells.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def grid(scene: str, f1s: list) -> dict:
        return {"scene": scene, "rows": [{"settings": {"a": i}, "f1": f} for i, f in enumerate(f1s)]}

    # cell 1 has the top mean (0.50); cell 0 is within 0.01 (0.495) and its worst shortfall from the per-scene bests
    # (x: 0.70 of cell 1, y: 0.80 of cell 2) is 0.31 against 0.50; cell 2 (mean 0.45) is not within 0.01
    res = mod.select([grid("x", [0.50, 0.70, 0.1]), grid("y", [0.49, 0.30, 0.8])])
    assert res["pick"]["index"] == 0 and abs(res["top_mean"] - 0.5) < 1e-12
    # exact tie in mean and shortfall: the earlier cell
    assert mod.select([grid("x", [0.5, 0.5]), grid("y", [0.5, 0.5])])["pick"]["index"] == 0
    with pytest.raises(ValueError):
        mod.select([grid("x", [0.5]), grid("y", [0.5, 0.4])])


def test_pose_source_default_keeps_hashes_and_arkit_changes_hash_and_detection_key() -> None:
    base = make_config(segmenter="sam3")
    assert "pose_source" not in pipeline.config_to_dict(base)
    arkit = dataclasses.replace(base, pose_source="arkit_aligned")
    d = pipeline.config_to_dict(arkit)
    assert d["pose_source"] == "arkit_aligned"
    assert pipeline.config_from_dict(d) == arkit
    assert pipeline.config_hash(arkit) != pipeline.config_hash(base)
    assert "pose_source" not in json.loads(pipeline.detection_key(base))
    assert json.loads(pipeline.detection_key(arkit))["pose_source"] == "arkit_aligned"
    with pytest.raises(ValueError, match="pose_source"):
        dataclasses.replace(base, pose_source="raw")
    with pytest.raises(ValueError, match="frame policies"):
        dataclasses.replace(base, pose_source="arkit_aligned", frames_policy_eval="pose_rule")


def test_a_pose_source_variant_is_admitted(tmp_path: Path) -> None:
    root, _, variant = _frozen_with_variant(tmp_path, {"pose_source": "arkit_aligned"})
    clearance = pipeline.check_evaluation_access("0d2ee665be", variant, True, root)
    assert clearance is not None and dict(clearance.analysis_changes) == {"pose_source": "arkit_aligned"}


def test_extended_held_out_scenes_are_guarded(tmp_path: Path) -> None:
    dirs = Dirs(data=tmp_path / "nodata", outputs=tmp_path / "noout", repo=tmp_path)
    for scene in pipeline.EXTENDED_EVALUATION_SCENES:
        assert pipeline.is_evaluation_scene(scene)
        with pytest.raises(pipeline.EvaluationGuardError):
            pipeline.check_evaluation_access(scene, None, False)
        with pytest.raises(pipeline.EvaluationGuardError):
            pipeline.prepare(scene, make_config(), dirs)
    assert not (tmp_path / "noout").exists()
    assert not pipeline.is_evaluation_scene("cc5237fd77")


def test_large_held_out_order_is_the_seeded_permutation_and_guarded() -> None:
    doc = json.loads(pipeline.HELD_OUT_B3_JSON.read_text())
    order = doc["order"]
    assert len(order) == 40 and len(set(order)) == 40
    others = {
        *pipeline.EVALUATION_SCENES,
        *pipeline.EXTENDED_EVALUATION_SCENES,
        "cc5237fd77",
        "acd95847c5",
        "f9f95681fd",
    }
    assert not others & set(order)
    assert order == [sorted(order)[i] for i in np.random.default_rng(doc["seed"]).permutation(40)]
    for scene in order:
        assert pipeline.is_evaluation_scene(scene)
        with pytest.raises(pipeline.EvaluationGuardError):
            pipeline.check_evaluation_access(scene, None, False)


# ---------------------------------------------------------------- object rules (version 2, notebook 17)

V2_CHANGES = {
    "object_rules.bring_back_score": 10.0,
    "object_rules.max_size": 0.65,
    "object_rules.same_place_dist": 0.05,
}


def test_object_rules_off_leave_config_dicts_and_hashes_unchanged_and_on_round_trip() -> None:
    base = make_config(segmenter="sam3", support=pipeline.SupportSettings(min_support=0.8))
    assert not base.object_rules.enabled and "object_rules" not in pipeline.config_to_dict(base)
    for path, value in V2_CHANGES.items():  # each rule alone turns the block on
        on = pipeline.apply_setting(base, path, value)
        d = pipeline.config_to_dict(on)
        assert d["object_rules"][path.removeprefix("object_rules.")] == value
        assert pipeline.config_from_dict(d) == on and pipeline.config_hash(on) != pipeline.config_hash(base)
        assert pipeline.detection_key(on) == pipeline.detection_key(base)
    with pytest.raises(ValueError, match="negative"):
        pipeline.apply_setting(base, "object_rules.max_size", -1.0)


def test_bringing_back_needs_greedy_fusion_and_the_support_filter() -> None:
    rules = pipeline.ObjectRuleSettings(bring_back_score=10.0)
    on = pipeline.SupportSettings(min_support=0.8)
    assert make_config(support=on, object_rules=rules).object_rules.enabled
    for kw in ({}, {"support": on, "fusion_mode": "oracle"}):  # the filter does not run: the rule would do nothing
        with pytest.raises(ValueError, match="bring_back_score needs"):
            make_config(object_rules=rules, **kw)
    others = pipeline.ObjectRuleSettings(max_size=0.65, same_place_dist=0.05)
    assert make_config(fusion_mode="oracle", object_rules=others).object_rules.enabled  # these two do not need it


def test_the_version_2_file_is_version_1_plus_the_object_rules() -> None:
    root = pipeline.FROZEN_CONFIG_DIR
    v1 = pipeline.load_frozen_config(root / "sam3.json")
    assert pipeline.config_digest(v1).startswith("d6dcbbcf") and not v1.object_rules.enabled
    clearance = pipeline.validate_frozen_file(root / "analysis" / "sam3_v2.json")
    assert dict(clearance.analysis_changes) == V2_CHANGES and clearance.config_hash == "f1cf8395"
    v2 = pipeline.load_frozen_config(root / "analysis" / "sam3_v2.json")
    assert v2.object_rules == pipeline.ObjectRuleSettings(10.0, 0.5, 0.05, 0.5, 0.65, 0.05)
    assert dataclasses.replace(v2, object_rules=pipeline.ObjectRuleSettings()) == v1


def test_apply_support_brings_back_often_seen_small_objects() -> None:
    config = make_config(support=pipeline.SupportSettings(min_support=0.8))
    config = pipeline.apply_setting(config, "object_rules.bring_back_score", 2.0)
    prepared = with_cameras(make_prepared(make_gt(), [], {}, config))
    objects = [
        fused(0, "cup", (0.5, 0.0, 0.8), frames=tuple(range(5))),  # 5 frames x 0.5 = 2.5: comes back
        fused(1, "cup", (0.0, 0.0, 0.8), frames=tuple(range(10))),  # accepted by the filter
        fused(2, "cup", (0.01, 0.0, 0.8), frames=tuple(range(6))),  # 3.6, but a second copy of 1
        fused(3, "book", (-0.5, 0.0, 0.8), frames=tuple(range(4))),  # 4 frames x 0.4 = 1.6: too low
    ]
    kept, stats, removed = pipeline.apply_support(objects, config, prepared, set())
    assert [o.id for o in kept] == [0, 1] and [o.id for o in removed] == [2, 3]
    assert {i: s["brought_back"] for i, s in stats.items()} == {0: True, 1: False, 2: False, 3: False}


def test_run_with_object_rules_records_them_and_keeps_the_failure_analysis_consistent(tmp_path: Path) -> None:
    """Things 10 to 13 are removed or not by the seed; a wrongly named object lies on every one of them."""
    gt = make_gt()
    gt["nodes"][1:] = [thing(i, "cup", (x, 0.0, 0.8)) for i, x in ((10, -1.0), (11, -0.4), (12, 0.4), (13, 1.0))]
    dets = [d for i, x in ((10, -1.0), (11, -0.4), (12, 0.4), (13, 1.0)) for d in detections_of(i, "book", (x, 0, 0.8))]
    big = np.random.default_rng(0).uniform(-0.4, 0.4, size=(4000, 3)).astype(np.float32) * [1, 0.05, 0.05]
    dets += [Detection(f, "bag", 1.0, (big + [0, 1.0, 0.8]).astype(np.float32), 40, -1, np.zeros(4, np.float32))
             for f in range(9)]  # fmt: skip
    config = make_config(support=pipeline.SupportSettings(min_support=0.8))
    config = dataclasses.replace(config, benchmark=dataclasses.replace(config.benchmark, fraction=0.5))
    rules = {"object_rules.bring_back_score": 0.8, "object_rules.max_size": 0.6, "object_rules.same_place_dist": 0.05}
    runs = {}
    for name, cfg in (("off", config), ("on", pipeline.apply_settings(config, rules))):
        prepared = with_cameras(make_prepared(gt, dets, {i: visibility_row(i) for i in range(10, 14)}, cfg))
        runs[name] = pipeline.execute(tmp_path / name, "toy", cfg, prepared, Dirs(repo=tmp_path))
    fused_off, fused_on = (json.loads((tmp_path / n / "fused_objects.json").read_text()) for n in ("off", "on"))
    assert fused_off.keys() == {"objects", "removed_by_support"} and "brought_back" not in fused_off["objects"][0]
    assert [o["label"] for o in fused_off["objects"]] == ["bag"] and len(fused_off["removed_by_support"]) == 4
    assert "object_rules" not in runs["off"]
    assert "held_back" not in json.loads((tmp_path / "off" / "removal" / "0" / "associations.json").read_text())

    assert [(o["label"], o["brought_back"]) for o in fused_on["objects"]] == [("book", True)] * 4
    assert [(o["label"], o["brought_back"]) for o in fused_on["removed_by_size"]] == [("bag", False)]
    assert fused_on["removed_by_support"] == []
    assert runs["on"]["object_rules"] == {"n_brought_back": 4, "n_removed_by_size": 1, "n_held_back": {"0": 2}}
    assert "4 brought back, 1 dropped for size; held back per seed 0: 2" in pipeline.format_summary(runs["on"])
    manifest = json.loads((tmp_path / "on" / "manifest.json").read_text())
    assert manifest["counts"]["n_fused_objects"] == 4 and manifest["counts"]["n_removed_by_size"] == 1
    seed = tmp_path / "on" / "removal" / "0"
    assoc = json.loads((seed / "associations.json").read_text())
    removed = json.loads((seed / "removed.json").read_text())["removed_ids"]
    assert (assoc["n_objects"], assoc["n_matched"], assoc["n_inserted"]) == (4, 0, 2)
    assert not {str(h["object_id"]) for h in assoc["held_back"]} & set(assoc["inserted_as"])
    assert {h["node_id"] for h in assoc["held_back"]} == {f"obj_{i}" for i in range(10, 14)} - set(removed)
    assert all(h["label"] == "book" and h["node_label"] == "cup" for h in assoc["held_back"])
    failures = json.loads((seed / "failures.json").read_text())["by_tau"]["0.25"]
    assert failures["per_removed"] == dict.fromkeys(removed, "wrong_class")


def test_run_seed_compares_classes_with_the_gt_class_map_when_holding_back(tmp_path: Path) -> None:
    """Every thing is a "paper cup", a cup by the class map: a second cup on it is inserted, a book is held back."""
    gt = make_gt()
    gt["nodes"][1:] = [n | {"label": "paper cup"} for n in gt["nodes"][1:]]
    places = [np.array(n["centroid"]) for n in gt["nodes"][1:]]
    objects = [fused(i, "cup", xyz) for i, xyz in enumerate(places)]
    objects += [fused(4 + i, "cup", xyz + [0, 0.03, 0]) for i, xyz in enumerate(places)]
    objects += [fused(8 + i, "book", xyz) for i, xyz in enumerate(places)]
    config = pipeline.apply_setting(make_config(segmenter="sam3"), "object_rules.same_place_dist", 0.05)
    config = pipeline.apply_setting(config, "benchmark.fraction", 0.5)
    prepared = dataclasses.replace(make_prepared(gt, [], {}, config), gt_class_map={"cup": "cup", "paper cup": "cup"})
    result = pipeline.run_seed(0, config, prepared, objects, tmp_path)
    assoc = json.loads((tmp_path / "associations.json").read_text())
    assert (assoc["n_matched"], assoc["n_inserted"], result["n_held_back"]) == (2, 8, 2)
    assert [(h["label"], h["node_label"]) for h in assoc["held_back"]] == [("book", "paper cup")] * 2


def test_a_thing_whose_object_was_held_back_counts_as_absorbed() -> None:
    removed, matches, prepared, objects, association, inserted_as, g_out = decomposition_case()
    matches = {**matches, "class_aware": {**matches["class_aware"], "fn": ["obj_36", "obj_38"]}}
    held = dataclasses.replace(association, unmatched=[0, 2, 3, 5], held_back=[Match(4, "obj_99", 0.01)])
    inserted_as = {i: node for i, node in inserted_as.items() if i != 4}
    dec = pipeline.recall_decomposition(removed, matches, prepared, objects, held, inserted_as, g_out, 0.25)
    assert dec["per_removed"]["obj_38"] == "association_absorbed_by_remaining"
    res = pipeline.attribute_failures(
        removed, matches, {}, set(range(30, 41)), objects, held, inserted_as, g_out, prepared.gt, 0.25
    )
    assert res["per_removed"]["obj_38"] == "absorbed_by_association"


def test_grid_memo_brings_back_the_same_objects() -> None:
    config = make_config(segmenter="sam3", support=pipeline.SupportSettings(min_support=0.35))
    config = pipeline.apply_setting(config, "object_rules.bring_back_score", 0.8)
    prepared = memo_prepared(config)
    memo = pipeline.GridMemo(prepared)
    got = memo.support(memo.fuse(config, set()), config, set())
    plain = pipeline.apply_support(pipeline.fuse(prepared.detections, config, set()), config, prepared, set())
    assert got[1] == plain[1] and any(v["brought_back"] for v in plain[1].values())
    assert [o.id for o in got[0]] == [o.id for o in plain[0]]
