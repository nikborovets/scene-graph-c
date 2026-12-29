# Run outputs of the pipeline (oracle masks and real segmenters)

For anyone who reads the run directories: what `src/scene_graph_c/pipeline.py` writes, field by field, so that nothing has to be scraped from logs. Everything is JSON except two `.npz` files. The layout version is in `manifest.json` (`layout_version`, now 1); a change of any name below bumps it.

One run = one scene, one config, 3 removal seeds. Every run has a `kind`: `pipeline` (iPhone depth) or `gt_geometry_reference` (mesh depth: the points are lifted through the GT mesh, removed things included, so it is a reference, not a result of the pipeline). Always report the kind next to a number. The directory is `<outputs>/runs/<run_id>/` (`$SGC_OUTPUTS/runs/` on the GPU server).

```
run_id = <scene>_<segmenter>_<depth source>_<config hash>      e.g. cc5237fd77_oracle_iphone_d7fc00e0
```

`<segmenter>` is `oracle` (GT instance masks of the small things), `sam3` or `gdino_sam2` (the stored 2D detections of the real segmenters, `src/scene_graph_c/segdet.py`; see "Real segmenters" below). `<depth source>` is `iphone` or `mesh`. `<config hash>` is the first 8 hex digits of the sha1 of the canonical JSON of `manifest.config`, so two runs with the same id have the same config and the same numbers (the `segdet` block is left out of the config of oracle runs, so their ids did not change when it was added; `object_rules` is left out while all its rules are off); rerunning replaces the directory. Read `manifest.json` first: its `files` list is the index of everything else.

```
<run_id>/
  manifest.json            what was run, with what code, on which inputs, how long it took, index of all files
  summary.json             the headline table
  detections.npz           per-frame 3D detections (once per scene and config; absent in grid cells, see `detections_file`)
  fused_objects.json       fused 3D objects (once per scene and config)
  fused_points.npz         their points
  removal/<seed>/          one directory per seed (0, 1, 2)
    g_prime.json  removed.json  g_out.json  g_out_baseline.json
    associations.json  parents.json  parents_baseline.json
    matches.json  score.json  score_baseline.json  failures.json
```

The detections and the fusion do not depend on the removal; association, relation, insertion and scoring do. The oracle masks cover ALL small things, including those that stay in G'. A fused object that belongs to a remaining thing must be associated with its node; when that fails, the object is inserted as a duplicate (a false positive).

## Conventions

