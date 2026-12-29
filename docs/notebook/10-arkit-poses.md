# The harder case: ARKit poses instead of COLMAP (part B1), exploratory

## Pre-declaration (2026-12-14)

This section is written and committed before any pipeline run with ARKit poses. It lists every run and every reported number.

Part B was approved by the author on 2026-12-14 through the coordinator, with this design. The frozen main results (notebooks 06–09) stand, and no frozen file changes.

### What changes

- **One change: the camera poses that inference uses.** Lifting and the support filter use ARKit's `aligned_pose` from `iphone/pose_intrinsic_imu.json` instead of the COLMAP pose of the same frame.
- **What stays the same:**
  - the same frames (the COLMAP frame ids);
  - the same stored masks;
  - iPhone depth;
  - the same fusion, association and relation settings.
- So every removed thing can be compared with itself, run against run.
- **Code:** `PipelineConfig.pose_source` ("colmap" | "arkit_aligned", default "colmap").
  - With the default, the config dict and every hash are unchanged (d6dcbbcf, 3c2bf3a5 and the analysis variants; a test checks this).
  - With "arkit_aligned", a frame without an ARKit pose would be dropped. The manifest records `n_colmap_poses` and `n_poses_used_source`.

### What the ARKit poses are, and are not

- **Raw `pose`:** the camera-to-world pose of ARKit's own tracker, in a gravity-aligned ARKit world of its own.
- **`aligned_pose`:** this is what is used here. ScanNet++ provides it already moved into the mesh frame.
  - V5 (notebook 01, Opus-verified) shows that `aligned_pose` is not one rigid transform of the raw poses. It equals the COLMAP pose exactly on 17–49 COLMAP frames per scene and is piecewise rigid between them.
  - So it is ARKit's relative motion, re-anchored to COLMAP at those keyframes. It is not an independent pose source.
  - On the anchor frames the two sources are identical. Between them, ARKit's drift and noise are what differ.
- **What this comparison measures:** how much the pipeline depends on COLMAP's per-frame refinement.
  - It does not measure a fully online system with no COLMAP at all.
  - That would need raw ARKit poses with an alignment that uses no COLMAP information. This is not done here.
- **The GT side is unchanged and still uses COLMAP:** the GT graph, the rendered GT id maps, the frames-visible counts, the visibility CSVs and the D-33 depth residuals of the reference.

### Runs

- **Variant files:** `configs/frozen/analysis/{sam3,gdino_sam2}_arkit.json`, with the single change `{"pose_source": "arkit_aligned"}` on each frozen operating point (config hashes f59bf989 for SAM 3 and 7b945720 for Grounding DINO + SAM 2.1) (`scripts/make_analysis_variant.py`, checked by the guard).
- **Scenes and seeds:**
  - all five scenes: selection cc5237fd77, acd95847c5, f9f95681fd and evaluation 0d2ee665be, 9071e139d9;
  - both models, 3 seeds;
  - the evaluation scenes with `--evaluation-run`.
- **Outputs:** `outputs/a10/runs/`.
- **Pairs:** each run is paired with the frozen main run of the same scene and model, under the same removal seeds. For the selection scenes that is `outputs/a8/o/runs`, and for the evaluation scenes `outputs/runs`.
- **Measurement only:** `scripts/pose_quality.py compute --pose-source arkit_aligned` measures each ARKit pose against the mesh with the D-33 depth residual (`depth_med_cm`). It writes `outputs/pose_quality/<scene>_arkit.csv`, a GT-side measurement only.

### Reported numbers

All at τ = 0.25 m, class-aware unless stated. Reported per model, for the selection scenes and the evaluation scenes separately, with no pooling across the two.

1. **Scores:**
   - recall, precision and F1 under each pose source, pooled over seeds;
   - TP, FP and FN;
   - anchor accuracy over removed things (type-agnostic).
