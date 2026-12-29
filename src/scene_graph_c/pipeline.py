"""The pipeline on one scene, end to end, and the run directory it writes (D-3, D-26).

The masks are the oracle masks (GT instance masks of the small things) or the stored detections of a real segmenter
(``sam3``, ``gdino_sam2``; ``segdet.py``). Real masks are lifted and cleaned exactly like oracle masks; the GT instance
of a real mask (largest overlap with the rendered id map, ``Detection.instance_id``) is a DIAGNOSTIC only (FP origin,
TP purity, recall decomposition): fusion, association and relation never read it.

Stages (one scene, one config)::

    [2-3] oracle / stored masks -> lift (iPhone or mesh depth) -> clean ``compute_detections``   once per scene/config
    [4]   fusion (greedy or oracle) with the k filter                   ``fuse``                 once per scene/config
          support filter, then the largest allowed size (optional)      ``apply_support``        once per scene/config
    per seed s in config.benchmark.seeds (the removal does not change detections or fusion):
    [R]   remove a fraction of the GT things -> G'                      ``benchmark.sample_removal``
    [6]   association of objects with the remaining G' things           ``association.associate``
          same-place rule for the unmatched objects (optional)          ``association.hold_back``
    [5]   parent (anchor, on/in) of every object to insert             ``relation.predict_parents``
    [7]   insertion -> g_out, scoring, matching report, failure attribution

``run`` writes ``<outputs>/runs/<run_id>/`` (layout and field descriptions: ``docs/run_outputs.md``). The oracle masks
include ALL small things, also those that stayed in G'; the objects built from those must be associated with their
nodes, and a failure shows as a duplicate (a false positive).

Conventions
-----------
* ``run_id = <scene>_<segmenter>_<depth source>_<8 hex digits of the sha1 of the canonical config JSON>``. The same
  config always gives the same directory, which is replaced.
* A removed thing ``obj_<objectId>`` is a *false negative* at a tau when it has no class-aware true positive. Why it is
  one is ``attribute_failures``: ``not_visible`` (no depth pixel in any frame), ``lost_in_cleaning`` (visible, but no
  detection survived cleaning), ``lost_by_k`` (detections exist, no kept object), ``absorbed_by_association`` (every
  object containing it was matched to a remaining G' node, or held back by one: a duplicate), ``wrong_class`` (a
  class-agnostic TP exists), ``centroid_off`` (inserted objects exist, none within tau), ``other``.
* Seed means in ``summary.json`` are plain means of the per-seed values (undefined values, ``None``, are skipped), not
  pooled counts.
* The duplicate gate of the scorer is ``benchmark.duplicate_gate`` or, if null, the association gate ``gate``.
* Real segmenters: labels are vocabulary classes (``configs/vocabulary.json``); the GT labels of removed and remaining
  things are mapped to them (``gt_class_map``) in the scorer, the matching report and the association. The oracle
  segmenter keeps raw GT labels and no map, but its in-vocabulary recall is reported too. Frames: every frame with a
  stored npz, a COLMAP pose and a depth map; ``frames_policy_eval = pose_rule`` (it uses the mesh, D-33) drops frames
  for the depth-source analysis only and is never part of an operating point.
* Recall decomposition (every run): per removed thing the first stage where it is lost, see ``recall_decomposition``.
* Evaluation scenes (``EVALUATION_SCENES``) are blind until the operating points are frozen: ``prepare`` and ``run``
  refuse them without an ``EvaluationClearance`` (``check_evaluation_access``) before reading any input.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import itertools
import json
import platform
import shutil
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from scene_graph_c import segdet
from scene_graph_c.association import Association, EmbeddingTerm, associate, class_of, hold_back
from scene_graph_c.benchmark import DEFAULT_TAUS, anchor_verdict, assign, sample_removal, score, thing_parents
from scene_graph_c.classes import VOCABULARY_JSON, gt_class, load_gt_class_map, normalise_label
from scene_graph_c.cleaning import CleaningParams, clean_depth
from scene_graph_c.detections import (
    DEPTH_SOURCES,
    Detection,
    iphone_depth_frames,
    lift_masks,
    render_mesh_depth,
    save_detections,
)
from scene_graph_c.fusion import FusedObject, FusionParams, fuse_detections, oracle_fusion
from scene_graph_c.gt_graph import OnInParams
from scene_graph_c.insertion import insert
from scene_graph_c.oracle import oracle_detections, thing_ids_from_graph
from scene_graph_c.pose_flags import ALIGNED_KEY, flag_score, load_arkit_poses
from scene_graph_c.relation import nearest_anchor_baseline, predict_parents, scene_evidence_from_arrays
from scene_graph_c.scannetpp import DEPTH_SIZE, depth_intrinsics, frame_index, load_colmap, scene_paths
from scene_graph_c.segdet import SegDetParams
from scene_graph_c.segment import frame_file
from scene_graph_c.segment import load_detections as load_stored_frame
from scene_graph_c.support import SupportParams, bring_back, filter_by_support, split_by_size, support_ratio
from scene_graph_c.visibility import InstanceVisibility, read_csv

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from scene_graph_c.association import Match
    from scene_graph_c.relation import Parent, SceneEvidence

SEGMENTER = "oracle"
SEGMENTERS = (SEGMENTER, *segdet.SEGMENTERS)
EVALUATION_SCENES = ("0d2ee665be", "9071e139d9")  # blind until the operating points are frozen (D-5)
# The extended held-out set (notebook 11): stretch scenes whose segmentation was stored blind; guarded the same way.
EXTENDED_EVALUATION_SCENES = ("7b6477cb95", "3864514494", "5eb31827b7", "3db0a1c8f3", "27dd4da69e")
# The large held-out set (notebook 12): 40 more scenes in a fixed random order, guarded the same way.
HELD_OUT_B3_JSON = Path(__file__).resolve().parents[2] / "configs" / "held_out_b3.json"
HELD_OUT_B3_SCENES: tuple[str, ...] = tuple(json.loads(HELD_OUT_B3_JSON.read_text())["order"])
# Poses used by inference: COLMAP (frozen) or ARKit's ``aligned_pose`` at the same frames (notebook 10).
POSE_SOURCES = ("colmap", "arkit_aligned")
FROZEN_CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "frozen"
FUSION_MODES = ("greedy", "oracle")
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "benchmark.json"
LAYOUT_VERSION = 1
MIN_BOUND_PIXELS = 16  # a removed thing counts as "clearly visible" if it covers this many depth pixels in one frame
NODE_PREFIX = "obj_"
FAILURE_CATEGORIES = (
    "not_visible",
    "lost_in_cleaning",
    "lost_by_k",
    "absorbed_by_association",
    "wrong_class",
    "centroid_off",
    "other",
)
FP_ORIGINS = ("merged_instances", "extra_part_of_removed", "extra_part_of_remaining", "no_instance")
FP_SCORER_TYPES = ("duplicate", "fragment", "other")
MODES = ("class_aware", "class_agnostic")
FRAMES_POLICIES_EVAL = ("all", "pose_rule")
FRAMES_POLICIES_INFER = ("all", "pose_flag")
POSE_RULE_MAX_DEPTH_CM = 6.0  # D-33 evaluation-side rule: drop frames with depth_med_cm above this
POSE_FLAG_ROT_REF_DEG, POSE_FLAG_TRANS_REF_CM = 3.0, 10.0  # D-33 GT-free flag: max(rot / 3, trans / 10) > 1
KIND_PIPELINE, KIND_GT_REFERENCE = "pipeline", "gt_geometry_reference"
WILSON_Z = 1.96
_EPS = 1e-9


# ---------------------------------------------------------------- configuration


@dataclass(frozen=True)
class BenchmarkSettings:
    """The frozen benchmark settings (``configs/benchmark.json``); ``size_edges`` are the GT volume terciles (m^3)."""

    size_edges: tuple[float, float]
    fraction: float = 0.25
    seeds: tuple[int, ...] = (0, 1, 2)
    taus: tuple[float, ...] = DEFAULT_TAUS
    duplicate_gate: float | None = None  # None: the association gate


@dataclass(frozen=True)
class EmbeddingSettings:
    """The visual-embedding term of the association (D-9, R-5; notebook 09). Off by default (the frozen main cells).

    With it on, the association cost of a pair is ``d / g + weight * (1 - cos)`` and pairs with ``cos < min_cos`` are
    vetoed (``association.EmbeddingTerm``). A fused object's embedding is the L2-normalised mean of the stored CLIP
    crop embeddings of its kept views (``<outputs>/emb/<segmenter>/<scene>``, ``scripts/embed_crops.py``); a G' node's
    embedding is the L2-normalised mean over its ``node_views`` most visible stored frames
    (``<outputs>/emb_nodes/<scene>.npz``, ``scripts/embed_nodes.py``). Real segmenters only. When off, the
    block is left out of the config dict, so the hashes of configs without it do not change.
    """

    weight: float = 0.0
    min_cos: float = -1.0  # -1: no veto
    node_views: int = 3

    @property
    def enabled(self) -> bool:
        return self.weight != 0.0 or self.min_cos > -1.0


@dataclass(frozen=True)
class SupportSettings:
    """The support-ratio filter after greedy fusion (``support.py``): ``min_support`` 0 is off, the rest is the test.

    The ratio of an object is detected frames / frames in which it should have been visible. The depth maps are those
    of ``depth_source`` (iPhone depth for pipeline runs; the rendered mesh depth for the GT-geometry reference), with
    the inference poses (``pose_source``) and the depth intrinsics, over the frames used by inference (frames flagged by
    ``frames_policy_infer`` count neither as detected nor as expected). The k filter is ``fusion.k``. Not applied to
    the oracle fusion ceiling.
    """

    min_support: float = 0.0  # keep objects with ratio >= this; 0 = filter off (the ratios are still recorded)
    min_visible_fraction: float = 0.5
    occlusion_margin: float = 0.10
    max_range: float = 4.0
    border_px: int = 4
    sample_points: int = 64

    def params(self) -> SupportParams:
        """The visibility-test thresholds as :class:`SupportParams`."""
        return SupportParams(
            self.min_visible_fraction, self.occlusion_margin, self.max_range, self.border_px, self.sample_points
        )


@dataclass(frozen=True)
class ObjectRuleSettings:
    """Three rules on fused objects (version 2 of the pipeline, notebook 17). Each is off at 0, the default.

    1. ``bring_back_score``: an object that the support filter rejected comes back if detected frames x support ratio
       is at least this, its longest side is below ``bring_back_max_size`` and it is no second copy of an accepted
       object (``support.bring_back``). Needs greedy fusion and the support filter (``PipelineConfig`` checks it).
    2. ``max_size``: objects with a longest side of at least this are dropped before the association.
    3. ``same_place_dist``: an unmatched object is not inserted if a thing of another class that is still in G' has its
       centroid within this distance (``association.hold_back``).

    While all three are off, the block is left out of the config dict, so the hashes of configs without it do not
    change.
    """

    bring_back_score: float = 0.0  # frames
    bring_back_max_size: float = 0.5  # m
    copy_dist: float = 0.05  # m; same class within max(copy_dist, copy_size_share * smaller longest side) is a copy
    copy_size_share: float = 0.5
    max_size: float = 0.0  # m
    same_place_dist: float = 0.0  # m

    def __post_init__(self) -> None:
        if min(dataclasses.astuple(self)) < 0:
            raise ValueError(f"object_rules values must not be negative: {self}")

    @property
    def enabled(self) -> bool:
        return self.bring_back_score > 0 or self.max_size > 0 or self.same_place_dist > 0


@dataclass(frozen=True)
class PipelineConfig:
    """Everything that decides the result of a run (all of it is written to the manifest)."""

    benchmark: BenchmarkSettings
    segmenter: str = SEGMENTER
    depth_source: str = "iphone"  # "iphone" | "mesh"
    depth_offset: int = 0  # iPhone depth frame = COLMAP frame + offset (V3: 0 is best)
    cleaning: CleaningParams = field(default_factory=CleaningParams)
    fusion_mode: str = "greedy"  # "greedy" | "oracle" (the fusion ceiling)
    fusion: FusionParams = field(default_factory=FusionParams)
    gate: float = 0.25  # association gate g, metres
    synonyms: dict[str, str] = field(default_factory=dict)
    # Inference side of the D-32 rule (D-32 amendment 2026-12-14): a 5 cm plane tolerance and a 5-95 % point clip
    # absorb iPhone-depth noise; the GT keeps the class defaults (2 cm, no clip).
    relation: OnInParams = field(default_factory=lambda: OnInParams(plane_tolerance_m=0.05, object_clip_pct=5.0))
    frames_policy_eval: str = "all"  # D-33 analysis: "all" | "pose_rule" (drop frames with depth_med_cm > 6)
    frames_policy_infer: str = "all"  # D-33: "all" | "pose_flag" (FusionParams.exclude_frames = GT-free flagged frames)
    segdet: SegDetParams = field(default_factory=SegDetParams)  # real segmenters only (not in the oracle config dict)
    support: SupportSettings = field(default_factory=SupportSettings)  # greedy fusion only
    embedding: EmbeddingSettings = field(default_factory=EmbeddingSettings)  # association, real segmenters only
    # Poses for lifting and the support filter (not the GT side, which always uses COLMAP); notebook 10.
    pose_source: str = "colmap"
    object_rules: ObjectRuleSettings = field(default_factory=ObjectRuleSettings)

    def __post_init__(self) -> None:
        if self.pose_source not in POSE_SOURCES:
            raise ValueError(f"pose_source must be one of {POSE_SOURCES}, got {self.pose_source!r}")
        if self.pose_source != "colmap" and (self.frames_policy_infer != "all" or self.frames_policy_eval != "all"):
            raise ValueError(
                "the pose-based frame policies are computed for the COLMAP poses: use them with colmap only"
            )
        if self.embedding.enabled and not self.real_segmenter:
            raise ValueError("the embedding term needs stored crop embeddings: real segmenters only")
        if self.segmenter not in SEGMENTERS:
            raise ValueError(f"segmenter must be one of {SEGMENTERS}, got {self.segmenter!r}")
        if self.real_segmenter and self.fusion_mode == "oracle":
            raise ValueError("fusion_mode 'oracle' groups by GT instance id: it cannot run on real segmenter masks")
        if self.depth_source not in DEPTH_SOURCES:
            raise ValueError(f"depth_source must be one of {DEPTH_SOURCES}, got {self.depth_source!r}")
        if self.fusion_mode not in FUSION_MODES:
            raise ValueError(f"fusion_mode must be one of {FUSION_MODES}, got {self.fusion_mode!r}")
        if self.object_rules.bring_back_score > 0 and (self.fusion_mode != "greedy" or self.support.min_support <= 0):
            raise ValueError("object_rules.bring_back_score needs greedy fusion and support.min_support > 0")
        if self.frames_policy_eval not in FRAMES_POLICIES_EVAL:
            raise ValueError(
                f"frames_policy_eval must be one of {FRAMES_POLICIES_EVAL}, got {self.frames_policy_eval!r}"
            )
        if self.frames_policy_infer not in FRAMES_POLICIES_INFER:
            raise ValueError(
                f"frames_policy_infer must be one of {FRAMES_POLICIES_INFER}, got {self.frames_policy_infer!r}"
            )

    @property
    def real_segmenter(self) -> bool:
        """True for ``sam3`` / ``gdino_sam2`` (stored detections), False for the oracle masks."""
        return self.segmenter != SEGMENTER

    @property
    def score_gate(self) -> float:
        """The gate the scorer uses to call a false positive a duplicate."""
        dup = self.benchmark.duplicate_gate
        return self.gate if dup is None else dup

    @property
    def kind(self) -> str:
        """``pipeline`` (iPhone depth) or ``gt_geometry_reference``: mesh depth lifts through the GT mesh itself."""
        return KIND_PIPELINE if self.depth_source == "iphone" else KIND_GT_REFERENCE


def config_to_dict(config: PipelineConfig) -> dict:
    """The config as plain JSON-compatible data (tuples become lists).

    ``fusion.exclude_frames`` (if ``FusionParams`` has it) is computed at run time from ``frames_policy_infer`` and is
    not part of the config. ``segdet`` is left out for the oracle segmenter (it has no effect there), so the run ids of
    oracle runs do not change; ``embedding`` and ``object_rules`` are left out while they are off, for the same reason.
    Every other field is always in the dict, defaults included, so a frozen config states every value and a later
    change of a default cannot silently change what a frozen file means.
    """
    d = json.loads(json.dumps(dataclasses.asdict(config), default=_json_default))
    d["fusion"].pop("exclude_frames", None)
    if not config.real_segmenter:
        d.pop("segdet", None)
    if not config.embedding.enabled:
        d.pop("embedding", None)  # off: configs without the block keep their hashes (EmbeddingSettings)
    if config.pose_source == "colmap":
        d.pop("pose_source", None)  # the default: configs without the field keep their hashes
    if not config.object_rules.enabled:
        d.pop("object_rules", None)  # off: configs without the block keep their hashes (ObjectRuleSettings)
    return d


def _json_default(o: Any) -> Any:
    if isinstance(o, set | frozenset):
        return sorted(o)
    raise TypeError(f"not JSON serialisable: {type(o)}")


def _fusion_fields(d: dict) -> dict[str, Any]:
    """The fusion dict of a config file; ``exclude_frames`` is computed at run time and may not come from a file."""
    if "exclude_frames" in d:
        raise ValueError(
            "fusion.exclude_frames is set at run time from frames_policy_infer; a config file may not set it"
        )
    return dict(d)


def _segdet_fields(d: dict) -> dict[str, Any]:
    """The segdet dict of a config file; without ``class_merges`` it predates the field and means no merge."""
    out: dict[str, Any] = dict(d)
    out.setdefault("class_merges", ())
    return out


def config_from_dict(d: dict) -> PipelineConfig:
    """Inverse of :func:`config_to_dict`."""
    b = d["benchmark"]
    benchmark = BenchmarkSettings(
        size_edges=(float(b["size_edges"][0]), float(b["size_edges"][1])),
        fraction=float(b["fraction"]),
        seeds=tuple(int(s) for s in b["seeds"]),
        taus=tuple(float(t) for t in b["taus"]),
        duplicate_gate=b.get("duplicate_gate"),
    )
    return PipelineConfig(
        benchmark=benchmark,
        segmenter=d["segmenter"],
        depth_source=d["depth_source"],
        depth_offset=int(d["depth_offset"]),
        cleaning=CleaningParams(**d["cleaning"]),
        fusion_mode=d["fusion_mode"],
        fusion=FusionParams(**_fusion_fields(d["fusion"])),
        gate=float(d["gate"]),
        synonyms=dict(d["synonyms"]),
        relation=OnInParams(**d["relation"]),
        frames_policy_eval=d.get("frames_policy_eval", "all"),
        frames_policy_infer=d.get("frames_policy_infer", "all"),
        segdet=SegDetParams(**_segdet_fields(d["segdet"])) if "segdet" in d else SegDetParams(),
        support=SupportSettings(**d["support"]) if "support" in d else SupportSettings(),
        embedding=EmbeddingSettings(**d["embedding"]) if "embedding" in d else EmbeddingSettings(),
        pose_source=d.get("pose_source", "colmap"),
        object_rules=ObjectRuleSettings(**d["object_rules"]) if "object_rules" in d else ObjectRuleSettings(),
    )


def load_config(path: str | Path = DEFAULT_CONFIG_PATH, **overrides: Any) -> PipelineConfig:
    """Config with the benchmark settings of ``path`` (``configs/benchmark.json``) and the defaults elsewhere.

    ``overrides`` replace top-level fields of :class:`PipelineConfig` (``gate=0.4``, ``fusion=FusionParams(k=3)``...).
    """
    raw = json.loads(Path(path).read_text())
    benchmark = BenchmarkSettings(
        size_edges=(float(raw["size_edges"][0]), float(raw["size_edges"][1])),
        fraction=float(raw["fraction"]),
        seeds=tuple(int(s) for s in raw["seeds"]),
        taus=tuple(float(t) for t in raw["taus"]),
        duplicate_gate=raw.get("duplicate_gate"),
    )
    return dataclasses.replace(PipelineConfig(benchmark=benchmark), **overrides)


GRID_GROUPS = ("fusion", "cleaning", "relation", "benchmark", "segdet", "support", "embedding", "object_rules")


def apply_setting(config: PipelineConfig, path: str, value: Any) -> PipelineConfig:
    """``config`` with one field replaced: ``"gate"`` is a top-level field, ``"fusion.k"`` a field of a sub-config.

    Sub-configs are ``fusion``, ``cleaning``, ``relation``, ``benchmark``, ``segdet`` (``"segdet.min_score"``),
    ``support`` (``"support.min_support"``), ``embedding`` (``"embedding.min_cos"``) and ``object_rules``
    (``"object_rules.max_size"``).
    Unknown names raise ``ValueError``.
    """
    group, _, name = path.rpartition(".")
    target = config
    if group:
        if group not in GRID_GROUPS:
            raise ValueError(f"unknown config group {group!r} in {path!r}; groups: {GRID_GROUPS}")
        target = getattr(config, group)
    if name not in {f.name for f in dataclasses.fields(target)}:
        raise ValueError(f"unknown config field {path!r}")
    if group == "benchmark" and isinstance(value, list):
        value = tuple(value)
    replaced = dataclasses.replace(target, **{name: value})
    return dataclasses.replace(config, **{group: replaced}) if group else replaced


def apply_settings(config: PipelineConfig, settings: dict[str, Any]) -> PipelineConfig:
    """:func:`apply_setting` for every ``{path: value}`` of ``settings``, in order."""
    for path, value in settings.items():
        config = apply_setting(config, path, value)
    return config


def grid_settings(axes: dict[str, list]) -> list[dict[str, Any]]:
    """All combinations of the axes (``{path: [values]}``) in listed order: the last axis changes fastest."""
    if not axes or any(not values for values in axes.values()):
        raise ValueError("a grid needs at least one axis and every axis at least one value")
    return [dict(zip(axes, combo, strict=True)) for combo in itertools.product(*axes.values())]


def config_hash(config: PipelineConfig) -> str:
    """First 8 hex digits of the sha1 of the canonical (sorted-key) config JSON (the run id; see ``config_digest``)."""
    return config_digest(config)[:8]


def config_digest(config: PipelineConfig) -> str:
    """The full sha1 of the canonical (sorted-key) config JSON; the evaluation guard compares this, not the run hash."""
    return hashlib.sha1(json.dumps(config_to_dict(config), sort_keys=True).encode()).hexdigest()


def make_run_id(scene: str, config: PipelineConfig) -> str:
    """``<scene>_<segmenter>_<depth source>_<config hash>``."""
    return f"{scene}_{config.segmenter}_{config.depth_source}_{config_hash(config)}"


def detection_key(config: PipelineConfig) -> str:
    """Canonical JSON of the config fields that decide the detections (not fusion, association or the benchmark)."""
    d = config_to_dict(config)
    keys = ("segmenter", "depth_source", "depth_offset", "cleaning", "frames_policy_eval")
    if config.real_segmenter:
        keys = (*keys, "segdet")  # the oracle key is unchanged
    if "pose_source" in d:
        keys = (*keys, "pose_source")  # only when not the default, so existing keys are unchanged
    return json.dumps({k: d[k] for k in keys}, sort_keys=True)


# ---------------------------------------------------------------- evaluation guard


class EvaluationGuardError(RuntimeError):
    """A run on an evaluation scene was requested without a frozen config and the evaluation flag."""


@dataclass(frozen=True)
class EvaluationClearance:
    """Permission to run on an evaluation scene: the frozen config file (under ``configs/frozen/``), its sha1, and
    the hash of the pipeline config it freezes. Every run under the clearance must have exactly that config."""

    frozen_config: Path
    sha1: str
    config_hash: str = ""
    config_digest: str = ""  # full sha1 of the config; compared by ``_require_clearance`` when set
    analysis_changes: tuple[tuple[str, Any], ...] = ()  # a declared analysis variant (D-6): its changes to the base


def is_evaluation_scene(scene: str) -> bool:
    """True if ``scene`` names a held-out scene: ``EVALUATION_SCENES``, ``EXTENDED_EVALUATION_SCENES`` or
    ``HELD_OUT_B3_SCENES`` (case-insensitive, also inside a longer string or path)."""
    low = str(scene).strip().lower()
    return any(e in low for e in (*EVALUATION_SCENES, *EXTENDED_EVALUATION_SCENES, *HELD_OUT_B3_SCENES))


def check_evaluation_access(
    scene: str, frozen_config: str | Path | None, evaluation_run: bool, frozen_dir: Path | None = None
) -> EvaluationClearance | None:
    """None for a development scene; for an evaluation scene the clearance, or ``EvaluationGuardError``.

    Needs ``evaluation_run`` and an existing file ``frozen_config`` inside ``frozen_dir`` (default
    ``configs/frozen/``; a relative path is tried against the repository root first). The file is JSON with a
    ``"config"`` entry in the :func:`config_to_dict` form; the clearance carries that config's hash, and
    ``prepare`` / ``execute`` / ``run`` refuse any other config under it. The file must also carry
    ``"vocabulary_sha1"``, the sha1 of ``configs/vocabulary.json`` it was frozen with: the GT class map (synonyms and
    merges on the GT side) is read from that file and is not part of the config hash, so a changed vocabulary is
    refused here. Nothing but these two files is read, so the check runs before any input of the scene is touched.
    """
    if not is_evaluation_scene(scene):
        return None
    root = (frozen_dir if frozen_dir is not None else FROZEN_CONFIG_DIR).resolve()
    problems = []
    if not evaluation_run:
        problems.append("--evaluation-run is not given")
    path = None
    if frozen_config is None:
        problems.append("--frozen-config is not given")
    else:
        path = resolve_frozen_path(frozen_config, root)
        if path is None:
            problems.append(f"frozen config {str(frozen_config)!r} does not exist")
        elif not path.is_relative_to(root):
            problems.append(f"frozen config {str(path)!r} is not under {root}")
    if problems or path is None:
        raise EvaluationGuardError(
            f"refusing to run on the evaluation scene {scene!r} (blind until the operating points are frozen): "
            + "; ".join(problems)
        )
    return validate_frozen_file(path, root)


def resolve_frozen_path(frozen_config: str | Path, root: Path | None = None) -> Path | None:
    """The existing file a ``--frozen-config`` value names (relative: repository root first, then the cwd), or None."""
    root = (root if root is not None else FROZEN_CONFIG_DIR).resolve()
    given = Path(frozen_config)
    candidates = [given] if given.is_absolute() else [root.parents[1] / given, given]
    return next((c.resolve() for c in candidates if c.is_file()), None)


# what an analysis variant may change (D-6; the embedding term: notebook 09; the object rules: notebook 17)
ANALYSIS_CHANGES = (
    "depth_source", "frames_policy_eval", "segmenter", "embedding.weight", "embedding.min_cos", "pose_source",
    "object_rules.bring_back_score", "object_rules.max_size", "object_rules.same_place_dist",
)  # fmt: skip
# The frozen operating points (files directly in configs/frozen/) with their sha1 at the freeze (D-6, e19da6f).
# Nothing else in configs/frozen/ is an operating point; analysis variants live in configs/frozen/analysis/.
OPERATING_POINTS: dict[str, str | None] = {
    "sam3.json": "5f55b72ba5c28110070946f6b3bfbd4a6b3c0e59",
    "gdino_sam2.json": "7e61aa41a246133f94950245a39320834a40acbd",
}


def _read_json(path: Path, what: str) -> dict:
    try:
        doc = json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        raise EvaluationGuardError(f"{what} {str(path)!r} cannot be read as JSON: {err}") from err
    if not isinstance(doc, dict):
        raise EvaluationGuardError(f"{what} {str(path)!r} is not a JSON object")
    return doc


def _checked_config(path: Path, doc: dict, what: str) -> PipelineConfig:
    """The config of a frozen file; its stored dict must be exactly the canonical dict of that config."""
    try:
        config = load_frozen_config(path)
    except (ValueError, KeyError, TypeError) as err:
        raise EvaluationGuardError(f"{what} {str(path)!r} is not a valid frozen config: {err}") from err
    if config_to_dict(config) != doc["config"]:
        raise EvaluationGuardError(
            f"{what} {str(path)!r}: its config holds fields or values that the canonical config does not (a field"
            " that is dropped from the hash, or a value of another type)"
        )
    return config


def _operating_point(path: Path, root: Path) -> bool:
    """True if ``path`` is one of ``OPERATING_POINTS`` (directly in ``root``; the pinned sha1 if one is set)."""
    if path.parent != root or path.name not in OPERATING_POINTS:
        return False
    pinned = OPERATING_POINTS[path.name]
    if pinned is not None and hashlib.sha1(path.read_bytes()).hexdigest() != pinned:
        raise EvaluationGuardError(f"operating point {str(path)!r} is not the file frozen at {pinned[:12]}")
    return True


def validate_frozen_file(path: Path, root: Path | None = None) -> EvaluationClearance:
    """The clearance of a frozen-config file under ``root`` (default ``configs/frozen/``), or ``EvaluationGuardError``.

    Only two kinds of file are admitted (D-6):

    * an operating point: a file named in ``OPERATING_POINTS``, directly in ``root``, with its pinned sha1;
    * a declared analysis variant in ``root/analysis/``: ``"analysis_variant": true``, ``"base"`` (an operating point,
      path relative to the repository root), ``"base_sha1"`` equal to that file's sha1 now, and non-empty
      ``"changes"`` of the fields in ``ANALYSIS_CHANGES`` only (``segmenter`` only to the oracle) that change the
      config; its stored config must be exactly the base config with these changes.

    Each file needs the current vocabulary sha1, and its stored config dict must be the canonical dict of the config
    it loads to (no field the hash drops). The clearance carries the full config digest. Development scenes use this
    too when a run is given a frozen file.
    """
    root = (root if root is not None else FROZEN_CONFIG_DIR).resolve()
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise EvaluationGuardError(f"frozen config {str(path)!r} is not under {root}")
    if not path.is_file():
        raise EvaluationGuardError(f"frozen config {str(path)!r} does not exist")
    doc = _read_json(path, "frozen config")
    if not isinstance(doc.get("config"), dict):
        raise EvaluationGuardError(f'frozen config {str(path)!r} is not a valid frozen config: no "config" object')
    want = doc.get("vocabulary_sha1")
    have = hashlib.sha1(VOCABULARY_JSON.read_bytes()).hexdigest()
    if want != have:
        raise EvaluationGuardError(
            f"frozen config {str(path)!r} was frozen with vocabulary sha1 {want!r}, but configs/vocabulary.json is"
            f" {have!r}"
        )
    changes: tuple[tuple[str, Any], ...] = ()
    if _operating_point(path, root):
        if "analysis_variant" in doc:
            raise EvaluationGuardError(f'operating point {str(path)!r} may not carry "analysis_variant"')
        frozen = _checked_config(path, doc, "frozen config")
    elif path.parent == root / "analysis" and doc.get("analysis_variant") is True:
        frozen = _checked_config(path, doc, "analysis variant")
        changes = _check_analysis_variant(path, doc, frozen, root)
    else:
        raise EvaluationGuardError(
            f"frozen config {str(path)!r} is neither an operating point ({sorted(OPERATING_POINTS)} in {root}) nor a"
            ' declared analysis variant ("analysis_variant": true, in analysis/)'
        )
    return EvaluationClearance(
        path, hashlib.sha1(path.read_bytes()).hexdigest(), config_hash(frozen), config_digest(frozen), changes
    )


def _check_analysis_variant(path: Path, doc: dict, frozen: PipelineConfig, root: Path) -> tuple[tuple[str, Any], ...]:
    """The declared changes of an analysis variant after checking it against its base (see ``validate_frozen_file``)."""
    bad = f"analysis variant {str(path)!r}"
    base_rel, base_sha1, changes = doc.get("base"), doc.get("base_sha1"), doc.get("changes")
    if not isinstance(base_rel, str) or not isinstance(base_sha1, str) or not isinstance(changes, dict) or not changes:
        raise EvaluationGuardError(f'{bad} needs "base", "base_sha1" and non-empty "changes"')
    base = (root.parents[1] / base_rel).resolve()
    if not base.is_file() or not _operating_point(base, root):
        raise EvaluationGuardError(
            f"{bad}: base {base_rel!r} is not one of the operating points {sorted(OPERATING_POINTS)}"
        )
    if hashlib.sha1(base.read_bytes()).hexdigest() != base_sha1:
        raise EvaluationGuardError(f"{bad}: base {base_rel!r} changed since the variant was declared")
    unknown = sorted(set(changes) - set(ANALYSIS_CHANGES))
    if unknown:
        raise EvaluationGuardError(f"{bad} changes {unknown}; an analysis variant may change only {ANALYSIS_CHANGES}")
    if "segmenter" in changes and changes["segmenter"] != SEGMENTER:
        raise EvaluationGuardError(f"{bad}: the segmenter may only change to {SEGMENTER!r}")
    base_config = _checked_config(base, _read_json(base, "base"), "base")
    try:
        expected = apply_settings(base_config, changes)
    except (ValueError, TypeError) as err:
        raise EvaluationGuardError(f"{bad}: the changes do not apply to the base: {err}") from err
    if config_digest(expected) == config_digest(base_config):
        raise EvaluationGuardError(f"{bad}: the declared changes do not change the base config")
    if config_to_dict(expected) != config_to_dict(frozen):
        raise EvaluationGuardError(f"{bad}: its config is not the base config with exactly the declared changes")
    return tuple(sorted(changes.items()))


def make_analysis_variant(base: Path, changes: dict[str, Any], purpose: str, declared_in: str) -> dict:
    """The JSON document of an analysis variant of the frozen file ``base`` (see ``validate_frozen_file``)."""
    base = Path(base).resolve()
    config = apply_settings(load_frozen_config(base), changes)
    return {
        "analysis_variant": True,
        "base": str(base.relative_to(FROZEN_CONFIG_DIR.resolve().parents[1])),
        "base_sha1": hashlib.sha1(base.read_bytes()).hexdigest(),
        "changes": changes,
        "purpose": purpose,
        "declared_in": declared_in,
        "vocabulary_sha1": hashlib.sha1(VOCABULARY_JSON.read_bytes()).hexdigest(),
        "config": config_to_dict(config),
    }


def load_frozen_config(path: str | Path) -> PipelineConfig:
    """The pipeline config stored under ``"config"`` in a frozen-config JSON file."""
    doc = json.loads(Path(path).read_text())
    if not isinstance(doc, dict) or not isinstance(doc.get("config"), dict):
        raise ValueError('a frozen config needs a "config" object (config_to_dict form)')
    return config_from_dict(doc["config"])


def _require_clearance(scene: str, clearance: EvaluationClearance | None, config: PipelineConfig | None = None) -> None:
    """``prepare``, ``execute`` and ``run`` call this first: an evaluation scene needs a clearance
    (``check_evaluation_access``), and ``config`` must be exactly the frozen one."""
    if not is_evaluation_scene(scene):
        return
    if clearance is None:
        raise EvaluationGuardError(
            f"refusing to run on the evaluation scene {scene!r}: pass the clearance of check_evaluation_access "
            "(frozen config under configs/frozen/ and the evaluation flag)"
        )
    if config is not None and (
        config_hash(config) != clearance.config_hash
        or (clearance.config_digest and config_digest(config) != clearance.config_digest)
    ):
        raise EvaluationGuardError(
            f"refusing to run on the evaluation scene {scene!r}: the config (hash {config_hash(config)}) is not the "
            f"frozen one in {clearance.frozen_config} (hash {clearance.config_hash})"
        )


# ---------------------------------------------------------------- inputs


@dataclass(frozen=True)
class Dirs:
    """Where things are. Defaults are the paths inside the container (docker/run.sh)."""

    data: Path = Path("/data")  # holds data/<scene>/...
    outputs: Path = Path("/outputs")
    repo: Path = Path("/repo")

    @property
    def gt_graphs(self) -> Path:
        return self.outputs / "gt_graphs"

    @property
    def visibility(self) -> Path:
        return self.outputs / "visibility"

    @property
    def seg(self) -> Path:
        """Stored 2D detections: ``<seg>/<segmenter>/<scene>/frame_<index:06d>.npz`` and ``manifest.json``."""
        return self.outputs / "seg"

    @property
    def runs(self) -> Path:
        return self.outputs / "runs"

    @property
    def pose_quality(self) -> Path:
        """Per-frame pose quality against the mesh (evaluation side, D-33): ``<scene>.csv`` with ``depth_med_cm``."""
        return self.outputs / "pose_quality"

    @property
    def emb(self) -> Path:
        """CLIP crop embeddings of the stored detections: ``<emb>/<segmenter>/<scene>/frame_<index:06d>.npz``."""
        return self.outputs / "emb"

    @property
    def emb_nodes(self) -> Path:
        """CLIP embeddings of the GT thing nodes: ``<emb_nodes>/<scene>.npz`` (``scripts/embed_nodes.py``)."""
        return self.outputs / "emb_nodes"

    @property
    def pose_flags(self) -> Path:
        """GT-free per-frame pose flag (inference side, D-33): ``<scene>.csv`` with ``rot_deg``, ``trans_cm``."""
        return self.outputs / "pose_flags"


@dataclass
class MeshData:
    """The annotated mesh of a scene, loaded once: geometry for mesh depth and arrays for the relation evidence."""

    vertices: np.ndarray
    faces: np.ndarray
    vertex_ids: np.ndarray
    normals: np.ndarray
    seg_indices: np.ndarray
    groups: list[dict]


@dataclass
class Prepared:
    """Everything that is computed once per scene and detection config (inputs, mesh, detections) and its timings."""

    scene: str
    gt: dict
    visibility: dict[int, InstanceVisibility]
    detections: list[Detection]
    key: str  # ``detection_key`` of the config that produced the detections
    seconds: dict[str, float]
    input_files: dict[str, Path]
    stats: dict[str, Any]
    mesh: MeshData | None = None
    used_frames: frozenset[int] = frozenset()  # frames that were lifted (pose, depth, not dropped by the eval rule)
    # 2D masks per used frame that carry a GT thing instance (diagnostic ids; oracle: the things in the id map)
    mask_instances: dict[int, frozenset[int]] = field(default_factory=dict)
    gt_class_map: dict[str, str] | None = None  # applied to GT labels by the scorer / association (real segmenters)
    in_vocab_labels: frozenset[str] = frozenset()  # normalised GT labels of the vocabulary (all runs; empty: not set)
    segmentation: dict[str, Any] = field(default_factory=dict)  # real segmenters: manifest block (counts, files)
    evaluation: EvaluationClearance | None = None
    # for the support filter, of the used frames: depth maps (``depth_source``), inference poses (``pose_source``), K
    depth_maps: dict[int, np.ndarray] = field(default_factory=dict)
    poses: dict[int, np.ndarray] = field(default_factory=dict)
    K_depth: np.ndarray | None = None

    def evidence_for(self, g_prime: dict) -> SceneEvidence | None:
        """Mesh evidence for the relation rule, built for the things remaining in ``g_prime`` (None without a mesh)."""
        if self.mesh is None:
            return None
        m = self.mesh
        return scene_evidence_from_arrays(m.vertices, m.normals, m.seg_indices, m.groups, g_prime)


class Stopwatch:
    """Accumulates wall-clock seconds per named stage."""

    def __init__(self) -> None:
        self.seconds: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Generator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.seconds[name] = self.seconds.get(name, 0.0) + time.perf_counter() - start


def load_mesh(scene: str, dirs: Dirs) -> MeshData:
    """Load the annotated mesh of ``scene`` (needs open3d)."""
    from scene_graph_c.gt_graph import vertex_normals
    from scene_graph_c.render import load_scene_mesh

    paths = scene_paths(dirs.data / "data", scene)
    vertices, faces, vertex_ids, _labels = load_scene_mesh(paths.mesh, paths.segments, paths.segments_anno)
    seg = np.asarray(json.loads(paths.segments.read_text())["segIndices"], dtype=np.int64)
    groups = json.loads(paths.segments_anno.read_text())["segGroups"]
    return MeshData(vertices, faces, vertex_ids, vertex_normals(vertices, faces), seg, groups)


# ---------------------------------------------------------------- frame policy (D-33)


def _read_frame_csv(path: Path, columns: tuple[str, ...], what: str) -> dict[int, list[float]]:
    """{frame: [values of ``columns``]} of a per-frame CSV; a blank cell is NaN. Raises if the file is missing."""
    if not path.exists():
        raise FileNotFoundError(f"{what} needed by the frame policy is missing: {path}")
    out: dict[int, list[float]] = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            out[int(row["frame"])] = [float(row[c]) if row[c].strip() else float("nan") for c in columns]
    return out


def pose_rule_dropped_frames(path: Path, max_depth_cm: float = POSE_RULE_MAX_DEPTH_CM) -> set[int]:
    """Frames the evaluation-side rule drops: ``depth_med_cm`` above ``max_depth_cm`` (NaN is kept, not judged)."""
    rows = _read_frame_csv(path, ("depth_med_cm",), "pose-quality CSV")
    return {frame for frame, (depth_cm,) in rows.items() if depth_cm > max_depth_cm}


def pose_flagged_frames(path: Path) -> set[int]:
    """Frames the GT-free flag marks: ``max(rot_deg / 3, trans_cm / 10) > 1`` (NaN is not flagged)."""
    rows = _read_frame_csv(path, ("rot_deg", "trans_cm"), "pose-flag CSV")
    frames = sorted(rows)
    values = np.array([rows[f] for f in frames], dtype=float).reshape(len(frames), 2)
    score = flag_score(values[:, 0], values[:, 1], POSE_FLAG_ROT_REF_DEG, POSE_FLAG_TRANS_REF_CM)
    return {f for f, sc in zip(frames, score, strict=True) if sc > 1.0}


def with_exclude_frames(fusion: FusionParams, frames: set[int]) -> FusionParams:
    """``fusion`` with ``exclude_frames`` set; fails loudly if this ``FusionParams`` has no such field."""
    if "exclude_frames" not in {f.name for f in dataclasses.fields(fusion)}:
        raise RuntimeError("FusionParams has no exclude_frames field, so frames_policy_infer cannot be applied")
    return dataclasses.replace(fusion, **{"exclude_frames": frozenset(frames)})


def excluded_frames_for_inference(scene: str, config: PipelineConfig, dirs: Dirs) -> tuple[set[int], dict[str, Path]]:
    """(flagged frames of the scene, input files read) for ``frames_policy_infer``; ``(set(), {})`` for ``"all"``."""
    if config.frames_policy_infer == "all":
        return set(), {}
    path = dirs.pose_flags / f"{scene}.csv"
    flagged = pose_flagged_frames(path)
    return flagged, {"pose_flags_csv": path}


def _depth_maps(
    frames: list[int], config: PipelineConfig, paths, K: np.ndarray, poses: dict[int, np.ndarray], mesh: MeshData | None
) -> dict[int, np.ndarray]:
    """{frame: depth in metres} of the configured source; frames without a depth map are left out."""
    if config.depth_source == "iphone":
        return iphone_depth_frames(paths.depth, frames, config.depth_offset)
    from scene_graph_c.render import build_render_scene, face_instance_ids

    if mesh is None:
        raise ValueError("depth_source 'mesh' needs the mesh")
    scene_mesh = build_render_scene(mesh.vertices, mesh.faces, face_instance_ids(mesh.faces, mesh.vertex_ids))
    return {f: render_mesh_depth(scene_mesh, K, poses[f]) for f in frames}


def compute_detections(
    frames: list[int],
    id_maps: np.ndarray,
    thing_ids: dict[int, str],
    depth_by_frame: dict[int, np.ndarray],
    K: np.ndarray,
    poses: dict[int, np.ndarray],
    config: PipelineConfig,
    rgb_size: tuple[int, int],
) -> list[Detection]:
    """Oracle detections of all frames that have a pose and a depth map (cleaning of ``config.cleaning``)."""
    out: list[Detection] = []
    for f, ids in zip(frames, id_maps, strict=True):
        if f in poses and f in depth_by_frame:
            out += oracle_detections(f, ids, thing_ids, depth_by_frame[f], K, poses[f], rgb_size, config.cleaning)
    return out


def oracle_mask_instances(
    frames: list[int], id_maps: np.ndarray, thing_ids: dict[int, str]
) -> dict[int, frozenset[int]]:
    """{frame: GT thing instances that have an oracle mask in it} (the 2D masks of the oracle segmenter)."""
    return {
        f: frozenset(int(i) for i in np.unique(ids[ids >= 0]) if int(i) in thing_ids)
        for f, ids in zip(frames, id_maps, strict=True)
    }


def compute_stored_detections(
    frames: list[int],
    seg_dir: Path,
    id_by_frame: dict[int, np.ndarray],
    thing_ids: dict[int, str],
    depth_by_frame: dict[int, np.ndarray],
    K: np.ndarray,
    poses: dict[int, np.ndarray],
    config: PipelineConfig,
    watch: Stopwatch,
) -> tuple[list[Detection], dict[int, frozenset[int]], dict[str, Any]]:
    """Detections of a real segmenter: stored frames -> ``segdet.convert_frame`` -> the oracle lifting and cleaning.

    Each lifted detection carries the GT instance of its mask (``segdet.diagnostic_instances``, -1 without an id map)
    in ``instance_id``: diagnostics only. Returns ``(detections, {frame: instances with a 2D mask}, stats)``; the
    stats hold the summed ``segdet.FrameCounts``, the lifted detections per class and the frames without an id map.
    """
    out: list[Detection] = []
    mask_instances: dict[int, frozenset[int]] = {}
    totals = dict.fromkeys(segdet.COUNT_KEYS, 0)
    no_id_map = 0
    for f in frames:
        with watch.stage("segdet_load_convert"):
            path = frame_file(seg_dir, f)
            file_scores = segdet.read_scores(path)
            n_stored = len(file_scores)
            stored = load_stored_frame(path, min_score=config.segdet.min_score)
            raw, counts = segdet.convert_frame(stored, config.segdet, n_stored)
            # source_index into the frame file (load_stored_frame keeps scores >= min_score, in file order)
            in_file = np.flatnonzero(file_scores >= config.segdet.min_score)
            raw = [dataclasses.replace(m, source_index=int(in_file[m.source_index])) for m in raw]
            if f in id_by_frame:
                diag = segdet.diagnostic_instances(raw, id_by_frame[f], thing_ids)
            else:
                diag, no_id_map = [-1] * len(raw), no_id_map + 1
            raw = [dataclasses.replace(m, instance_id=i) for m, i in zip(raw, diag, strict=True)]
        for k, v in counts.as_dict().items():
            totals[k] += v
        mask_instances[f] = frozenset(i for i in diag if i >= 0)
        with watch.stage("lift"):
            out += lift_masks(f, raw, clean_depth(depth_by_frame[f], config.cleaning), K, poses[f], config.cleaning)
    per_class: dict[str, int] = {}
    for d in out:
        per_class[d.label] = per_class.get(d.label, 0) + 1
    stats = {
        "counts_total": totals,
        "n_masks_per_frame_mean": totals["n_masks"] / len(frames) if frames else None,
        "n_lifted_per_frame_mean": len(out) / len(frames) if frames else None,
        "lifted_per_class": dict(sorted(per_class.items())),
        "n_frames_without_id_map": no_id_map,
    }
    return out, mask_instances, stats


def prepare(
    scene: str,
    config: PipelineConfig,
    dirs: Dirs = Dirs(),
    mesh: MeshData | None = None,
    clearance: EvaluationClearance | None = None,
    allow_incomplete_seg: bool = False,
) -> Prepared:
    """Load the scene, the mesh and the GT graph, and compute the detections (the stages shared by all seeds).

    ``mesh`` reuses an already loaded mesh (a grid prepares several detection configs of one scene). With
    ``frames_policy_eval == "pose_rule"`` the frames dropped by the D-33 evaluation rule get no detections; they are
    listed in ``stats``. A missing pose-quality CSV raises ``FileNotFoundError``. For a real segmenter the frames are
    those with a stored npz, a pose and a depth map; an incomplete segmentation (``manifest.complete`` false) raises
    ``ValueError`` unless ``allow_incomplete_seg``. An evaluation scene needs the ``clearance`` (see the module doc).
    """
    _require_clearance(scene, clearance, config)
    watch = Stopwatch()
    real = config.real_segmenter
    paths = scene_paths(dirs.data / "data", scene)
    gt_file = dirs.gt_graphs / f"{scene}.json"
    ids_file = dirs.visibility / f"{scene}_ids_depthres.npz"
    vis_file = dirs.visibility / f"{scene}_visibility.csv"
    seg_dir = segdet.seg_frame_dir(dirs.seg, config.segmenter, scene)
    seg_manifest: dict = {}
    with watch.stage("load_inputs"):
        gt = json.loads(gt_file.read_text())
        cam, poses_by_name = load_colmap(paths.colmap)
        poses = {frame_index(n): T for n, T in poses_by_name.items()}
        n_colmap_poses = len(poses)
        if config.pose_source == "arkit_aligned":  # the same (COLMAP) frames, ARKit's aligned_pose (notebook 10)
            arkit = load_arkit_poses(paths.root / "iphone" / "pose_intrinsic_imu.json", key=ALIGNED_KEY)
            poses = {f: arkit[f] for f in poses if f in arkit}
        K = depth_intrinsics(cam.K, (cam.width, cam.height), DEPTH_SIZE)
        with np.load(ids_file) as z:
            frames, id_maps = [int(f) for f in z["frames"]], z["ids"]
        visibility = {v.object_id: v for v in read_csv(vis_file)}
        dropped_eval: set[int] = set()
        if config.frames_policy_eval == "pose_rule":
            quality_file = dirs.pose_quality / f"{scene}.csv"
            dropped_eval = pose_rule_dropped_frames(quality_file) & set(frames)
        if real:
            seg_manifest = segdet.read_seg_manifest(seg_dir)
            if not seg_manifest.get("complete") and not allow_incomplete_seg:
                on_disk = seg_manifest.get("frames_on_disk")
                raise ValueError(
                    f"segmentation {config.segmenter}/{scene} is not complete "
                    f"({len(on_disk) if isinstance(on_disk, list) else on_disk} of "
                    f"{len(seg_manifest.get('frames', []))} frames); "
                    "wait for it or pass allow_incomplete_seg / --allow-incomplete-seg"
                )
    with watch.stage("load_mesh"):
        mesh = mesh or load_mesh(scene, dirs)
    thing_ids = thing_ids_from_graph(gt)
    detection_stats: dict[str, Any] = {}
    with watch.stage("depth_and_detections"):
        if real:
            frames_kept = [f for f in segdet.stored_frames(seg_dir) if f not in dropped_eval]
            depth = _depth_maps([f for f in frames_kept if f in poses], config, paths, K, poses, mesh)
            frames_lift = [f for f in frames_kept if f in poses and f in depth]
            id_by_frame = dict(zip(frames, id_maps, strict=True))
            detections, mask_instances, detection_stats = compute_stored_detections(
                frames_lift, seg_dir, id_by_frame, thing_ids, depth, K, poses, config, watch
            )
        else:
            kept = [i for i, f in enumerate(frames) if f not in dropped_eval]
            frames_kept, id_maps = [frames[i] for i in kept], id_maps[kept]
            depth = _depth_maps(frames_kept, config, paths, K, poses, mesh)
            detections = compute_detections(
                frames_kept, id_maps, thing_ids, depth, K, poses, config, (cam.width, cam.height)
            )
            mask_instances = {}
    used = [f for f in frames_kept if f in poses and f in depth]
    if not real:
        used_set = set(used)
        in_used = [i for i, f in enumerate(frames_kept) if f in used_set]
        mask_instances = oracle_mask_instances([frames_kept[i] for i in in_used], id_maps[in_used], thing_ids)
    files = {
        "gt_graph": gt_file,
        "oracle_id_maps": ids_file,
        "visibility_csv": vis_file,
        "colmap_cameras": paths.colmap / "cameras.txt",
        "colmap_images": paths.colmap / "images.txt",
        "mesh": paths.mesh,
        "segments": paths.segments,
        "segments_anno": paths.segments_anno,
    }
    if config.depth_source == "iphone":
        files["depth_bin"] = paths.depth
    if config.pose_source == "arkit_aligned":
        files["arkit_poses"] = paths.root / "iphone" / "pose_intrinsic_imu.json"
    if config.frames_policy_eval == "pose_rule":
        files["pose_quality_csv"] = quality_file
    if real:
        files["seg_manifest"] = seg_dir / "manifest.json"
        files["vocabulary"] = VOCABULARY_JSON
    stats = {
        "n_frames_in_id_maps": len(frames),
        "pose_source": config.pose_source,
        "n_colmap_poses": n_colmap_poses,
        "n_poses_used_source": len(poses),
        "n_frames_used": len(used),
        "n_frames_skipped": len(frames_kept) - len(used),
        "frames_policy_eval": config.frames_policy_eval,
        "n_frames_dropped_eval": len(dropped_eval),
        "frames_dropped_eval": sorted(dropped_eval),
        "frame_first": min(used) if used else None,
        "frame_last": max(used) if used else None,
        "n_detections": len(detections),
        "n_detected_instances": len({d.instance_id for d in detections}),
    }
    if real:
        stats["n_frames_stored"] = len(frames_kept)
        stats["n_detected_instances"] = len({d.instance_id for d in detections if d.instance_id >= 0})
    _classes, class_map = load_gt_class_map()
    segmentation = {}
    if real:
        segmentation = {
            "segmenter": config.segmenter,
            "dir": str(seg_dir),
            "complete": bool(seg_manifest.get("complete")),
            "n_frames_manifest": len(seg_manifest.get("frames", [])),
            "revision": seg_manifest.get("revision"),
            "model": seg_manifest.get("model"),
            "containment": {
                "keep": config.segdet.containment_keep,
                "frac": config.segdet.containment_frac,
            },
            **detection_stats,
        }
    return Prepared(
        scene, gt, visibility, detections, detection_key(config), watch.seconds, files, stats, mesh, frozenset(used),
        mask_instances, class_map if real else None, frozenset(class_map), segmentation, clearance,
        {f: depth[f] for f in used}, {f: poses[f] for f in used}, K,
    )  # fmt: skip


# ---------------------------------------------------------------- fusion records


def fuse(
    detections: list[Detection], config: PipelineConfig, exclude_frames: set[int] | None = None
) -> list[FusedObject]:
    """Fusion of the configured kind (``greedy`` or the ``oracle`` ceiling) with the k filter of ``config.fusion``.

    ``exclude_frames`` (the frames flagged by ``frames_policy_infer``) are left out of both kinds: they are also passed
    to the greedy fusion as ``FusionParams.exclude_frames``, and filtered here so that the oracle ceiling obeys them.
    """
    exclude = exclude_frames or set()
    kept = [d for d in detections if d.frame not in exclude]
    if config.fusion_mode == "oracle":
        return oracle_fusion(kept, k=config.fusion.k, keep_voxel=config.fusion.keep_voxel)
    fusion = with_exclude_frames(config.fusion, exclude) if config.frames_policy_infer != "all" else config.fusion
    return fuse_detections(kept, fusion)


def apply_support(
    objects: list[FusedObject],
    config: PipelineConfig,
    prepared: Prepared,
    exclude_frames: set[int] | frozenset[int],
    entry_of: Callable[[FusedObject, list[int]], tuple[float, int, int]] | None = None,
) -> tuple[list[FusedObject], dict[int, dict[str, Any]], list[FusedObject]]:
    """Support ratio of every greedy-fusion object and the filter (``config.support``); the oracle ceiling is skipped.

    Returns ``(kept objects, {object id: {ratio, n_detected, n_expected}}, removed objects)``. Expected frames are the
    used frames (pose and depth map) minus the ``exclude_frames`` of ``frames_policy_infer``. ``min_support`` 0 keeps
    everything (the ratios are still computed); the k filter of ``fusion.k`` is applied together. Without depth maps
    (a hand-made ``Prepared``) nothing is computed. Object ids are not renumbered. ``entry_of(object, frames)``
    replaces the call of ``support_ratio`` (the grid memo uses it to compute every object once).

    With ``object_rules.bring_back_score`` on, some rejected objects are kept after all (``support.bring_back``), and
    every stats entry gets ``brought_back``. The kept objects stay in input order.
    """
    if config.fusion_mode != "greedy" or not objects or prepared.K_depth is None:
        return objects, {}, []
    frames = sorted(set(prepared.depth_maps) - set(exclude_frames))
    params = config.support.params()
    entries = {
        o.id: entry_of(o, frames)
        if entry_of is not None
        else support_ratio(o, frames, prepared.poses, prepared.K_depth, prepared.depth_maps, params)
        for o in objects
    }
    stats = {i: {"ratio": r, "n_detected": nd, "n_expected": ne} for i, (r, nd, ne) in entries.items()}
    if config.support.min_support <= 0.0:
        return objects, stats, []
    kept = filter_by_support(objects, entries, config.support.min_support, config.fusion.k)
    kept_ids = {o.id for o in kept}
    rules = config.object_rules
    if rules.bring_back_score > 0:
        rejected = [o for o in objects if o.id not in kept_ids]
        back = bring_back(
            kept, rejected, entries,
            rules.bring_back_score, rules.bring_back_max_size, rules.copy_dist, rules.copy_size_share,
        )  # fmt: skip
        back_ids = {o.id for o in back}
        kept_ids |= back_ids
        kept = [o for o in objects if o.id in kept_ids]
        for i, entry in stats.items():
            entry["brought_back"] = i in back_ids
    return kept, stats, [o for o in objects if o.id not in kept_ids]


def support_summary(stats: dict[int, dict[str, Any]], n_removed: int, config: PipelineConfig) -> dict | None:
    """Distribution of the support ratios before the filter (None when no ratios were computed)."""
    if not stats:
        return None
    ratios = np.array([v["ratio"] for v in stats.values()], dtype=float)
    q = np.quantile(ratios, [0.1, 0.25, 0.5, 0.75, 0.9])
    return {
        "min_support": config.support.min_support,
        "n_objects_before": len(stats),
        "n_removed": n_removed,
        "ratio_mean": float(ratios.mean()),
        "ratio_quantiles": {f"p{int(p * 100)}": float(x) for p, x in zip((0.1, 0.25, 0.5, 0.75, 0.9), q, strict=True)},
        "n_expected_median": float(np.median([v["n_expected"] for v in stats.values()])),
    }


# ---------------------------------------------------------------- grid memoisation


class GridMemo:
    """Memoises the pure, expensive steps between the grid cells of ONE ``Prepared`` (one detection config).

    * Fusion (greedy only): the k filter is the last step of ``fuse_detections`` (``fusion._finish_tracks``: tracks with
      ``>= k`` distinct frames, numbered 0, 1, ... in creation order), so the fusion runs once with ``k = 1`` per
      (fusion parameters except ``k``, excluded frames) and ``k`` is applied afterwards: keep the objects with
      ``len(frames) >= k`` in the same order and renumber them 0, 1, ... . The oracle ceiling is not memoised (cheap).
    * Support ratio: depends on the object (points, frames), the used frames, the depth maps and the support
      thresholds, not on ``k`` or ``min_support``; it is computed once per base object and thresholds, lazily (only
      for objects that survive some cell's k). ``min_support`` and ``k`` are applied per cell by ``apply_support``.

    Everything after that (association, relation, insertion, scoring) runs per cell. The result of a cell equals
    that of a plain run (tests: ``test_grid_memo_*``; the equivalence rests on the k filter being last in fusion, which
    ``test_grid_memo_fuse_equals_plain_fuse`` re-checks on every code change).
    """

    def __init__(self, prepared: Prepared) -> None:
        self.prepared = prepared
        self._fused: dict[tuple, list[FusedObject]] = {}  # (fusion key) -> objects of the k = 1 fusion
        self._support: dict[tuple, tuple[float, int, int]] = {}
        self.n_fusions = 0  # fusion runs actually executed
        self.n_support_calls = 0  # support_ratio calls actually executed

    @staticmethod
    def fusion_key(config: PipelineConfig, exclude_frames: set[int] | frozenset[int]) -> tuple:
        """Everything that decides the k = 1 fusion: the fusion parameters except ``k`` and the excluded frames."""
        params = dataclasses.replace(config.fusion, k=1, exclude_frames=frozenset())
        return (params, frozenset(exclude_frames))

    def fuse(self, config: PipelineConfig, exclude_frames: set[int] | frozenset[int]) -> list[FusedObject]:
        """Same result as ``fuse(prepared.detections, config, exclude_frames)``; the fusion itself runs once per key."""
        if config.fusion_mode != "greedy":
            return fuse(self.prepared.detections, config, set(exclude_frames))
        key = self.fusion_key(config, exclude_frames)
        if key not in self._fused:
            base = dataclasses.replace(config, fusion=dataclasses.replace(config.fusion, k=1))
            self._fused[key] = fuse(self.prepared.detections, base, set(exclude_frames))
            self.n_fusions += 1
        survivors = (o for o in self._fused[key] if len(o.frames) >= config.fusion.k)
        return [dataclasses.replace(o, id=new_id) for new_id, o in enumerate(survivors)]  # shares the points arrays

    def support(
        self, objects: list[FusedObject], config: PipelineConfig, exclude_frames: set[int] | frozenset[int]
    ) -> tuple[list[FusedObject], dict[int, dict[str, Any]], list[FusedObject]]:
        """Same result as ``apply_support`` for objects returned by :meth:`fuse`; each ratio is computed once."""
        p = self.prepared
        fkey = self.fusion_key(config, exclude_frames)
        params = config.support.params()

        def entry_of(o: FusedObject, frames: list[int]) -> tuple[float, int, int]:
            # the points array is shared with the base object of the k = 1 fusion, which the memo keeps alive
            key = (fkey, id(o.points), params)  # the frames follow from fkey (excluded frames) and prepared
            if key not in self._support:
                assert p.K_depth is not None
                self._support[key] = support_ratio(o, frames, p.poses, p.K_depth, p.depth_maps, params)
                self.n_support_calls += 1
            return self._support[key]

        return apply_support(objects, config, p, exclude_frames, entry_of)


def fusion_stats(objects: list[FusedObject]) -> dict:
    """How well fusion kept GT things apart (oracle masks only): objects per thing, and objects of several things."""
    per_instance: dict[int, int] = {}
    for obj in objects:
        for inst in obj.instance_ids:
            per_instance[inst] = per_instance.get(inst, 0) + 1
    return {
        "n_objects": len(objects),
        "n_single_instance": sum(len(o.instance_ids) == 1 for o in objects),
        "n_multi_instance": sum(len(o.instance_ids) > 1 for o in objects),
        "n_instances": len(per_instance),
        "mean_objects_per_instance": float(np.mean(list(per_instance.values()))) if per_instance else None,
    }


def fused_object_record(obj: FusedObject, support: dict[str, Any] | None = None) -> dict:
    """JSON record of a fused object (points are in ``fused_points.npz``); ``support`` adds the support-ratio entry."""
    rec = {
        "id": obj.id,
        "label": obj.label,
        "centroid": [float(x) for x in obj.centroid],
        "bbox_min": [float(x) for x in obj.bbox[0]],
        "bbox_max": [float(x) for x in obj.bbox[1]],
        "n_points": int(len(obj.points)),
        "n_detections": int(obj.n_detections),
        "frames": [int(f) for f in obj.frames],
        "score": float(obj.score),
        "instance_ids": [int(i) for i in obj.instance_ids],
        "label_votes": {k: int(v) for k, v in obj.label_votes.items()},
    }
    if support is not None:
        rec |= {
            "support_ratio": float(support["ratio"]),
            "n_frames_detected": int(support["n_detected"]),
            "n_frames_expected": int(support["n_expected"]),
        }
        if "brought_back" in support:
            rec["brought_back"] = support["brought_back"]
    return rec


def save_fused_points(path: Path, objects: list[FusedObject]) -> None:
    """npz with ``points`` (N, 3) float32 of all objects, ``offsets`` (n + 1,) and ``object_id`` (n,)."""
    sizes = [len(o.points) for o in objects]
    points = np.concatenate([o.points for o in objects]) if objects else np.zeros((0, 3), np.float32)
    np.savez_compressed(
        path,
        points=points.astype(np.float32),
        offsets=np.concatenate([[0], np.cumsum(sizes)]).astype(np.int64),
        object_id=np.array([o.id for o in objects], dtype=np.int64),
    )


# ---------------------------------------------------------------- matching report


def _thing_nodes(graph: dict) -> list[dict]:
    return sorted((n for n in graph["nodes"] if n["level"] == "thing"), key=lambda n: n["id"])


def match_report(
    gt: dict,
    removed_ids: list[str],
    g_prime: dict,
    g_out: dict,
    tau: float,
    class_aware: bool,
    gate_g: float,
    label_map: dict[str, str] | None = None,
    gt_class_map: dict[str, str] | None = None,
) -> dict:
    """The matching behind ``benchmark.score`` for one tau and mode, with ids (conventions: benchmark.py docstring).

    Returns ``{"tp": [{removed_id, pred_id, distance}], "fp": [{pred_id, type, of}], "fn": [removed_id]}``. ``type`` is
    ``duplicate`` (``of`` = the nearest same-class remaining G' node within ``gate_g``), ``fragment`` (``of`` = the
    matched removed thing it duplicates within tau) or ``other`` (``of`` = null). The decision order is the scorer's.
    """
    gt_nodes = {n["id"]: n for n in gt["nodes"]}
    removed = [gt_nodes[i] for i in sorted(set(removed_ids))]
    prime_ids = {n["id"] for n in g_prime["nodes"]}
    inserted = [n for n in _thing_nodes(g_out) if n["id"] not in prime_ids]
    remaining = _thing_nodes(g_prime)
    rc = np.array([n["centroid"] for n in removed], dtype=float).reshape(-1, 3)
    ic = np.array([n["centroid"] for n in inserted], dtype=float).reshape(-1, 3)
    dist = np.linalg.norm(rc[:, None, :] - ic[None, :, :], axis=2)
    gt_cls = [gt_class(n["label"], gt_class_map) for n in removed]
    pred_cls = [class_of(n["label"], label_map) for n in inserted]
    rem_cls = [gt_class(n["label"], gt_class_map) for n in remaining]
    same = np.array([[g == p for p in pred_cls] for g in gt_cls], dtype=bool).reshape(len(removed), len(inserted))
    allowed = (dist <= tau + _EPS) & (same if class_aware else True)
    pairs = assign(dist, allowed)
    matched_gt = {i for i, _ in pairs}
    matched_pred = {j for _, j in pairs}
    remaining_xyz = np.array([n["centroid"] for n in remaining], dtype=float).reshape(-1, 3)
    fps = []
    for j, node in enumerate(inserted):
        if j in matched_pred:
            continue
        d_rem = np.linalg.norm(remaining_xyz - ic[j], axis=1)
        dups = [
            (d, remaining[k]["id"]) for k, d in enumerate(d_rem) if rem_cls[k] == pred_cls[j] and d <= gate_g + _EPS
        ]
        frags = [
            (dist[i, j], removed[i]["id"]) for i in matched_gt if gt_cls[i] == pred_cls[j] and dist[i, j] <= tau + _EPS
        ]
        if dups:
            fps.append({"pred_id": node["id"], "type": "duplicate", "of": min(dups)[1]})
        elif frags:
            fps.append({"pred_id": node["id"], "type": "fragment", "of": min(frags)[1]})
        else:
            fps.append({"pred_id": node["id"], "type": "other", "of": None})
    return {
        "tp": [
            {"removed_id": removed[i]["id"], "pred_id": inserted[j]["id"], "distance": float(dist[i, j])}
            for i, j in pairs
        ],
        "fp": fps,
        "fn": [removed[i]["id"] for i in range(len(removed)) if i not in matched_gt],
    }


def matches_by_tau(
    gt: dict,
    removed: list[str],
    g_prime: dict,
    g_out: dict,
    config: PipelineConfig,
    gt_class_map: dict[str, str] | None = None,
) -> dict:
    """``match_report`` for every tau and both modes: ``{tau: {"class_aware": R, "class_agnostic": R}}``."""
    return {
        f"{tau:g}": {
            mode: match_report(
                gt, removed, g_prime, g_out, tau, aware, config.score_gate, config.synonyms, gt_class_map
            )
            for mode, aware in (("class_aware", True), ("class_agnostic", False))
        }
        for tau in config.benchmark.taus
    }


def check_matches_against_score(matches: dict, scored: dict) -> None:
    """Raise if the matching report and ``benchmark.score`` disagree on a count (guards the re-implementation)."""
    for tau, modes in matches.items():
        for mode, rep in modes.items():
            s = scored["by_tau"][tau][mode]
            got = (len(rep["tp"]), len(rep["fp"]), len(rep["fn"]))
            fp_types = {t: sum(f["type"] == t for f in rep["fp"]) for t in ("duplicate", "fragment", "other")}
            if got != (s["tp"], s["fp"], s["fn"]) or fp_types != s["fp_breakdown"]:
                raise RuntimeError(f"match report and score disagree at tau={tau} {mode}: {got} {fp_types} vs {s}")


# ---------------------------------------------------------------- failure attribution


def attribute_failures(
    removed: list[str],
    matches_tau: dict,
    visibility: dict[int, InstanceVisibility],
    detected_instances: set[int],
    objects: list[FusedObject],
    association: Association,
    inserted_as: dict[int, str],
    g_out: dict,
    gt: dict,
    tau: float,
) -> dict:
    """Why each removed thing is not a class-aware TP at ``tau``: ``{"counts": {...}, "per_removed": {id: category}}``.

    ``per_removed`` is ``"tp"`` for the true positives and one of ``FAILURE_CATEGORIES`` otherwise; the checks run in
    the order of the tuple (module docstring). ``inserted_as`` maps the index of an inserted object to its node id.
    ``fp_origin`` classifies the class-aware false positives with :func:`fp_origin`.
    """
    by_instance: dict[int, list[int]] = {}
    for idx, obj in enumerate(objects):
        for inst in obj.instance_ids:
            by_instance.setdefault(inst, []).append(idx)
    not_inserted = association.not_inserted
    agnostic_tp = {t["removed_id"] for t in matches_tau["class_agnostic"]["tp"]}
    aware_fn = set(matches_tau["class_aware"]["fn"])
    centroid = {n["id"]: np.asarray(n["centroid"], dtype=float) for n in g_out["nodes"] if n["level"] == "thing"}
    gt_centroid = {n["id"]: np.asarray(n["centroid"], dtype=float) for n in gt["nodes"] if n["level"] == "thing"}

    def category(rid: str) -> str:
        inst = int(rid.removeprefix(NODE_PREFIX))
        vis = visibility.get(inst)
        if vis is not None and vis.n_frames_depth == 0:
            return "not_visible"
        if inst not in detected_instances:
            return "lost_in_cleaning"
        containing = by_instance.get(inst, [])
        if not containing:
            return "lost_by_k"
        free = [i for i in containing if i not in not_inserted]
        if not free:
            return "absorbed_by_association"
        if rid in agnostic_tp:
            return "wrong_class"
        if min(float(np.linalg.norm(centroid[inserted_as[i]] - gt_centroid[rid])) for i in free) > tau + _EPS:
            return "centroid_off"
        return "other"

    per_removed = {rid: (category(rid) if rid in aware_fn else "tp") for rid in sorted(removed)}
    counts = {c: sum(v == c for v in per_removed.values()) for c in FAILURE_CATEGORIES}
    removed_instances = {int(r.removeprefix(NODE_PREFIX)) for r in removed}
    object_of = {node: idx for idx, node in inserted_as.items()}
    per_pred = {
        f["pred_id"]: fp_origin(objects[object_of[f["pred_id"]]], removed_instances)
        for f in matches_tau["class_aware"]["fp"]
    }
    origin_counts = {c: sum(v == c for v in per_pred.values()) for c in FP_ORIGINS}
    return {
        "counts": counts,
        "per_removed": per_removed,
        "fp_origin": {"counts": origin_counts, "per_pred": per_pred},
    }


def fp_origin(obj: FusedObject, removed_instances: set[int]) -> str:
    """Where a false-positive object comes from, by the GT instances of its masks (oracle masks only).

    ``merged_instances``: masks of several GT things were fused into it; ``extra_part_of_removed``: one removed thing,
    but not matched (a second object, or one too far off); ``extra_part_of_remaining``: one remaining thing (the
    object that was associated with its node is not a false positive, so this is a further piece); ``no_instance``.
    """
    if not obj.instance_ids:
        return "no_instance"
    if len(obj.instance_ids) > 1:
        return "merged_instances"
    return "extra_part_of_removed" if obj.instance_ids[0] in removed_instances else "extra_part_of_remaining"


def tp_purity(matches: dict, objects: list[FusedObject], inserted_as: dict[int, str]) -> dict:
    """Per tau and mode: true positives whose object holds masks of exactly one GT instance (oracle masks only).

    ``{tau: {mode: {"n_tp": int, "n_pure": int}}}``. A TP of an object that merged masks of several GT things is
    right by luck of the centroid, not by detection quality; this counts how often that happens.
    """
    object_of = {node: idx for idx, node in inserted_as.items()}
    out: dict = {}
    for tau, modes in matches.items():
        out[tau] = {}
        for mode, rep in modes.items():
            pure = [len(objects[object_of[t["pred_id"]]].instance_ids) == 1 for t in rep["tp"]]
            out[tau][mode] = {"n_tp": len(pure), "n_pure": sum(pure)}
    return out


def wilson_interval(successes: int, n: int, z: float = WILSON_Z) -> list[float] | None:
    """Wilson score interval ``[low, high]`` of ``successes / n`` (95 % for the default z); None if n = 0."""
    if n <= 0:
        return None
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * float(np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def recall_bound(
    removed: list[str], visibility: dict[int, InstanceVisibility], detected: set[int], kept: set[int]
) -> dict:
    """Upper bounds on recall: how many removed things pass each necessary condition (count and share of removed).

    ``visible_frame``: seen in >= 1 full-resolution frame; ``visible_depth_px``: >= 1 depth pixel in some frame;
    ``visible_16px``: >= 16 depth pixels in some frame; ``has_detection``: >= 1 detection survived cleaning;
    ``in_kept_object``: contained in a fused object that passed the k filter. All from the visibility CSV and the run.
    """
    ids = [int(r.removeprefix(NODE_PREFIX)) for r in removed]
    vis = [visibility.get(i) for i in ids]
    checks = {
        "visible_frame": [v is not None and v.n_frames >= 1 for v in vis],
        "visible_depth_px": [v is not None and v.n_frames_depth >= 1 for v in vis],
        "visible_16px": [v is not None and v.max_area_depth >= MIN_BOUND_PIXELS for v in vis],
        "has_detection": [i in detected for i in ids],
        "in_kept_object": [i in kept for i in ids],
    }
    n = len(ids)
    return {"n_removed": n, **{k: {"n": sum(v), "share": sum(v) / n if n else None} for k, v in checks.items()}}


# ---------------------------------------------------------------- recall decomposition

DECOMPOSITION_STAGES = (
    "never_segmented",
    "lost_in_lifting",
    "fusion_filtered_by_k_support",
    "fusion_all_views_rejected",
    "fusion_merged_into_other_instance",
    "association_absorbed_by_remaining",
    "association_wrong_class",
    "association_centroid_off",
    "association_other",
    "matched",
)
DECOMPOSITION_GROUPS = {
    "a_never_segmented": ("never_segmented",),
    "b_lost_in_lifting": ("lost_in_lifting",),
    "c_lost_in_fusion": (
        "fusion_filtered_by_k_support",
        "fusion_all_views_rejected",
        "fusion_merged_into_other_instance",
    ),
    "d_lost_in_association": (
        "association_absorbed_by_remaining",
        "association_wrong_class",
        "association_centroid_off",
        "association_other",
    ),
    "e_matched": ("matched",),
}
TOUCH_GAP_M = 0.03  # GT boxes of two things closer than this "touch" (the touching same-class merge)


def _aabb(node: dict) -> tuple[np.ndarray, np.ndarray] | None:
    box = node.get("bbox_3d")
    if not box:
        return None
    c, size = np.asarray(box["center"], dtype=float), np.asarray(box["size"], dtype=float)
    return c - size / 2, c + size / 2


def aabb_gap(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> float:
    """Euclidean distance between two axis-aligned boxes (0 if they touch or overlap)."""
    d = np.maximum(0.0, np.maximum(b[0] - a[1], a[0] - b[1]))
    return float(np.linalg.norm(d))


def touching_same_class_objects(
    objects: list[FusedObject], gt: dict, gt_class_map: dict[str, str] | None = None, gap: float = TOUCH_GAP_M
) -> dict[int, list[tuple[int, int]]]:
    """{object id: [(instance a, instance b)]} of the objects that hold two GT things of the same class whose GT boxes
    are closer than ``gap`` (the named failure "touching same-class merge"). Diagnostics from the GT; classes are the
    normalised labels, mapped by ``gt_class_map`` if given."""
    nodes = {
        int(n["id"].removeprefix(NODE_PREFIX)): n
        for n in gt["nodes"]
        if n["level"] == "thing" and n["id"].startswith(NODE_PREFIX)
    }
    out: dict[int, list[tuple[int, int]]] = {}
    for obj in objects:
        ids = [i for i in obj.instance_ids if i in nodes]
        pairs = []
        for k, a in enumerate(ids):
            for b in ids[k + 1 :]:
                box_a, box_b = _aabb(nodes[a]), _aabb(nodes[b])
                same = gt_class(nodes[a]["label"], gt_class_map) == gt_class(nodes[b]["label"], gt_class_map)
                if same and box_a is not None and box_b is not None and aabb_gap(box_a, box_b) < gap:
                    pairs.append((a, b))
        if pairs:
            out[obj.id] = pairs
    return out


def recall_decomposition(
    removed: list[str],
    matches_tau: dict,
    prepared: Prepared,
    objects: list[FusedObject],
    association: Association,
    inserted_as: dict[int, str],
    g_out: dict,
    tau: float,
) -> dict:
    """The first stage where each removed thing is lost at ``tau`` (class-aware), the core table of the project.

    Stages, in order (``DECOMPOSITION_STAGES``; groups a to e in ``DECOMPOSITION_GROUPS``). The GT instance of a mask,
    detection or fused view is the diagnostic instance id, used here only:

    * ``never_segmented`` (a): no 2D mask (after min_score and NMS; oracle: not visible) with this instance in any used
      frame (frames excluded by ``frames_policy_infer`` do not count);
    * ``lost_in_lifting`` (b): masks exist, but no lifted detection survived cleaning;
    * (c) detections exist, but no kept fused object holds the instance: ``fusion_filtered_by_k_support`` (no kept
      object has a view of it: its track failed the k / support filter or was dropped for its size),
      ``fusion_all_views_rejected`` (it is in a kept object only as rejected views),
      ``fusion_merged_into_other_instance`` (it is in kept objects, but another instance dominates each of them;
      dominance is the number of lifted detections of an instance in the frames of the object, ties to the lower id);
    * (d) a kept object is dominated by it, but the scorer has no TP: ``association_absorbed_by_remaining`` (every such
      object was matched to a remaining G' node or held back by one), ``association_wrong_class`` (a class-agnostic
      TP exists), ``association_centroid_off`` (inserted, but no inserted such object within tau),
      ``association_other``;
    * ``matched`` (e): a class-aware TP (checked first).

    Also: ``anchor_wrong_given_tp`` (TPs whose anchor is wrong, type-agnostic and type-aware), the named category
    ``touching_same_class_merge`` (objects holding several GT things of one class whose GT boxes are closer than 3 cm,
    and the removed things in them with their stage), ``counts`` over all removed things and ``counts_in_vocab`` over
    the in-vocabulary ones.
    """
    gt = prepared.gt
    det_count: dict[tuple[int, int], int] = {}  # (instance, frame) -> lifted detections
    n_det: dict[int, int] = {}  # instance -> lifted detections
    for d in prepared.detections:
        if d.instance_id >= 0:
            det_count[(d.instance_id, d.frame)] = det_count.get((d.instance_id, d.frame), 0) + 1
            n_det[d.instance_id] = n_det.get(d.instance_id, 0) + 1
    masked = set().union(*prepared.mask_instances.values()) if prepared.mask_instances else set()
    dominant = {
        idx: min(obj.instance_ids, key=lambda j, o=obj: (-sum(det_count.get((j, f), 0) for f in o.frames), j))
        for idx, obj in enumerate(objects)
        if obj.instance_ids
    }
    rejected_in = {r.instance_id for obj in objects for r in getattr(obj, "rejected", ()) if r.instance_id >= 0}
    containing: dict[int, list[int]] = {}
    for idx, obj in enumerate(objects):
        for inst in obj.instance_ids:
            containing.setdefault(inst, []).append(idx)
    not_inserted = association.not_inserted
    tp = {t["removed_id"]: t["pred_id"] for t in matches_tau["class_aware"]["tp"]}
    agnostic_tp = {t["removed_id"] for t in matches_tau["class_agnostic"]["tp"]}
    centroid = {n["id"]: np.asarray(n["centroid"], dtype=float) for n in g_out["nodes"] if n["level"] == "thing"}
    gt_nodes = {n["id"]: n for n in gt["nodes"] if n["level"] == "thing"}

    def stage(rid: str) -> str:
        inst = int(rid.removeprefix(NODE_PREFIX))
        if rid in tp:
            return "matched"
        if inst not in masked:
            return "never_segmented"
        if n_det.get(inst, 0) == 0:
            return "lost_in_lifting"
        holders = containing.get(inst, [])
        if not holders:
            return "fusion_all_views_rejected" if inst in rejected_in else "fusion_filtered_by_k_support"
        held = [i for i in holders if dominant[i] == inst]
        if not held:
            return "fusion_merged_into_other_instance"
        free = [i for i in held if i not in not_inserted]
        if not free:
            return "association_absorbed_by_remaining"
        if rid in agnostic_tp:
            return "association_wrong_class"
        d = min(float(np.linalg.norm(centroid[inserted_as[i]] - np.asarray(gt_nodes[rid]["centroid"]))) for i in free)
        return "association_centroid_off" if d > tau + _EPS else "association_other"

    per_removed = {rid: stage(rid) for rid in sorted(removed)}
    vocab = prepared.in_vocab_labels
    in_vocab = {rid: (not vocab) or normalise_label(gt_nodes[rid]["label"]) in vocab for rid in per_removed}
    counts = {c: sum(v == c for v in per_removed.values()) for c in DECOMPOSITION_STAGES}
    counts_vocab = {c: sum(v == c and in_vocab[r] for r, v in per_removed.items()) for c in DECOMPOSITION_STAGES}
    gt_par, out_par = thing_parents(gt), thing_parents(g_out)
    verdicts = [anchor_verdict(gt_par.get(r, set()), out_par.get(p, set())) for r, p in sorted(tp.items())]
    touching = touching_same_class_objects(objects, gt, prepared.gt_class_map)
    in_touching = {i for pairs in touching.values() for pair in pairs for i in pair}
    touched_removed = {r: v for r, v in per_removed.items() if int(r.removeprefix(NODE_PREFIX)) in in_touching}
    return {
        "counts": counts,
        "counts_in_vocab": counts_vocab,
        "n_removed_in_vocab": sum(in_vocab.values()),
        "per_removed": per_removed,
        "anchor_wrong_given_tp": {
            "n_tp": len(verdicts),
            "type_agnostic": sum(not a for a, _ in verdicts),
            "type_aware": sum(not w for _, w in verdicts),
        },
        "touching_same_class_merge": {
            "n_objects": len(touching),
            "objects": {str(k): [list(p) for p in v] for k, v in sorted(touching.items())},
            "n_removed_in_them": len(touched_removed),
            "removed_stage": touched_removed,
        },
    }


# ---------------------------------------------------------------- one seed


def run_seed(
    seed: int,
    config: PipelineConfig,
    prepared: Prepared,
    objects: list[FusedObject],
    out_dir: Path,
    embeddings: ObjectEmbeddings | None = None,
) -> dict:
    """Removal, association, relation, insertion and scoring for one seed; writes ``out_dir`` and returns the results.

    ``embeddings`` (with ``config.embedding`` on) turns on the embedding term of the association.

    The result holds ``score``, ``score_baseline``, ``failures`` (by tau), ``recall_bound`` and ``seconds`` (per stage).
    """
    watch = Stopwatch()
    gt, b = prepared.gt, config.benchmark
    with watch.stage("removal"):
        g_prime, removed = sample_removal(gt, b.fraction, seed)
    with watch.stage("association"):
        term = (
            None
            if embeddings is None
            else EmbeddingTerm(embeddings.objects, embeddings.nodes, config.embedding.weight, config.embedding.min_cos)
        )
        assoc = associate(objects, g_prime, config.gate, config.synonyms, prepared.gt_class_map, embedding=term)
        same_place = config.object_rules.same_place_dist
        if same_place > 0:
            assoc = hold_back(assoc, objects, g_prime, same_place, config.synonyms, prepared.gt_class_map)
        rest = [objects[i] for i in assoc.unmatched]
    with watch.stage("relation"):
        evidence = prepared.evidence_for(g_prime)
        parents = predict_parents(rest, g_prime, evidence, config.relation)
        baseline = nearest_anchor_baseline(rest, g_prime)
    with watch.stage("insertion"):
        g_out = insert(g_prime, rest, parents, assoc.matches, objects)
        g_out_baseline = insert(g_prime, rest, baseline, assoc.matches, objects)
    inserted_as = _inserted_ids(g_prime, g_out, assoc)
    with watch.stage("scoring"):
        args = {
            "size_edges": b.size_edges,
            "taus": b.taus,
            "gate_g": config.score_gate,
            "label_map": config.synonyms,
            "gt_class_map": prepared.gt_class_map,
            "in_vocab_labels": prepared.in_vocab_labels or None,
        }
        scored = score(gt, removed, g_prime, g_out, **args)
        scored_baseline = score(gt, removed, g_prime, g_out_baseline, **args)
        matches = matches_by_tau(gt, removed, g_prime, g_out, config, prepared.gt_class_map)
        check_matches_against_score(matches, scored)
        detected = {d.instance_id for d in prepared.detections if d.instance_id >= 0}
        kept = {i for o in objects for i in o.instance_ids}
        failures = {
            tau: attribute_failures(
                removed, matches[tau], prepared.visibility, detected, objects, assoc, inserted_as, g_out, gt, float(tau)
            )
            for tau in matches
        }
        for tau in failures:
            failures[tau]["recall_decomposition"] = recall_decomposition(
                removed, matches[tau], prepared, objects, assoc, inserted_as, g_out, float(tau)
            )
        bound = recall_bound(removed, prepared.visibility, detected, kept)
        purity = tp_purity(matches, objects, inserted_as)
    with watch.stage("write"):
        _write_seed(
            out_dir, config, g_prime, removed, g_out, g_out_baseline, objects, assoc, inserted_as, parents, baseline
        )
        write_json(out_dir / "matches.json", matches)
        write_json(out_dir / "score.json", scored)
        write_json(out_dir / "score_baseline.json", scored_baseline)
        write_json(out_dir / "failures.json", {"by_tau": failures, "recall_bound": bound, "tp_purity": purity})
    return {
        "score": scored,
        "score_baseline": scored_baseline,
        "failures": failures,
        "recall_bound": bound,
        "tp_purity": purity,
        "n_held_back": len(assoc.held_back or ()),
        "seconds": watch.seconds,
    }


def _inserted_ids(g_prime: dict, g_out: dict, association: Association) -> dict[int, str]:
    """{object index: node id of its new node} for the inserted objects (insertion appends them in order)."""
    prime_ids = {n["id"] for n in g_prime["nodes"]}
    new_nodes = [n["id"] for n in g_out["nodes"] if n["id"] not in prime_ids]
    return dict(zip(association.unmatched, new_nodes, strict=True))


def _parent_record(obj: FusedObject, node_id: str, p: Parent) -> dict:
    return {
        "object_id": obj.id,
        "pred_id": node_id,
        "label": obj.label,
        "anchor_id": p.anchor_id,
        "relation": p.relation,
        "branch": p.branch,
        "plane_z": p.plane_z,
        "gap": p.gap,
    }


def _held_back_record(m: Match, objects: list[FusedObject], g_prime: dict) -> dict:
    obj = objects[m.object_index]
    node_label = next(n["label"] for n in g_prime["nodes"] if n["id"] == m.node_id)
    return {
        "object_id": obj.id,
        "node_id": m.node_id,
        "label": obj.label,
        "node_label": node_label,
        "distance": m.distance,
    }


def _write_seed(
    out_dir, config, g_prime, removed, g_out, g_out_baseline, objects, assoc, inserted_as, parents, baseline
):
    """Write the per-seed files that are not scores (see docs/run_outputs.md)."""
    b = config.benchmark
    write_json(out_dir / "g_prime.json", g_prime)
    write_json(out_dir / "g_out.json", g_out)
    write_json(out_dir / "g_out_baseline.json", g_out_baseline)
    n_things = sum(n["level"] == "thing" for n in g_prime["nodes"]) + len(removed)
    write_json(
        out_dir / "removed.json",
        {"fraction": b.fraction, "n_things_gt": n_things, "n_removed": len(removed), "removed_ids": removed},
    )
    write_json(
        out_dir / "associations.json",
        {
            "gate": config.gate,
            "n_objects": len(objects),
            "n_matched": len(assoc.matches),
            "n_inserted": len(assoc.unmatched),
            "object_to_node": {str(objects[m.object_index].id): m.node_id for m in assoc.matches},
            "matches": [
                {
                    "object_id": objects[m.object_index].id,
                    "node_id": m.node_id,
                    "label": objects[m.object_index].label,
                    "distance": m.distance,
                    **({"cos": m.cos} if assoc.embedding is not None else {}),
                }
                for m in assoc.matches
            ],
            "inserted_as": {str(objects[i].id): node for i, node in inserted_as.items()},
            **({"embedding": assoc.embedding} if assoc.embedding is not None else {}),
            **(
                {"held_back": [_held_back_record(m, objects, g_prime) for m in assoc.held_back]}
                if assoc.held_back is not None
                else {}
            ),
        },
    )
    for name, plist in (("parents", parents), ("parents_baseline", baseline)):
        recs = {
            str(objects[i].id): _parent_record(objects[i], inserted_as[i], p)
            for i, p in zip(assoc.unmatched, plist, strict=True)
        }
        write_json(out_dir / f"{name}.json", {"parents": recs})


# ---------------------------------------------------------------- summary


ANCHOR_KEYS = (
    "type_agnostic_over_tp",
    "type_aware_over_tp",
    "type_agnostic_over_removed",
    "type_aware_over_removed",
    "type_agnostic_over_tp_with_parent",
    "type_aware_over_tp_with_parent",
    "type_agnostic_over_removed_with_parent",
    "type_aware_over_removed_with_parent",
)


def mode_metrics(m: dict) -> dict[str, float | None]:
    """The headline numbers of one ``benchmark.score`` mode dict (flat)."""
    out = {
        k: m[k]
        for k in ("tp", "fp", "fn", "precision", "recall", "f1", "n_removed_in_vocab", "tp_in_vocab", "recall_in_vocab")
        if k in m
    }
    out["centroid_error_mean"] = m["centroid_error"]["mean"]
    out["centroid_error_median"] = m["centroid_error"]["median"]
    out.update({f"anchor_{k}": m["anchor_accuracy"][k] for k in ANCHOR_KEYS})
    out.update({f"fp_{k}": v for k, v in m["fp_breakdown"].items()})
    return out


def mean_and_per_seed(values: dict[int, float | None]) -> dict:
    """``{"mean": mean of the defined values or None, "per_seed": {seed: value}}``."""
    defined = [v for v in values.values() if v is not None]
    return {"mean": float(np.mean(defined)) if defined else None, "per_seed": {str(s): v for s, v in values.items()}}


def pooled_counts(results: dict[int, dict], tau: str, mode: str) -> dict:
    """TP / FP / FN summed over the seeds, with P and R of the pooled counts and their Wilson 95 % intervals.

    The removals of different seeds overlap (each removes 25 % of the same things), so the seeds are not independent
    samples: the intervals are narrower than the uncertainty over scenes or over removals.
    """
    totals = {k: sum(r["score"]["by_tau"][tau][mode][k] for r in results.values()) for k in ("tp", "fp", "fn")}
    n_p, n_r = totals["tp"] + totals["fp"], totals["tp"] + totals["fn"]
    return {
        **totals,
        "precision": totals["tp"] / n_p if n_p else None,
        "precision_ci95": wilson_interval(totals["tp"], n_p),
        "recall": totals["tp"] / n_r if n_r else None,
        "recall_ci95": wilson_interval(totals["tp"], n_r),
        **_pooled_in_vocab(results, tau, mode),
    }


def _pooled_in_vocab(results: dict[int, dict], tau: str, mode: str) -> dict:
    """In-vocabulary recall pooled over the seeds (empty for scores written before the field existed)."""
    modes = [r["score"]["by_tau"][tau][mode] for r in results.values()]
    if not all("tp_in_vocab" in m for m in modes):
        return {}
    tp, n = sum(m["tp_in_vocab"] for m in modes), sum(m["n_removed_in_vocab"] for m in modes)
    return {
        "tp_in_vocab": tp,
        "n_removed_in_vocab": n,
        "recall_in_vocab": tp / n if n else None,
        "recall_in_vocab_ci95": wilson_interval(tp, n),
    }


def pooled_purity(results: dict[int, dict], tau: str, mode: str) -> dict:
    """TP purity pooled over the seeds: ``n_tp``, ``n_pure``, ``share`` (None without TPs) and the share per seed."""
    per_seed = {s: r["tp_purity"][tau][mode] for s, r in results.items()}
    n_tp = sum(v["n_tp"] for v in per_seed.values())
    n_pure = sum(v["n_pure"] for v in per_seed.values())
    return {
        "n_tp": n_tp,
        "n_pure": n_pure,
        "share": n_pure / n_tp if n_tp else None,
        "per_seed": {str(s): (v["n_pure"] / v["n_tp"] if v["n_tp"] else None) for s, v in per_seed.items()},
    }


def pooled_decomposition(per_seed: dict[int, dict]) -> dict:
    """Per-seed and pooled (summed over seeds) counts of ``recall_decomposition``: stages, groups, anchors, touching."""

    def total(key: str) -> dict[str, int]:
        return {c: sum(per_seed[s][key][c] for s in per_seed) for c in DECOMPOSITION_STAGES}

    def grouped(counts: dict[str, int]) -> dict[str, int]:
        return {g: sum(counts[c] for c in members) for g, members in DECOMPOSITION_GROUPS.items()}

    tot, tot_vocab = total("counts"), total("counts_in_vocab")
    return {
        "total_over_seeds": tot,
        "groups_over_seeds": grouped(tot),
        "total_in_vocab_over_seeds": tot_vocab,
        "groups_in_vocab_over_seeds": grouped(tot_vocab),
        "n_removed_in_vocab_over_seeds": sum(per_seed[s]["n_removed_in_vocab"] for s in per_seed),
        "per_seed": {str(s): per_seed[s]["counts"] for s in per_seed},
        "per_seed_in_vocab": {str(s): per_seed[s]["counts_in_vocab"] for s in per_seed},
        "anchor_wrong_given_tp": {
            k: sum(per_seed[s]["anchor_wrong_given_tp"][k] for s in per_seed)
            for k in ("n_tp", "type_agnostic", "type_aware")
        },
        "anchor_wrong_given_tp_per_seed": {str(s): per_seed[s]["anchor_wrong_given_tp"] for s in per_seed},
        "touching_same_class_merge": {
            "n_objects_per_seed": {str(s): per_seed[s]["touching_same_class_merge"]["n_objects"] for s in per_seed},
            "n_removed_in_them_over_seeds": sum(
                per_seed[s]["touching_same_class_merge"]["n_removed_in_them"] for s in per_seed
            ),
            "removed_in_them_by_stage_over_seeds": {
                c: sum(
                    v == c for s in per_seed for v in per_seed[s]["touching_same_class_merge"]["removed_stage"].values()
                )
                for c in DECOMPOSITION_STAGES
            },
        },
    }


def summarise_runs(config: PipelineConfig, results: dict[int, dict]) -> dict:
    """The tables of ``summary.json`` from the per-seed results of :func:`run_seed` (``{seed: result}``)."""
    seeds = sorted(results)
    by_tau: dict = {}
    baseline: dict = {}
    failures: dict = {}
    pooled: dict = {}
    purity: dict = {}
    for tau in (f"{t:g}" for t in config.benchmark.taus):
        by_tau[tau], baseline[tau] = {}, {}
        for mode in ("class_aware", "class_agnostic"):
            per_seed = {s: mode_metrics(results[s]["score"]["by_tau"][tau][mode]) for s in seeds}
            by_tau[tau][mode] = {k: mean_and_per_seed({s: per_seed[s][k] for s in seeds}) for k in per_seed[seeds[0]]}
            per_base = {s: mode_metrics(results[s]["score_baseline"]["by_tau"][tau][mode]) for s in seeds}
            baseline[tau][mode] = {
                f"anchor_{k}": mean_and_per_seed({s: per_base[s][f"anchor_{k}"] for s in seeds}) for k in ANCHOR_KEYS
            }
        pooled[tau] = {mode: pooled_counts(results, tau, mode) for mode in MODES}
        purity[tau] = {mode: pooled_purity(results, tau, mode) for mode in MODES}
        scorer_fp = {s: results[s]["score"]["by_tau"][tau]["class_aware"]["fp_breakdown"] for s in seeds}
        counts = {s: results[s]["failures"][tau]["counts"] for s in seeds}
        origins = {s: results[s]["failures"][tau]["fp_origin"]["counts"] for s in seeds}
        failures[tau] = {
            "total_over_seeds": {c: sum(counts[s][c] for s in seeds) for c in FAILURE_CATEGORIES},
            "per_seed": {str(s): counts[s] for s in seeds},
            "fp_scorer_total_over_seeds": {c: sum(scorer_fp[s][c] for s in seeds) for c in FP_SCORER_TYPES},
            "fp_origin_total_over_seeds": {c: sum(origins[s][c] for s in seeds) for c in FP_ORIGINS},
            "fp_origin_per_seed": {str(s): origins[s] for s in seeds},
        }
        if all("recall_decomposition" in results[s]["failures"][tau] for s in seeds):
            failures[tau]["recall_decomposition"] = pooled_decomposition(
                {s: results[s]["failures"][tau]["recall_decomposition"] for s in seeds}
            )
    bound_keys = [k for k in results[seeds[0]]["recall_bound"] if k != "n_removed"]
    bound = {
        k: mean_and_per_seed({s: results[s]["recall_bound"][k]["share"] for s in seeds})
        | {"n_per_seed": {str(s): results[s]["recall_bound"][k]["n"] for s in seeds}}
        for k in bound_keys
    }
    return {
        "seeds": seeds,
        "n_removed": {str(s): results[s]["score"]["n_removed"] for s in seeds},
        "n_inserted": {str(s): results[s]["score"]["n_inserted"] for s in seeds},
        "by_tau": by_tau,
        "pooled_over_seeds": pooled,
        "tp_purity": purity,
        "baseline_anchor_accuracy": baseline,
        "recall_bound": bound,
        "failures": failures,
    }


def _pooled_lines(summary: dict, f: Callable[..., str]) -> list[str]:
    """Pooled P and R with Wilson intervals, and TP purity, for every tau (class-aware); empty for old summaries."""
    if "pooled_over_seeds" not in summary:
        return []

    def ci(x: list[float] | None) -> str:
        return "[  -  ,  -  ]" if x is None else f"[{x[0]:.3f}, {x[1]:.3f}]"

    lines = ["pooled over seeds (class-aware; Wilson 95 % intervals, seeds overlap so they are optimistic):"]
    for tau, modes in summary["pooled_over_seeds"].items():
        p, pur = modes["class_aware"], summary["tp_purity"][tau]["class_aware"]
        vocab = ""
        if "recall_in_vocab" in p:
            vocab = (
                f"  R in-vocab {f(p['recall_in_vocab'])} {ci(p['recall_in_vocab_ci95'])} "
                f"({p['tp_in_vocab']}/{p['n_removed_in_vocab']})"
            )
        lines.append(
            f"  tau={tau:<5} P {f(p['precision'])} {ci(p['precision_ci95'])}  "
            f"R {f(p['recall'])} {ci(p['recall_ci95'])}{vocab}  "
            f"(TP {p['tp']}, FP {p['fp']}, FN {p['fn']})  TP purity {f(pur['share'])} ({pur['n_pure']}/{pur['n_tp']})"
        )
    return lines


def _decomposition_lines(summary: dict) -> list[str]:
    """The recall decomposition table (pooled over seeds, class-aware) for every tau; empty for old summaries."""
    lines: list[str] = []
    for tau, fl in summary["failures"].items():
        dec = fl.get("recall_decomposition")
        if dec is None:
            continue
        tot, vocab = dec["total_over_seeds"], dec["total_in_vocab_over_seeds"]
        n_all, n_vocab = sum(tot.values()), dec["n_removed_in_vocab_over_seeds"]
        lines.append(
            f"recall decomposition tau={tau} (class-aware, removed things summed over seeds: {n_all}, "
            f"in vocabulary {n_vocab}):"
        )
        lines.append(f"  {'stage':<36} {'all':>5} {'in-vocab':>9}")
        for stage in DECOMPOSITION_STAGES:
            lines.append(f"  {stage:<36} {tot[stage]:>5} {vocab[stage]:>9}")
        a, t = dec["anchor_wrong_given_tp"], dec["touching_same_class_merge"]
        lines.append(
            f"  anchor wrong given TP: type-agnostic {a['type_agnostic']}/{a['n_tp']}, "
            f"type-aware {a['type_aware']}/{a['n_tp']}"
        )
        lines.append(
            "  touching same-class merge (objects per seed "
            + ", ".join(f"{s}: {n}" for s, n in t["n_objects_per_seed"].items())
            + f"; removed things in them {t['n_removed_in_them_over_seeds']})"
        )
    return lines


def format_summary(summary: dict) -> str:
    """Plain-text tables of a ``summary.json`` dict (what ``scripts/run_pipeline.py`` prints)."""

    def f(x, nd=3):
        return "  -  " if x is None else f"{x:.{nd}f}"

    lines = [f"run {summary['run_id']}  (seeds {summary['seeds']}, fraction {summary['fraction']}, mean over seeds)"]
    if "kind" in summary:
        lines.append(
            f"kind: {summary['kind']}   frames policy: eval {summary['frames_policy_eval']}, "
            f"infer {summary['frames_policy_infer']}"
        )
    lines.append(f"detections {summary['n_detections']}, fused objects {summary['n_objects']}")
    head = "tau   mode           P      R      F1     TP    FP    FN   anc_aw/TP anc_ag/TP anc_aw/R base_aw/TP  cerr_m"
    lines.append(head)
    for tau, modes in summary["by_tau"].items():
        for mode, m in modes.items():
            base = summary["baseline_anchor_accuracy"][tau][mode]["anchor_type_aware_over_tp"]["mean"]
            lines.append(
                f"{tau:<5} {mode:<14} {f(m['precision']['mean'])} {f(m['recall']['mean'])} {f(m['f1']['mean'])} "
                f"{f(m['tp']['mean'], 1):>5} {f(m['fp']['mean'], 1):>5} {f(m['fn']['mean'], 1):>5}   "
                f"{f(m['anchor_type_aware_over_tp']['mean']):>9} {f(m['anchor_type_agnostic_over_tp']['mean']):>9} "
                f"{f(m['anchor_type_aware_over_removed']['mean']):>8} {f(base):>10} "
                f"{f(m['centroid_error_mean']['mean'], 4):>7}"
            )
    lines += _pooled_lines(summary, f)
    lines += _decomposition_lines(summary)
    bound = summary["recall_bound"]
    lines.append("recall bound (share of removed): " + ", ".join(f"{k} {f(v['mean'])}" for k, v in bound.items()))
    for tau, fl in summary["failures"].items():
        tot = fl["total_over_seeds"]
        lines.append(
            f"FN causes tau={tau} (class-aware, summed over seeds): "
            + ", ".join(f"{k} {v}" for k, v in tot.items() if v)
        )
        if "fp_scorer_total_over_seeds" in fl:
            sc = fl["fp_scorer_total_over_seeds"]
            lines.append(f"FP scorer tau={tau} (class-aware, summed): " + ", ".join(f"{k} {v}" for k, v in sc.items()))
        org = fl["fp_origin_total_over_seeds"]
        lines.append(f"FP origin tau={tau} (class-aware, summed): " + ", ".join(f"{k} {v}" for k, v in org.items()))
    fz = summary["fusion"]
    lines.append(
        f"fusion: {fz['n_objects']} objects, {fz['n_single_instance']} of one GT thing, {fz['n_multi_instance']} of "
        f"several; {fz['n_instances']} things covered, {f(fz['mean_objects_per_instance'], 2)} objects per thing"
    )
    sup = summary.get("support")
    if sup:
        qs = sup["ratio_quantiles"]
        lines.append(
            f"support: min {sup['min_support']:g}, {sup['n_removed']} of {sup['n_objects_before']} objects removed; "
            f"ratio mean {f(sup['ratio_mean'], 2)}, " + ", ".join(f"{k} {f(v, 2)}" for k, v in qs.items())
        )
    rules = summary.get("object_rules")
    if rules:
        lines.append(
            f"object rules: {rules['n_brought_back']} brought back, {rules['n_removed_by_size']} dropped for size; "
            "held back per seed " + ", ".join(f"{s}: {n}" for s, n in rules["n_held_back"].items())
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- manifest and run


def write_json(path: Path, obj: Any) -> None:
    """Write ``obj`` as indented JSON; numpy scalars and arrays are converted."""

    def default(o):
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        raise TypeError(f"not JSON serialisable: {type(o)}")

    path.write_text(json.dumps(obj, indent=1, default=default) + "\n")


FILE_DESCRIPTIONS = {
    "manifest.json": "this file: code revision, config, inputs, versions, wall-clock, file index",
    "summary.json": "headline table: per tau and mode the metrics as seed mean and per seed, recall bound, FN causes",
    "detections.npz": "lifted detections (detections.save_detections): frame, label, instance_id, points",
    "fused_objects.json": "fused 3D objects after the k and support filters: id, class, bbox, frames, support ratio",
    "fused_points.npz": "points (N,3) of all fused objects, offsets (n+1,), object_id (n,)",
    "g_prime.json": "G': the GT graph without the removed things (input of the pipeline)",
    "removed.json": "the removed GT thing ids of this seed",
    "g_out.json": "G' plus the inserted pred_<k> nodes with the rule-based parent edges (D-32)",
    "g_out_baseline.json": "G' plus the same inserted nodes with the nearest-anchor baseline parents",
    "associations.json": "object id -> G' node id for matched objects, object id -> pred id for inserted ones",
    "parents.json": "per inserted object: anchor, relation (on/in), D-32 branch, support plane z, gap",
    "parents_baseline.json": "per inserted object: the nearest-anchor baseline parent (always 'on')",
    "matches.json": "per tau and mode: TP pairs (removed id, pred id), FP ids by type, FN ids",
    "score.json": "benchmark.score output for g_out (P/R/F1, anchor accuracy, centroid error, breakdowns)",
    "score_baseline.json": "benchmark.score output for g_out_baseline",
    "failures.json": "per tau: FN cause of every removed thing (class-aware) and the recall bound of this seed",
}


def describe_files(run_dir: Path) -> list[dict]:
    """Index of every file under ``run_dir`` (relative path, size, one-line description)."""
    out = []
    for p in sorted(x for x in run_dir.rglob("*") if x.is_file()):
        rel = p.relative_to(run_dir).as_posix()
        desc = FILE_DESCRIPTIONS.get(p.name)
        if desc is None:
            raise KeyError(f"no description for {rel}")
        if rel.startswith("removal/"):
            desc = f"seed {p.parent.name}: {desc}"
        out.append({"path": rel, "size_bytes": p.stat().st_size, "description": desc})
    return out


def library_versions() -> dict[str, str | None]:
    """Installed versions of the libraries that matter for the numbers (None if not installed)."""
    out: dict[str, str | None] = {"python": platform.python_version()}
    for pkg in ("numpy", "scipy", "open3d", "lz4", "networkx", "torch"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = None
    return out


def read_revision(repo: Path) -> str:
    """Contents of ``<repo>/REVISION`` (written by ``just server-sync``), or ``"unknown"``."""
    p = repo / "REVISION"
    return p.read_text().strip() if p.exists() else "unknown"


@dataclass(frozen=True)
class ObjectEmbeddings:
    """Embeddings for the association of one run: ``objects`` (N, D) aligned with the fused objects (NaN rows: no
    stored crop embedding for any kept view), ``nodes`` GT thing node id -> (D,), the files read and statistics."""

    objects: np.ndarray
    nodes: dict[str, np.ndarray]
    inputs: dict[str, Path]
    stats: dict[str, Any]


_EMB_FRAME_CACHE: dict[Path, dict[int, np.ndarray]] = {}


def _emb_frame(path: Path) -> dict[int, np.ndarray]:
    """``{det_index: embedding}`` of one stored embedding frame (cached; grid cells share them)."""
    if path not in _EMB_FRAME_CACHE:
        with np.load(path, allow_pickle=False) as z:
            _EMB_FRAME_CACHE[path] = {
                int(i): e.astype(np.float64) for i, e in zip(z["det_index"], z["embeddings"], strict=True)
            }
    return _EMB_FRAME_CACHE[path]


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else np.full_like(v, np.nan)


def object_embeddings(objects: list[FusedObject], scene: str, config: PipelineConfig, dirs: Dirs) -> ObjectEmbeddings:
    """Fused-object embeddings (mean over the kept views) and the G' node embeddings (``EmbeddingSettings``).

    Raises ``FileNotFoundError`` if the crop embeddings of the scene are incomplete or the node file is missing, and
    ``ValueError`` if the node file was made with another ``node_views``."""
    emb_dir = dirs.emb / config.segmenter / scene
    manifest_file = emb_dir / "manifest.json"
    if not json.loads(manifest_file.read_text()).get("complete"):
        raise FileNotFoundError(f"crop embeddings of {emb_dir} are not complete")
    node_file = dirs.emb_nodes / f"{scene}.npz"
    with np.load(node_file, allow_pickle=False) as z:
        if int(z["node_views"]) != config.embedding.node_views:
            raise ValueError(f"{node_file} has node_views {int(z['node_views'])}, config {config.embedding.node_views}")
        nodes = {str(i): _unit(e.astype(np.float64)) for i, e in zip(z["node_ids"], z["embeddings"], strict=True)}
    rows, n_views, n_found = [], 0, 0
    dim = next(iter(nodes.values())).shape[0] if nodes else 768
    for o in objects:
        vecs = []
        for frame, idx in o.views:
            n_views += 1
            v = _emb_frame(frame_file(emb_dir, frame)).get(idx) if idx >= 0 else None
            if v is not None:
                vecs.append(v)
        n_found += len(vecs)
        rows.append(_unit(np.mean(vecs, axis=0)) if vecs else np.full(dim, np.nan))
    arr = np.array(rows).reshape(len(objects), dim)
    stats = {
        "n_objects": len(objects),
        "n_objects_embedded": int((~np.isnan(arr).any(axis=1)).sum()),
        "n_views": n_views,
        "n_views_with_embedding": n_found,
        "n_gt_things_embedded": len(nodes),  # all GT things in the node file; only G' nodes are read per seed
    }
    return ObjectEmbeddings(
        arr, nodes, {"crop_embeddings_manifest": manifest_file, "node_embeddings": node_file}, stats
    )


def _input_records(files: dict[str, Path]) -> list[dict]:
    return [
        {"role": role, "path": str(p), "size_bytes": p.stat().st_size if p.exists() else None}
        for role, p in sorted(files.items())
    ]


def execute(
    run_dir: Path,
    scene: str,
    config: PipelineConfig,
    prepared: Prepared,
    dirs: Dirs = Dirs(),
    progress: Callable[[str], None] | None = None,
    detections_file: Path | None = None,
    memo: GridMemo | None = None,
) -> dict:
    """Fusion, all seeds, summary and manifest into ``run_dir`` (created, must be empty); returns the summary.

    ``memo`` (a grid; built for this ``prepared``) shares fusion and support ratios with the other cells; the result is
    the same as without it.

    ``detections_file``: an existing ``detections.npz`` of these detections that is referenced from the manifest
    (``detections_file``) instead of being written again into ``run_dir`` (grid cells share one).
    """
    t_start = time.perf_counter()
    _require_clearance(scene, prepared.evaluation, config)
    say = progress or (lambda _msg: None)
    if prepared.key != detection_key(config):
        raise ValueError("the prepared detections were computed with another detection config")
    flagged, flag_inputs = excluded_frames_for_inference(prepared.scene, config, dirs)  # fails before any output
    excluded_used = sorted(flagged & prepared.used_frames)
    used = dataclasses.replace(
        prepared,
        detections=[d for d in prepared.detections if d.frame not in flagged],
        mask_instances={f: v for f, v in prepared.mask_instances.items() if f not in flagged},
    )
    run_dir.mkdir(parents=True)
    watch = Stopwatch()
    if memo is not None and memo.prepared is not prepared:
        raise ValueError("the memo belongs to another Prepared")
    with watch.stage("fusion"):
        objects = memo.fuse(config, flagged) if memo is not None else fuse(prepared.detections, config, flagged)
    with watch.stage("support"):
        if memo is not None:
            objects, support_stats, support_removed = memo.support(objects, config, flagged)
        else:
            objects, support_stats, support_removed = apply_support(objects, config, prepared, flagged)
        rules, size_removed = config.object_rules, []
        if rules.max_size > 0:
            objects, size_removed = split_by_size(objects, rules.max_size)
    with watch.stage("write_shared"):
        if detections_file is None:
            save_detections(run_dir / "detections.npz", prepared.detections)
        write_json(
            run_dir / "fused_objects.json",
            {
                "objects": [fused_object_record(o, support_stats.get(o.id)) for o in objects],
                "removed_by_support": [fused_object_record(o, support_stats.get(o.id)) for o in support_removed],
                **(
                    {"removed_by_size": [fused_object_record(o, support_stats.get(o.id)) for o in size_removed]}
                    if rules.max_size > 0
                    else {}
                ),
            },
        )
        save_fused_points(run_dir / "fused_points.npz", objects)
    embeddings = None
    if config.embedding.enabled:
        with watch.stage("embeddings"):
            embeddings = object_embeddings(objects, prepared.scene, config, dirs)
    say(f"{len(used.detections)} detections -> {len(objects)} fused objects")
    results, seed_seconds = {}, {}
    for seed in config.benchmark.seeds:
        seed_dir = run_dir / "removal" / str(seed)
        seed_dir.mkdir(parents=True)
        results[seed] = run_seed(seed, config, used, objects, seed_dir, embeddings)
        seed_seconds[str(seed)] = results[seed]["seconds"]
        say(f"seed {seed} done")
    run_id = run_dir.name
    summary = {
        "run_id": run_id,
        "scene": scene,
        "config_hash": config_hash(config),
        "fraction": config.benchmark.fraction,
        "taus": list(config.benchmark.taus),
        "kind": config.kind,
        "segmenter": config.segmenter,
        "gt_class_map_applied": prepared.gt_class_map is not None,
        "frames_policy_eval": config.frames_policy_eval,
        "frames_policy_infer": config.frames_policy_infer,
        "n_detections": len(used.detections),
        "n_objects": len(objects),
        "fusion": fusion_stats(objects),
        "support": support_summary(support_stats, len(support_removed), config),
        **(
            {
                "object_rules": {
                    "n_brought_back": sum(v.get("brought_back", False) for v in support_stats.values()),
                    "n_removed_by_size": len(size_removed),
                    "n_held_back": {str(s): r["n_held_back"] for s, r in results.items()},
                }
            }
            if rules.enabled
            else {}
        ),
        **summarise_runs(config, results),
    }
    write_json(run_dir / "summary.json", summary)
    stage_totals = {k: sum(s[k] for s in seed_seconds.values()) for k in next(iter(seed_seconds.values()), {})}
    wall = {
        "prepare": prepared.seconds,
        "fusion_and_shared_files": watch.seconds,
        "per_seed": seed_seconds,
        "per_stage_summed_over_seeds": stage_totals,
        "execute_total": time.perf_counter() - t_start,
    }
    manifest = {
        "layout_version": LAYOUT_VERSION,
        "run_id": run_id,
        "scene": scene,
        "revision": read_revision(dirs.repo),
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": config_to_dict(config),
        "config_hash": config_hash(config),
        "kind": config.kind,
        "gt_class_map_applied": prepared.gt_class_map is not None,
        "vocabulary": {
            "path": str(VOCABULARY_JSON),
            "sha1": hashlib.sha1(VOCABULARY_JSON.read_bytes()).hexdigest(),
            "n_classes": len(set((prepared.gt_class_map or {}).values())) if prepared.gt_class_map else None,
            "n_in_vocab_labels": len(prepared.in_vocab_labels),
        },
        "segmentation": prepared.segmentation or None,
        "evaluation_clearance": None
        if prepared.evaluation is None
        else {
            "frozen_config": str(prepared.evaluation.frozen_config),
            "sha1": prepared.evaluation.sha1,
            **(
                {"analysis_changes": dict(prepared.evaluation.analysis_changes)}
                if prepared.evaluation.analysis_changes
                else {}
            ),
        },
        "detections_computed_for": json.loads(prepared.key),
        "detections_file": "detections.npz" if detections_file is None else str(detections_file),
        "frames": prepared.stats
        | {
            "frames_policy_infer": config.frames_policy_infer,
            "n_frames_excluded_infer": len(excluded_used),
            "frames_excluded_infer": excluded_used,
        },
        "counts": {
            "n_detections": len(prepared.detections),
            "n_detections_after_infer_policy": len(used.detections),
            "n_fused_objects": len(objects),
            "n_removed_by_support": len(support_removed),
            **({"n_removed_by_size": len(size_removed)} if rules.max_size > 0 else {}),
        },
        "inputs": _input_records(prepared.input_files | flag_inputs | (embeddings.inputs if embeddings else {})),
        **({"embedding": embeddings.stats} if embeddings is not None else {}),
        "libraries": library_versions(),
        "python_executable": sys.executable,
        "wall_clock_s": wall,
    }
    write_json(run_dir / "manifest.json", manifest)
    manifest["files"] = describe_files(run_dir)
    write_json(run_dir / "manifest.json", manifest)
    return summary


def run(
    scene: str,
    config: PipelineConfig,
    dirs: Dirs = Dirs(),
    prepared: Prepared | None = None,
    detections_file: Path | None = None,
    clearance: EvaluationClearance | None = None,
    allow_incomplete_seg: bool = False,
    memo: GridMemo | None = None,
) -> Path:
    """Run the pipeline on ``scene`` and write ``<outputs>/runs/<run_id>/``; returns that directory.

    ``prepared`` (from :func:`prepare`) lets several runs that differ only in fusion, association or relation
    settings share the detections of one scene; it must have been prepared with the same detection config.
    ``detections_file`` and ``memo`` (:class:`GridMemo`) are passed on to :func:`execute`. An evaluation scene is
    refused (``EvaluationGuardError``) before anything is read unless ``clearance`` (from
    :func:`check_evaluation_access`) is given.
    """
    _require_clearance(scene, clearance, config)
    prepared = prepared or prepare(scene, config, dirs, clearance=clearance, allow_incomplete_seg=allow_incomplete_seg)
    run_dir = dirs.runs / make_run_id(scene, config)
    if run_dir.exists():
        shutil.rmtree(run_dir)
    execute(run_dir, scene, config, prepared, dirs, detections_file=detections_file, memo=memo)
    return run_dir