* Metres, world frame of the ScanNet++ poses (z is up to within the floor tilt of 0.05 to 0.25 degrees). Frame numbers are video frame indices (`frame_000010.jpg` = 10).
* Node ids: GT nodes are `obj_<objectId>` (the ScanNet++ annotation id); inserted nodes are `pred_<k>`. Fused objects have their own integer id (`object_id`, 0, 1, ...) that is unrelated to both. `instance_ids` of a fused object are the GT objectIds of the masks that were merged into it (diagnostics, never an input of the pipeline: for oracle masks the mask's own id, for real segmenters the GT instance with the largest pixel overlap, see "Real segmenters"; -1 is left out).
* Graph files (`g_prime`, `g_out`, `g_out_baseline`) are the shared graph format of `graph.py` (nodes, edges, validated). `g_out` is G' plus one `thing` node per unmatched fused object plus one `on` / `in` edge from its predicted anchor; an inserted node has `id` `pred_<k>`, `label` (class), `centroid`, `bbox_3d`, `confidence` (mean detection score), `last_seen` (last frame it was seen in) and `n_detections`. A matched object adds no node; it only raises `last_seen` of the G' node it was associated with.
* `tau` keys are strings such as `"0.1"`, `"0.25"`, `"0.5"`. Modes are `class_aware` and `class_agnostic`.
* `null` is an undefined number (zero denominator), never 0.

## manifest.json

| Field | Meaning |
|---|---|
| `layout_version` | 1 (the fields below marked *new* were added without a bump; readers should treat them as optional) |
| `kind` | *new.* `pipeline` or `gt_geometry_reference` (see above) |
| `run_id`, `scene`, `config_hash` | as above |
| `revision` | Code revision from `/repo/REVISION`, written by `just server-sync`: the 12-digit commit, plus `-dirty-<hash of the diff>` if the working tree differed from the commit; `unknown` if the file is missing |
| `created_utc` | ISO time, UTC |
| `config` | The full config. `segmenter` (`oracle`, `sam3`, `gdino_sam2`), *new:* `segdet` (real segmenters only: `min_score`, `same_class_nms_iou`, `cross_class_nms_iou`, `min_mask_px`, `containment_keep`, `containment_frac`; see below), `depth_source` (`iphone`/`mesh`), `depth_offset` (iPhone depth frame = COLMAP frame + offset), `cleaning` (`max_range`, `flying_rel`, `erode`, `min_erode_px`, `mad_k`, `mad_floor`, `min_points`), `fusion_mode` (`greedy` / `oracle` = fusion ceiling that groups by GT instance id), `fusion` (`fuse_overlap`, `fuse_dist`, `k`, `overlap_voxel`, `keep_voxel`, `box_min_views`, the v3 rejection and merge fields; all `FusionParams` fields), `gate` (association gate g in metres, also the duplicate gate of the scorer unless `benchmark.duplicate_gate` is set), `synonyms`, `relation` (D-32 `OnInParams` on the inference side: the frozen GT values except `plane_tolerance_m` 0.05 and `object_clip_pct` 5, D-32 amendment 2026-12-14), `frames_policy_eval` (`all` / `pose_rule`) and `frames_policy_infer` (`all` / `pose_flag`) (D-33, *new*), `benchmark` (`fraction`, `seeds`, `taus`, `size_edges`, `duplicate_gate`), and *new,* only if a rule is on, `object_rules` (see "Object rules"). `fusion` holds every `FusionParams` field except `exclude_frames`, which is computed at run time from `frames_policy_infer`; `FusionParams(**config["fusion"])` round-trips. The frozen `duplicate_gate` is 0.25 (D-9) and does not follow `gate` |
| `detections_computed_for` | The part of the config that decides the detections (`segmenter`, `depth_source`, `depth_offset`, `cleaning`, `frames_policy_eval`, and `segdet` for real segmenters); runs of one grid share detections computed for the same value |
| `detections_file` | *new.* `"detections.npz"` (in this directory), or, in a grid cell, the absolute path of the `detections.npz` shared by all cells with the same `detections_computed_for` |
| `frames` | `n_frames_in_id_maps`, `n_frames_used` (lifted), `n_frames_skipped` (no pose or no depth), `frame_first`, `frame_last`, `n_detections`, `n_detected_instances`; *new:* `frames_policy_eval`, `n_frames_dropped_eval`, `frames_dropped_eval` (frames the evaluation rule dropped before lifting: `depth_med_cm` > 6 in `pose_quality/<scene>.csv`; frames missing from the CSV are kept), `frames_policy_infer`, `n_frames_excluded_infer`, `frames_excluded_infer` (frames with detections that the GT-free flag `max(rot_deg / 3, trans_cm / 10) > 1` of `pose_flags/<scene>.csv` removed from fusion; only flagged frames that were lifted are listed, so with `frames_policy_eval = pose_rule` a flagged frame that the evaluation rule already dropped appears in `frames_dropped_eval` and not here); real segmenters, *new:* `n_frames_stored` (frames with a stored npz; `n_frames_skipped` = stored frames without pose or depth), `n_detected_instances` counts distinct diagnostic GT instances |
| `gt_class_map_applied` | *new.* `true` for real segmenters: the GT labels of removed and remaining things were mapped to vocabulary classes (`classes.load_gt_class_map`) in the scorer, the matching report and the association. `false` for the oracle, whose labels are raw GT labels |
| `vocabulary` | *new.* `path`, `sha1` of `configs/vocabulary.json`, `n_classes` (null for the oracle), `n_in_vocab_labels` (normalised GT labels that count as vocabulary classes; also the basis of the in-vocabulary recall of oracle runs) |
| `segmentation` | *new.* Real segmenters, else null: `segmenter`, `dir`, `complete` (manifest flag of the segmentation run), `n_frames_manifest`, `revision`, `model` of the segmentation run, and the detection statistics: `counts_total` (`n_stored` in the npz files of the used frames, `n_score` after `min_score`, `n_min_px` after the size rule, `n_same_class_nms`, `n_masks` handed to lifting, summed over frames), `n_masks_per_frame_mean`, `n_lifted_per_frame_mean`, `lifted_per_class`, `n_frames_without_id_map` (frames whose masks got no diagnostic instance) |
| `evaluation_clearance` | *new.* Null, or `frozen_config` and `sha1` of the file that cleared a run on an evaluation scene |
| `counts` | `n_detections` (lifted, saved in `detections.npz`), `n_detections_after_infer_policy` (*new*; what fusion saw), `n_fused_objects` (after the k and support filters), *new:* `n_removed_by_support`, `n_removed_by_size` (only with `object_rules.max_size`) |
| `inputs` | List of `{role, path, size_bytes}`: the files read (GT graph, oracle id maps, visibility CSV, COLMAP files, mesh, segments, `depth.bin` for iPhone depth, `pose_quality_csv` with `pose_rule`, `pose_flags_csv` with `pose_flag`) |
| `libraries` | Versions of python, numpy, scipy, open3d, lz4, networkx, torch (`null` if absent) |
| `wall_clock_s` | Seconds. `prepare`: `load_inputs`, `load_mesh`, `depth_and_detections` (real segmenters: also `segdet_load_convert` = decoding, resizing and NMS of the stored frames and `lift` = cleaning and lifting, both included in `depth_and_detections`). `fusion_and_shared_files`: `fusion`, `support` (*new*; support ratios and filter), `write_shared`. `per_seed`: for each seed `removal`, `association`, `relation` (includes building the mesh evidence), `insertion`, `scoring`, `write`. `per_stage_summed_over_seeds`, `execute_total`. When detections were shared with another run (a grid), `prepare` holds the time of that shared preparation |
| `files` | List of `{path, size_bytes, description}`: every file of the run directory |

## summary.json

Mean over seeds is the plain mean of the defined per-seed values; `per_seed` is keyed by seed as a string.

| Field | Meaning |
|---|---|
| `run_id`, `scene`, `config_hash`, `fraction`, `taus`, `seeds` | |
| `kind`, `frames_policy_eval`, `frames_policy_infer` | *new.* As in the manifest |
| `segmenter`, `gt_class_map_applied` | *new.* As in the manifest |
| `n_detections`, `n_objects` | detections after cleaning (and after `frames_policy_infer`), fused objects after the k filter |
| `n_removed`, `n_inserted` | per seed |
| `by_tau[tau][mode][metric]` | `{"mean": x, "per_seed": {"0": ..}}`. Metrics: `tp`, `fp`, `fn`, `precision`, `recall`, `f1`, *new:* `n_removed_in_vocab`, `tp_in_vocab`, `recall_in_vocab` (in-vocabulary TPs over in-vocabulary removed things; `recall` stays over ALL removed things, in both modes), `centroid_error_mean`, `centroid_error_median` (metres, over the TPs), `anchor_<variant>` and `fp_duplicate`, `fp_fragment`, `fp_other` |
| anchor variants | `type_agnostic_over_tp`, `type_aware_over_tp`, `type_agnostic_over_removed`, `type_aware_over_removed`, and the four `..._with_parent` versions restricted to removed things that have a GT anchor. Type-agnostic: the anchor id is right. Type-aware: anchor id and on/in are right. Over TP: among matched things. Over removed: an unmatched removed thing counts as wrong |
| `pooled_over_seeds[tau][mode]` | *new.* `tp`, `fp`, `fn` summed over the seeds; `precision`, `recall` of those sums (null if the denominator is 0) with `precision_ci95`, `recall_ci95` = Wilson 95 % interval `[low, high]` (n = TP + FP for P, TP + FN for R); *new:* `tp_in_vocab`, `n_removed_in_vocab`, `recall_in_vocab`, `recall_in_vocab_ci95` (summed over seeds). The seeds remove overlapping sets of the same things, so they are not independent samples and the intervals are optimistic |
| `tp_purity[tau][mode]` | *new.* `n_tp`, `n_pure`, `share`, `per_seed`: pooled over seeds, the share of true positives whose matched fused object holds masks of exactly one GT instance (`instance_ids` of length 1). Uses the (diagnostic) instance ids; a TP of a merged object is a TP by luck of the centroid |
| `baseline_anchor_accuracy[tau][mode]` | The same `anchor_<variant>` metrics for the trivial baseline: nearest anchor (XY) whose top is below the object, relation always `on` (D-32 item 7). The matching is identical, so TP/FP/FN equal those of `by_tau` |
| `recall_bound` | Upper bounds on recall, each `{"mean": share, "per_seed": .., "n_per_seed": ..}` as a share of the removed things: `visible_frame` (seen in at least one frame at full resolution), `visible_depth_px` (at least 1 depth pixel), `visible_16px` (at least 16 depth pixels in one frame), `has_detection` (a detection survived cleaning), `in_kept_object` (inside a fused object that passed the k filter). Each is a necessary condition for a true positive; the first three come from the visibility CSV |
| `support` | *new.* Greedy fusion only (null for the oracle ceiling or without objects): distribution of the support ratios of all fused objects before the filter: `min_support`, `n_objects_before`, `n_removed`, `ratio_mean`, `ratio_quantiles` (`p10`, `p25`, `p50`, `p75`, `p90`), `n_expected_median` |
| `object_rules` | *new.* Only if a rule is on: `n_brought_back` (rejected by the support filter, kept after all; `support.n_removed` does not count them), `n_removed_by_size`, `n_held_back` (per seed) |
| `fusion` | How well fusion kept GT things apart: `n_objects`, `n_single_instance` (objects made of masks of one GT thing), `n_multi_instance` (masks of several things were merged), `n_instances` (things covered), `mean_objects_per_instance` (1.0 = no fragmentation) |
| `failures[tau]` | *new:* `recall_decomposition` (see below). `total_over_seeds` and `per_seed`: number of removed things per false-negative cause (class-aware), `fp_origin_total_over_seeds` / `fp_origin_per_seed`: class-aware false positives per origin (see `failures.json`), and *new* `fp_scorer_total_over_seeds`: the same false positives by the scorer's `duplicate` / `fragment` / `other` split, so the two cuts can be read side by side |

## detections.npz

Written by `detections.save_detections`, read by `detections.load_detections`. Arrays over `n` detections: `frame` (n,), `label` (n,) class name, `score` (n,) (1.0 for oracle masks), `n_pixels` (n,) mask size at depth resolution before cleaning, `instance_id` (n,) GT objectId of the mask, `box_xyxy` (n, 4) approximate box in RGB pixels, `points` (P, 3) float32 world points of all detections concatenated, `offsets` (n + 1,) so that detection i has `points[offsets[i]:offsets[i+1]]`.

## fused_objects.json and fused_points.npz

`{"objects": [...], "removed_by_support": [...]}`, one record per fused object kept by the k and support filters (`removed_by_support`: the same records of the objects the support filter removed; they are not in `fused_points.npz`, and the ids of the others are not renumbered): `id`, `label` (normalised class), `centroid` (mean of the points), `bbox_min`, `bbox_max` (AABB), `n_points`, `n_detections` (detections merged; two of one frame count twice), `frames` (distinct frames), `score`, `instance_ids` (GT objectIds merged into it; more than one means a wrong merge, an object that appears in several records means fragmentation), `label_votes`, *new (greedy fusion):* `support_ratio`, `n_frames_detected`, `n_frames_expected`. With `object_rules` on, *new:* `brought_back` (true or false) in every record, and a third list `removed_by_size` with the records of the objects dropped for their size (not in `fused_points.npz`). `fused_points.npz`: `points` (N, 3) float32 (1 cm voxel-downsampled), `offsets` (n + 1,), `object_id` (n,): object `object_id[i]` has `points[offsets[i]:offsets[i+1]]`.

## removal/&lt;seed&gt;/

| File | Content |
|---|---|
| `removed.json` | `removed_ids` (sorted `obj_<id>`), `n_removed`, `n_things_gt`, `fraction` |
| `g_prime.json` | The GT graph without the removed things and their edges. What the pipeline is given |
| `g_out.json` | G' plus the inserted nodes and their predicted parent edges (rule of D-32) |
| `g_out_baseline.json` | The same nodes, with the baseline parents |
| `associations.json` | `gate`; `n_objects`, `n_matched`, `n_inserted`; `object_to_node` (object id as string to the G' node it was matched to); `matches` (list of `{object_id, node_id, label, distance}`, distance in metres); `inserted_as` (object id to the `pred_<k>` node it became); *new,* only with `object_rules.same_place_dist`: `held_back` (list of `{object_id, node_id, label, node_label, distance}`: objects that were not inserted, and the thing of another class that they lie on) |
| `parents.json` | `{"parents": {object id: {object_id, pred_id, label, anchor_id, relation, branch, plane_z, gap}}}` for the inserted objects. `anchor_id` and `relation` are null if the object has no parent edge. `branch` is the D-32 branch (`on_floor`, `near_plane`, `highest_below`, `gap_too_large`, `unsupported`, `no_candidate`, `no_plane_below`). `plane_z` is the support plane and `gap` = z_min(object) − plane_z (gravity frame) |
| `parents_baseline.json` | The same shape for the baseline (`branch` is `baseline` or `no_anchor_below`) |
| `matches.json` | `{tau: {mode: {"tp": [{removed_id, pred_id, distance}], "fp": [{pred_id, type, of}], "fn": [removed_id]}}}`. One-to-one Hungarian matching of removed things to inserted things within tau (and with equal class in `class_aware`), the same as in `score.json`. FP `type` is `duplicate` (same class and within the gate of a remaining G' node; `of` is that node), `fragment` (same class and within tau of a removed thing that is already matched; `of` is that removed thing) or `other` (`of` null), checked in this order |
| `score.json` | The output of `benchmark.score` for `g_out`: `n_removed`, `n_inserted`, `ratio_inserted_removed`, `n_multi_parent`, `gate_g`, `size_edges`, and `by_tau[tau][mode]` with `tp, fp, fn, precision, recall, f1, n_removed_in_vocab, tp_in_vocab, recall_in_vocab` (*new*), `centroid_error{mean, median, p90}, anchor_accuracy{...}, fp_breakdown{duplicate, fragment, other}, per_class{...}, per_size{small, medium, large}` |
| `score_baseline.json` | The same for `g_out_baseline` |
| `failures.json` | *new:* `tp_purity[tau][mode] = {n_tp, n_pure}` of this seed (summarised in `summary.json`). `by_tau[tau] = {"counts": {cause: n}, "per_removed": {removed_id: "tp" or cause}, "fp_origin": {"counts": {origin: n}, "per_pred": {pred_id: origin}}}` (class-aware), `recall_bound` of this seed and, *new,* `by_tau[tau].recall_decomposition` (see "Recall decomposition") |

Causes of a false negative, tested in this order: `not_visible` (not a single depth pixel in any frame), `lost_in_cleaning` (visible, but no detection survived cleaning), `lost_by_k` (detections exist, but no object containing the thing passed the k and support filters and the size limit), `absorbed_by_association` (every object containing it was matched to a remaining G' node, or held back by one: a duplicate in the sense of the benchmark), `wrong_class` (a class-agnostic TP exists for it), `centroid_off` (an object was inserted, but none within tau), `other` (e.g. taken by another thing in the one-to-one matching).

Origins of a false positive (from the GT instances of the masks fused into the object; diagnostic ids, for real segmenters the largest-overlap instance): `merged_instances` (masks of several GT things in one object), `extra_part_of_removed` (one removed thing, but this object is not its match: a second piece, or too far off), `extra_part_of_remaining` (one remaining thing; the object associated with its node is not a false positive, so this is a further piece), `no_instance`. This is a different cut than the scorer's `fp_breakdown` (`duplicate` / `fragment` / `other`), which uses only distances and classes and puts most fragments into `other`.

## Real segmenters (`--segmenter sam3 | gdino_sam2`)

Input: the stored detections `<outputs>/seg/<segmenter>/<scene>/frame_<index:06d>.npz` (format 2, `segment.py`) and the segmentation `manifest.json`, which must say `complete` (otherwise the run stops with exit code 2 unless `--allow-incomplete-seg`; the manifest then records `segmentation.complete = false`). One stored frame becomes the masks that are lifted exactly like oracle masks (`segdet.convert_frame`, then `detections.lift_masks` with the same cleaning):

1. `segdet.min_score` (default 0.3): keep `scores >= min_score`;
2. resize each mask to depth resolution with `lifting.resize_nearest` (D-20);
3. drop masks smaller than `segdet.min_mask_px` (default 20) depth pixels (before the NMS);
4. same-class mask NMS: mask IoU at depth resolution above `segdet.same_class_nms_iou` (default 0.5) removes the lower score;
5. cross-class mask NMS over the survivors: IoU above `segdet.cross_class_nms_iou` (default 0.7) removes the lower score; 1.0 disables a NMS;
6. same-class containment step, `segdet.containment_keep` in `off` (default: nothing happens) / `larger` / `higher_score`. Two same-class masks of one frame are *nested* when at least `segdet.containment_frac` (default 0.8) of the smaller mask's depth pixels lie inside the larger one. The step runs greedily over the survivors of steps 4 and 5 and drops a mask that is nested with a mask kept before it, so no two kept masks of a class are nested afterwards. `larger`: larger area first, so a book-stack mask that contains single-book masks stays and the single books inside it are dropped (the stack is one object; the individual books can only come from frames where no stack mask covers them). `higher_score`: higher score first, so of each nested pair the lower-scored mask goes whatever its size: a stack scored above its books removes them, below them the books remove the stack, and a stack between two books is removed by the better book while the worse book stays. It was added because SAM 3 returns many part-and-whole pairs (cc5237fd77 SAM 3, nested pairs after both NMS steps: 35,412 at score >= 0.05, 2,438 at 0.3, 141 at 0.5, 1 at 0.7; mostly books) that fusion turns into permanent duplicate objects.

All six settings are in the config hash, the detection key and the manifest, and are grid axes (a grid lifts once per setting; `segdet.min_score`, `segdet.containment_keep` etc.). For real segmenters both containment settings are always written to `manifest.config.segdet`, the hash and the detection key, defaults included; `manifest.segmentation.containment` (`keep`, `frac`) repeats them. (`containment_frac` with `containment_keep` `off` changes nothing in the masks but gives another run id.) Per-frame counts summed over the scene are in `manifest.segmentation.counts_total`: `n_stored`, `n_score`, `n_min_px`, `n_same_class_nms`, `n_masks` (handed to lifting), *new:* `n_containment_dropped` and `n_nested_pairs` (nested same-class pairs among the lifted masks, at `containment_frac`; the nesting that the step removes, or that stays under `off`). Frames: every frame with a stored npz, a COLMAP pose and a depth map. `frames_policy_eval = pose_rule` is accepted for real segmenters only as a declared analysis variant (see Frame policy below; report section 4.5), never in an operating point; `frames_policy_infer = pose_flag` works as for the oracle. `fusion_mode = oracle` is refused too. `kind` stays `pipeline` for iPhone depth. Labels are the vocabulary prompts (`configs/vocabulary.json`); the GT labels are mapped to the vocabulary classes (`gt_class_map`) in the scorer, the matching report and the association, and a GT thing whose label is not in the map is out of vocabulary: it can only be found class-agnostically and it is not in `recall_in_vocab`. The oracle keeps raw GT labels and no map.

Diagnostic GT instance of a mask (`segdet.diagnostic_instances`): the small GT thing with the largest pixel overlap with the mask in the rendered id map `<outputs>/visibility/<scene>_ids_depthres.npz`, if the overlap covers at least 10 % of the mask, else -1. It is stored in `Detection.instance_id` (so also in `detections.npz` and the `instance_ids` of fused objects) and used ONLY for FP origin, TP purity and the recall decomposition; fusion, association and relation never read it (a test erases the ids and compares `g_out`).

## Recall decomposition

Core table of every run, oracle included: `failures.json` -> `by_tau[tau].recall_decomposition` per seed, `summary.json` -> `failures[tau].recall_decomposition` pooled, and printed by `scripts/run_pipeline.py`. For each removed thing the FIRST stage where it is lost (class-aware, `per_removed`):

| stage (group) | meaning |
|---|---|
| `never_segmented` (a) | no 2D mask with this diagnostic instance in any used frame (after `min_score` and NMS; oracle: not visible). Frames excluded by `frames_policy_infer` do not count |
| `lost_in_lifting` (b) | masks exist, but no lifted detection survived cleaning |
| `fusion_filtered_by_k_support` (c) | detections exist, but no kept fused object has a view of it (its track failed the k / support filter, or was dropped for its size) |
| `fusion_all_views_rejected` (c) | it appears in a kept object only as rejected views |
| `fusion_merged_into_other_instance` (c) | it is in kept objects, but another instance dominates each of them (dominance: number of lifted detections of an instance in the frames of the object; ties to the lower id) |
| `association_absorbed_by_remaining` (d) | an object dominated by it exists, but every such object was matched to a remaining G' node, or held back by one |
| `association_wrong_class` (d) | not inserted with the right class, but a class-agnostic TP exists |
| `association_centroid_off` (d) | inserted, but no such object within tau |
| `association_other` (d) | e.g. taken by another thing in the one-to-one matching |
| `matched` (e) | a class-aware TP (checked first) |

Fields: `counts` and `counts_in_vocab` (all removed / in-vocabulary removed things per stage), `n_removed_in_vocab`, `per_removed`, `anchor_wrong_given_tp` (`n_tp`, `type_agnostic`, `type_aware`: TPs whose anchor is wrong, by the definitions of the scorer), `touching_same_class_merge` (`n_objects`: fused objects that hold several GT things of the same class whose GT boxes are closer than 3 cm; `objects`: object id -> instance pairs; `n_removed_in_them`; `removed_stage`: stage of those removed things). In `summary.json` the same pooled over seeds: `total_over_seeds`, `groups_over_seeds` (keys `a_never_segmented` ... `e_matched`), `total_in_vocab_over_seeds`, `groups_in_vocab_over_seeds`, `per_seed`, `per_seed_in_vocab`, `anchor_wrong_given_tp`, `touching_same_class_merge`. The older `failures.counts` causes (`not_visible`, `lost_in_cleaning`, ...) are unchanged.

## Support filter (`support.min_support`, greedy fusion only)

After fusion every object gets a support ratio = detected frames / frames in which it should have been visible (`support.py`: up to 64 object points are projected with the COLMAP pose and the depth intrinsics; a frame is expected if at least half of them are in front of the camera within 4 m, inside the image minus a 4 px border and not occluded by a depth map value more than 10 cm nearer; detected frames count as expected). Objects with `ratio < support.min_support` or fewer than `fusion.k` detected frames are dropped. `min_support` 0 (default) is off, but the ratios are still recorded in `fused_objects.json` and `summary.support`. Depth maps: those of `depth_source`, i.e. the iPhone depth for pipeline runs (`kind` = `pipeline`) and the rendered GT mesh depth for `depth_source = mesh` (kind `gt_geometry_reference`, which may use GT geometry); the mesh never enters a pipeline run. Detected frames are those of the kept views only, so a frame whose view was rejected by fusion counts as a miss when the object was expected there. The expected frames are the frames used by inference (pose and depth map available) minus those flagged by `frames_policy_infer`, which count neither as detected nor as expected. The thresholds `support.min_visible_fraction`, `occlusion_margin`, `max_range`, `border_px`, `sample_points` are config fields (grid axes `support.<field>`). The oracle fusion ceiling is not filtered. `min_support` was tuned on the three selection scenes (D-6) and frozen at 0.8 (SAM 3) and 0.2 (Grounding DINO + SAM 2.1), see `configs/frozen/`; the other support parameters were never varied on real masks.

## Object rules (`object_rules`, version 2, notebook 17)

Three rules, each off at 0 (the default). While all are off, the block is not in the config and nothing below is written.

| Setting (default) | Meaning |
|---|---|
| `bring_back_score` (0) | An object that the support filter rejected comes back if detected frames x support ratio is at least this value. Needs greedy fusion and `support.min_support` > 0, otherwise the config is refused |
| `bring_back_max_size` (0.5 m) | Only objects with a longest side below this come back |
| `copy_dist` (0.05 m), `copy_size_share` (0.5) | The best object comes back first. One does not come back if an accepted object of the same class has its centroid within the larger of `copy_dist` and `copy_size_share` x the smaller of the two longest sides |
| `max_size` (0) | Objects with a longest side of at least this are dropped before the association |
| `same_place_dist` (0) | An unmatched object is not inserted if a thing of another class that is still in G' has its centroid within this distance. Classes are compared as in the association |

The longest side is that of the stored box (`bbox_min`, `bbox_max`: 2nd to 98th percentile of the points). `configs/frozen/analysis/sam3_v2.json` is the frozen SAM 3 setting with 10, 0.65 m and 0.05 m.

## Evaluation scenes

The held-out scenes (`EVALUATION_SCENES` `0d2ee665be` and `9071e139d9`, and the part B sets `EXTENDED_EVALUATION_SCENES` and `HELD_OUT_B3_SCENES`) are guarded: a run on them needs the frozen-file clearance below. `scripts/run_pipeline.py` (and `pipeline.prepare` / `pipeline.run`) refuse a run on them unless `--frozen-config configs/frozen/<file>.json` (the file must exist under `configs/frozen/`) AND `--evaluation-run` are given; otherwise the script prints `evaluation guard: ...` to stderr and exits with code 4 before any input is read. A permitted run records the config file and its sha1 in `manifest.evaluation_clearance`.

## Frame policy (D-33)

`frames_policy_eval = pose_rule` (also accepted for real segmenters as a declared analysis variant for the depth-source analysis, D-6 amendment; never part of an operating point) drops the frames whose `depth_med_cm` in `<outputs>/pose_quality/<scene>.csv` is above 6 before lifting, so they produce no detections. `frames_policy_infer = pose_flag` keeps all detections but excludes the frames flagged by `<outputs>/pose_flags/<scene>.csv` (`max(rot_deg / 3, trans_cm / 10) > 1`) from fusion (`FusionParams.exclude_frames`, computed at run time; the oracle fusion honours it as well). A missing CSV stops the run with exit code 3 before anything is written. The visibility CSV and the recall bounds are not restricted to the kept frames, so `not_visible` and `visible_*` refer to all frames. The frames dropped or excluded are listed in `manifest.frames`; `frames_excluded_infer` holds only the flagged frames that were lifted, i.e. not already dropped by the evaluation rule (those are in `frames_dropped_eval`).

## Grids

`scripts/run_pipeline.py --grid '{"fusion.k": [2, 3, 4], "gate": [0.15, 0.25]}' --grid-name <name>` runs the product of the axes (paths: a top-level `PipelineConfig` field, or `fusion.` / `cleaning.` / `relation.` / `benchmark.` / `segdet.` / `support.` / `object_rules.` plus a field, e.g. `segdet.min_score`), in listed order, the last axis fastest. Every cell is a normal run directory with its own `run_id`, except that `detections.npz` is not copied into it: detections are lifted once per detection config (`detections_computed_for`) and stored once as `<outputs>/runs/<scene>_grid_<name>_detections/<8 hex digits of the sha1 of that config>.npz`, which `manifest.detections_file` of each cell points to. The grid file `<outputs>/runs/<scene>_grid_<name>.json` has `rule` (max mean class-aware F1 at tau 0.25; ties go to the earlier cell), `scene`, `kind`, `axes`, `base_config`, `detections_dir`, `n_detection_configs`, `rows` (per cell: `settings`, `f1`, `precision`, `recall`, `tp`, `fp`, `fn`, `fp_duplicate` as seed means at tau 0.25 class-aware, `n_objects`, `run_dir`) and `chosen` (one of the rows). *New:* each row also has `recall_in_vocab` (seed mean, class-aware, tau 0.25), `f1_per_seed` (`{seed: F1}`) and `n_detections`, so a three-scene rule can be evaluated from the grid files alone; the grid file has `memo` (`n_fusions`: fusion runs actually executed, `n_cells`).

*Memoisation (`pipeline.GridMemo`, one per detection config).* The result of every cell is identical to a plain run of that config (tests `test_grid_equals_plain_runs_cell_by_cell`, `test_grid_memo_*`). Fusion runs once per (fusion parameters other than `k`, excluded frames) with `k = 1`; `k` is applied afterwards by keeping the objects with `len(frames) >= k` in creation order and renumbering them 0, 1, ..., which is exactly what the last step of `fusion.fuse_detections` does (greedy fusion only; the oracle ceiling is run per cell). Support ratios are computed once per object of that `k = 1` set and support thresholds (lazily, only for objects that survive some cell's `k`); `min_support` and `k` are applied per cell. Association, relation, insertion and scoring run per cell. If a new `FusionParams` field is added, it is part of the fusion key automatically; if a new step were added after the `k` filter inside `fuse_detections`, `test_grid_memo_fuse_equals_plain_fuse_for_every_k_and_excluded_frames` fails.

## How to reproduce a run

`manifest.config` is the whole config: `pipeline.config_from_dict(manifest["config"])` rebuilds it, and `scripts/run_pipeline.py` reruns it (`just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene <scene> --depth iphone --fusion greedy ..."`). The frozen benchmark settings are in `configs/benchmark.json`.

For a real segmenter add `--segmenter sam3` (or `gdino_sam2`) and the `--min-score`, `--same-class-nms-iou`, `--cross-class-nms-iou`, `--min-mask-px` flags; the segmentation must be complete.