2. **Paired recall difference (ARKit − COLMAP):**
   - the mean over (scene, seed) of the per-seed difference;
   - a paired bootstrap 95 % interval, 10,000 resamples with seed 0 (`analyse_comparisons.paired_recall`).
   - Read as "ARKit hurts" if the interval is below 0, "helps" if above 0, and "no detectable difference" otherwise.
3. **Centroid error:** at τ = 0.5 m, over (seed, thing) units matched under both sources, the median of the paired difference (ARKit − COLMAP), with a bootstrap 95 % interval.
4. **Pose difference per scene,** over the COLMAP frames, from `outputs/pose_flags/<scene>.csv` (`aligned_rot_deg`, `aligned_trans_cm`):
   - median, p90 and maximum of the rotation and translation between the two sources;
   - the number of frames where they agree exactly (rotation < 0.01°, translation < 0.1 cm).
5. **The D-33 bad-pose frames.** These are the frames whose COLMAP pose fails the D-33 rule (`depth_med_cm` > 6 in `outputs/pose_quality/<scene>.csv`). Per scene:
   - their number;
   - the median `depth_med_cm` under COLMAP and under ARKit on exactly those frames;
   - how many of them ARKit brings to ≤ 6 cm ("helps there").
   - **On all other frames:** how many ARKit pushes above 6 cm ("hurts there").
   - **On cc5237fd77** the same counts are given for the 47 frames verified pose-wrong by PnP (notebook 01).
6. **Thing-level link to those frames:**
   - removed (seed, thing) units are split by whether the thing is visible (≥ 50 depth-resolution px) in at least one D-33 frame among the stored frames;
   - the paired recall difference is given per group, with the count of units that flip (matched → missed, missed → matched).

### Not run

- **The single-view variant** (each object lifted from its one best-scoring frame) is not run. It needs a new fusion path, and the coordinator asked to skip it in that case.
- **Fusion with k = 1 and the support filter off** would be a configuration change, but it is not a single-view lift, so it is not offered in its place.

### If a bug is found

If a bug in the new pose-source path changes results, it is fixed and the ARKit runs are repeated once, with the fix recorded here. Nothing else is re-run or retuned.

## Results (2026-12-14)

### What ran

- 10 runs in `outputs/a10/runs/` (5 scenes × 2 models, 3 seeds each), all exit 0, from snapshot 965795b. Analysis: `scripts/analyse_poses.py` → `outputs/a10/poses.json`, copied to `docs/tables/poses.json`.
- Every ARKit run used all of its COLMAP frames (`n_poses_used_source == n_colmap_poses`: 583, 1029, 726, 418, 544). The script asserts this and that each config equals its main config except `pose_source`.
- **Review (Opus, adversarial, before the analysis was reported).** No bug that changes results in the pose-source path. Checked on real data: for every detection, the ARKit-run 3D points equal `T_arkit · T_colmap⁻¹` applied to the COLMAP-run points to within 5e-7 m (cc5237fd77 / SAM 3, 6771 detections; 0d2ee665be / GDINO, 311). So the masks and the cleaning are identical and only the pose differs. Hardening applied after the review, none of it changes a number here: the script now checks the pairing and the D-33 coverage, picks only finished runs, counts instance id 0 in frames-visible, and `PipelineConfig` refuses ARKit poses with a COLMAP-derived frame policy. The re-run of the analysis gives a byte-identical `poses.json`.

### 4. Pose difference per scene (aligned ARKit vs COLMAP, over the COLMAP frames)

| Scene | Frames | Rotation median / p90 / max, ° | Translation median / p90 / max, cm | Exact frames |
|---|---|---|---|---|
| cc5237fd77 | 583 | 0.33 / 1.36 / 17.8 | 1.0 / 4.8 / 32.5 | 23 |
| acd95847c5 | 1029 | 0.28 / 0.78 / 16.3 | 1.0 / 3.1 / 88.0 | 49 |
| f9f95681fd | 726 | 0.41 / 1.12 / 17.4 | 0.8 / 2.3 / 30.6 | 25 |
| 0d2ee665be | 418 | 0.39 / 1.46 / 6.7 | 1.4 / 4.4 / 24.9 | 17 |
| 9071e139d9 | 544 | 0.13 / 0.31 / 0.92 | 0.7 / 2.0 / 6.2 | 17 |

