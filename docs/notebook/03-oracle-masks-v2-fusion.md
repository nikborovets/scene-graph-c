# Oracle-mask pipeline with fusion v2, frame policy and the second GT check, exploratory

- commit: see the commit that adds this file (code as run: REVISION `109f57185e13-dirty-…` plus the fusion v2 / reporting changes of that commit) · script: `scripts/run_pipeline.py` · config: `configs/benchmark.json` · raw: `$SGC_OUTPUTS/runs/` on the GPU server (grid files `cc5237fd77_grid_{dev1,policy,kedge,kedge2,final_a,final_b,final_c}.json`, `acd95847c5_grid_{kedge2,final_a}.json`, `f9f95681fd_grid_{kedge2,final_a}.json`)
- scenes: cc5237fd77 (development); acd95847c5 and f9f95681fd (rule-check); the evaluation scenes ran only through GT-graph rebuilds and crops, with no pipeline run · seeds 0, 1, 2 (21 removed things on cc5237fd77) · wall-clock ≈ 12 s per run, 7 min 42 s for the 36-cell grid, all on CPU · GPU hours 0
- written by Sonnet agents (fusion, reporting, runs) and an Opus agent (GT check); checked by an Opus verifier. The verifier reproduced every number, re-fused the final run to identical output, and ran a leakage perturbation: removed things' mesh moved 50 m, GT nodes moved, instance ids erased, and `g_out` stayed identical for all seeds.

## Question
Does robust object geometry (view rejection, connected-component filter, percentile box, post-merge) fix the fragmentation and box inflation that v1 showed with perfect masks? Does the GT-free pose flag help inference? Do the hand-corrected evaluation GT graphs hold up when all remaining things without an edge are checked?

## Hypothesis
Exploratory.

## Setup
- Fusion v2 (`fusion.py`; the rules are in D-9): 3 cm point-overlap matching, geometric-median view rejection, largest 3 cm voxel component, 2–98 % box, post-merge per class, k counted in distinct frames.
- Reporting: `kind` (pipeline / gt_geometry_reference), pooled TP/FP/FN with Wilson intervals (optimistic, seeds overlap), TP purity, FP origin next to the scorer's duplicate/fragment/other split, and the duplicate gate fixed at 0.25 m.
- Frame policy (D-33): eval `all` | `pose_rule` (median |iPhone − mesh| > 6 cm); infer `all` | `pose_flag` (COLMAP vs raw ARKit, score > 1).
- Development grid, one rule (max class-aware F1 at τ = 0.25 m): k ∈ {2, 3, 4}, g ∈ {0.15, 0.25}, fuse_overlap ∈ {0.15, 0.25, 0.4}, merge_iou ∈ {0.2, 0.3}. Pick: k = 4, g = 0.15, fuse_overlap = 0.4, merge_iou = 0.2, 0.005 F1 above the next cell. k is on the grid edge.
- Reproduce the grid: `just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene cc5237fd77 --frames-policy-eval all --frames-policy-infer all --grid '{\"fusion.k\":[2,3,4],\"gate\":[0.15,0.25],\"fusion.fuse_overlap\":[0.15,0.25,0.4],\"fusion.merge_iou\":[0.2,0.3]}' --grid-name dev1"`

## Result
Class-aware, τ = 0.25 m, mean over 3 seeds; CIs are Wilson 95 % on pooled counts. Grid setting, infer `pose_flag`:

| run | kind | eval | objects | P | R | F1 | P CI | R CI | anchor acc. over TP | baseline |
|---|---|---|---|---|---|---|---|---|---|---|
| cc iPhone, greedy | pipeline | all | 54 | 0.153 | 0.810 | 0.257 | 0.10–0.23 | 0.60–0.92 | 0.944 | 0.300 |
| cc iPhone, greedy | pipeline | pose_rule | 50 | 0.172 | 0.810 | 0.283 | 0.11–0.26 | 0.60–0.92 | 0.944 | 0.300 |
| cc iPhone, oracle fusion | pipeline | all | 28 | 0.843 | 1.000 | 0.914 | 0.65–0.94 | 0.85–1.00 | 0.762 | 0.238 |
| cc mesh depth | gt_geometry_reference | all | 24 | 0.841 | 0.762 | 0.799 | 0.62–0.95 | 0.55–0.89 | 1.000 | 0.322 |
| cc mesh depth | gt_geometry_reference | pose_rule | 23 | 1.000 | 0.762 | 0.863 | 0.81–1.00 | 0.55–0.89 | 1.000 | 0.322 |
| acd iPhone, greedy | pipeline | all | 106 | 0.114 | 1.000 | 0.205 | 0.08–0.16 | 0.88–1.00 | 0.481 | 0.519 |
| f9f iPhone, greedy | pipeline | all | 24 | 0.537 | 0.933 | 0.681 | 0.36–0.71 | 0.70–0.99 | 0.717 | 0.200 |