Typical differences are a few tenths of a degree and about 1 cm. The tails reach 6–18° and 25–88 cm in four scenes.

### 1–3. Scores, paired difference and centroids (τ = 0.25 m, class-aware, pooled over seeds)

| Model | Scenes | COLMAP R / P / F1 (TP/FP/FN) | ARKit R / P / F1 (TP/FP/FN) | Anchor over removed, COLMAP → ARKit | Paired ΔR, ARKit − COLMAP [95 % CI] | Reading | Δcentroid @0.5, cm [95 % CI] (n) |
|---|---|---|---|---|---|---|---|
| SAM 3 | selection | 0.492 / 0.214 / 0.298 (31/114/32) | 0.460 / 0.199 / 0.278 (29/117/34) | 0.444 → 0.413 | −0.028 [−0.072, +0.000] | no detectable difference | +0.20 [−0.01, +0.44] (29) |
| SAM 3 | evaluation | 0.200 / 0.175 / 0.187 (21/99/84) | 0.219 / 0.184 / 0.200 (23/102/82) | 0.162 → 0.171 | +0.021 [+0.000, +0.056] | no detectable difference | −0.09 [−0.14, +0.18] (23) |
| GDINO + SAM 2.1 | selection | 0.413 / 0.313 / 0.356 (26/57/37) | 0.381 / 0.279 / 0.322 (24/62/39) | 0.413 → 0.381 | −0.051 [−0.133, +0.016] | no detectable difference | +0.21 [−0.09, +0.26] (23) |
| GDINO + SAM 2.1 | evaluation | 0.105 / 0.314 / 0.157 (11/24/94) | 0.114 / 0.333 / 0.170 (12/24/93) | 0.105 → 0.086 | +0.014 [+0.000, +0.042] | no detectable difference | −0.05 [−0.15, +0.16] (11) |

- Three intervals touch 0 exactly (SAM 3 selection [−0.072, 0.000], SAM 3 evaluation [0.000, +0.056] and GDINO evaluation [0.000, +0.042]). By the declared strict rule ("below 0" / "above 0") all three read "no detectable difference". In plain words: for SAM 3 ARKit never helps on any selection (scene, seed), and on the evaluation scenes it never hurts either model, but neither direction is detectable.
- Per scene, the largest change is GDINO on f9f95681fd: 4 → 1 TP (recall 0.27 → 0.07). Every other scene moves by at most 2 TP. Per-scene rows are in `docs/tables/poses.json`.
- Centroid error of things matched under both sources changes by a fraction of a centimetre in the median, with every interval within ±0.5 cm.

### 5. The D-33 bad-pose frames

| Scene | D-33 frames (COLMAP > 6 cm) | Median depth residual on them, COLMAP → ARKit, cm | Brought to ≤ 6 cm by ARKit | Other frames | Pushed above 6 cm by ARKit | Median on other frames, COLMAP → ARKit, cm |
|---|---|---|---|---|---|---|
| cc5237fd77 | 81 | 8.9 → 8.5 | 21 | 502 | 2 | 2.2 → 2.3 |
| cc5237fd77, PnP-verified wrong (notebook 01) | 47 | 8.9 → 10.0 | 12 | 536 | 2 | 2.2 → 2.3 |
| acd95847c5 | 7 | 6.9 → 6.6 | 3 | 1022 | 6 | 1.3 → 1.5 |
| f9f95681fd | 3 | 7.5 → 2.6 | 3 | 723 | 1 | 1.4 → 1.4 |
| 0d2ee665be | 2 | 9.4 → 3.2 | 2 | 416 | 10 | 1.8 → 1.9 |
| 9071e139d9 | 19 | 6.4 → 6.4 | 1 | 525 | 5 | 2.5 → 2.6 |

- ARKit repairs some of COLMAP's bad frames: 27 of 91 on the selection scenes and 3 of 21 on the evaluation scenes. It breaks 9 of 2,247 good frames on the selection scenes and 15 of 941 on the evaluation scenes. On the remaining frames it is slightly worse (the median residual rises by 0.0–0.2 cm).
- On cc5237fd77, the scene with most bad poses, ARKit does not fix the problem. It repairs 21 of 81 D-33 frames, but on the 47 PnP-verified wrong frames the median residual gets worse (8.9 → 10.0 cm). This fits V5: `aligned_pose` is re-anchored to COLMAP, so it inherits COLMAP's errors near its anchor frames.

### 6. Things seen on D-33 frames (removed (seed, thing) units, pooled over scenes and seeds)

| Model | Scenes | Units seen on a D-33 frame: n, TP COLMAP → ARKit (lost / gained) | Other units: n, TP COLMAP → ARKit (lost / gained) |
|---|---|---|---|
| SAM 3 | selection | 39, 16 → 14 (2 / 0) | 24, 15 → 15 (0 / 0) |
| SAM 3 | evaluation | 18, 2 → 3 (0 / 1) | 87, 19 → 20 (0 / 1) |
| GDINO + SAM 2.1 | selection | 39, 17 → 18 (0 / 1) | 24, 9 → 6 (3 / 0) |
| GDINO + SAM 2.1 | evaluation | 18, 0 → 0 (0 / 0) | 87, 11 → 12 (0 / 1) |

At most 3 units flip in any cell. ARKit does not rescue the things seen on bad frames. The only notable change is among units *not* seen on bad frames: GDINO selection 9 → 6 TP, all three on f9f95681fd, a scene with only 3 D-33 frames.

### Reading

- **Swapping COLMAP poses for ARKit's aligned poses gives no detectable difference in recall or centroid error** for either model, on either scene set. Precision and anchor accuracy move by 0.01–0.03 pooled; no test was declared for them.
- **The intervals are wide:** they do not rule out recall losses of up to about 13 points (GDINO, selection), and both selection point estimates are negative.
- **This is not evidence that COLMAP is unnecessary.** `aligned_pose` is ARKit motion anchored to COLMAP keyframes (V5, `docs/decisions.md`). The test finds no detectable recall effect of COLMAP's per-frame refinement between those keyframes. That agrees with notebooks 07–08, where the losses happen at detection and fusion, not at lifting.
- **ARKit is no fix for the D-33 bad poses.** It repairs about a quarter of them (mostly on the selection scenes). On the evaluation scenes it breaks five times more good frames than it repairs bad ones. On the PnP-verified wrong frames of cc5237fd77 it is worse.
- **Exploratory:** this is one declared variant on five scenes. Nothing here changes the frozen configurations or the main results.

### Corrections after the verifier pass (2026-12-14)

An Opus verifier rechecked every number of this section against the run files. All numbers reproduced. These wordings were corrected above:
- three intervals touch 0, not two (GDINO evaluation as well); "never helps" holds for SAM 3 only;
- "no detectable difference" is limited to recall and centroid error, which have declared intervals; precision and anchor accuracy have point values only;
- the bad-frame totals are now given per scene set (the declaration forbids pooling across the sets), and "a third" became "about a quarter";
- the units-by-bad-frames reading now names the one notable change (GDINO, f9f95681fd);
- **the pre-declaration cites "V5 (notebook 01)" for the piecewise-rigid structure of `aligned_pose`.** Notebook 01 gives only the 17–49 exact frames. The piecewise-rigid finding is in the V5 row of `docs/decisions.md`. The pre-declaration text is left as committed.