- **Geometry improves, F1 does not (at k = 4).** On cc5237fd77 the mean centroid error drops from 0.118 to 0.067 m. Objects per thing drop from 3.4 to 2.3, and the median box/GT volume from 3.05 to 1.30. F1 stays at 0.24–0.26 because small fragments of remaining things survive k = 4: FP origin is 64 of 94 extra parts of remaining things, 15 merged instances and 15 extra parts of removed things.
- **k is the only axis that matters, and the grid stopped too early.** A post-hoc sweep (gate 0.15, fuse_overlap 0.4, not part of the rule) gives F1 0.33 / 0.51 / 0.67 / 0.76 / 0.82 at k = 5 / 8 / 12 / 16 / 24. Recall stays at 0.762 throughout. acd95847c5 reaches 0.62 at k = 24, and f9f95681fd 0.96 from k = 12 on. With oracle masks every visible instance is detected in every frame, so a large k is cheap here. It says little about real segmenters, and k is counted in frames, which depend on scene length.
- **Pose flag (inference).** `pose_flag` beats `all` by 0.015 F1 at k = 4, that is 1 TP of 21 pooled. It is provisional (D-33). `pose_rule` (evaluation) cuts FP from 94 to 82 pooled on cc5237fd77, and all FP of the mesh reference. It barely changes the two rule-check scenes (7 and 3 frames dropped).
- **Anchor accuracy over TP is not comparable between runs,** because each run has a different TP set: 0.944 for greedy against 0.762 for the oracle-fusion ceiling does not mean greedy anchors better. Over all removed things it is 16/21 = 0.762 in all five cc5237fd77 runs, against 5/21 for the trivial baseline. Compare runs on the "over removed" number. (Noted by the visualizer session.)
- **Recall bound** is 1.0 at every visibility stage in all runs. All FN on cc5237fd77 are absorbed by association with remaining things (3) or have the wrong class (1).
- **acd95847c5 anchor accuracy (0.48) is below the trivial baseline (0.52),** and 6 of 27 TPs are impure. Not investigated yet.

Verifier findings on fusion v2 (design, not bugs):
- Touching same-class things merge through the 3 cm overlap rule (567 overlap joins into another instance's track against 39 by distance). Five standing books become one object of 915 detections; 7 of 54 objects hold several instances. `fuse_dist = 0` does not fix it.
- One straddling view can chain two objects before rejection has 3 views.
- View rejection keeps about 87 % of bad views and rejects some complete views of large objects (computer tower: 16 of 20 rejected views were good), because it is centroid-based and 10 cm is the binding threshold.
- `merge_iou` never fires (0 IoU-only merges).

Second GT check on the evaluation scenes (D-3):
- All 14 remaining things without an edge are correct.
- In a random sample of things with an edge, 19 of 20 are correct; the error is 0d2ee665be obj_19, tongs on a hook, attached by `near_plane`.
- The two uncertain cases are resolved by the D-32 conventions.
- Over both rounds the rule agrees on 51/64 (0.80, 0.68–0.88), and 13 corrections are applied. The verifier agreed with all 8 verdicts it re-judged.

## Conclusion
Robust geometry fixed box inflation and halved the centroid error, but fusion v2 is not ready to freeze: touching same-class things merge, and the fragment count is controlled only by an absolute frame count k. The next fusion version (v3) should do three things. First, forbid two detections of the same frame from joining one object, and two objects seen together in a frame from post-merging. Second, reject views by point distance instead of centroid distance. Third, replace the absolute k by a support ratio over the frames where the object should be visible (poses and iPhone depth only). k and the thresholds are then set on the development scene with the real segmenter output, not with oracle masks. The evaluation GT is final for now: all things without an edge have been checked, and about 4 wrong edges may remain among the 75 unchecked things with an edge.
