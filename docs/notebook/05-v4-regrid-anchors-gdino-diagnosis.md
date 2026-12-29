# v4: containment NMS, faster fusion, anchor fix, Grounding DINO diagnosis and the three-scene regrid (exploratory)

- **Commits:** bb24696 for the code; 6f8cc3c and 70601ae for the relation fix and the GT audit. The regrid ran from the snapshot `70601ae1dc87-dirty-3b59e0c0c617`, which contains everything later committed in bb24696. The verifier checked with `rsync -c` that src/, scripts/, configs/, tests/ and gt_corrections/ matched the working tree.
- **Script:** `scripts/run_pipeline.py --grid`, memoised.
- **Raw outputs:** `$SGC_OUTPUTS/v4_scratch/` on the GPU server.
  - R3 grids: `r3/o_g_<seg>_<scene>_<min_score>_<containment>/runs/<scene>_grid_g.json`.
  - Final runs: `r3/o_fin_{base,pf,mesh}_<seg>_<scene>/runs/`.
  - Diagnoses and verifier: `c1/`, `c2/`, `V/`.
  - Candidate configs: `frozen_candidates/`.
- **Scenes:** cc5237fd77 (development), acd95847c5 and f9f95681fd (rule-check). The evaluation scenes were not run, loaded or scored.
- **Compute:**
  - CPU: about 1.5 h of grid wall time, 4 containers.
  - GPU: about 0.5 GPU-h on GPU 0 for C1's short prompt tests.
- **Written by:**
  - Sonnet agents A (containment NMS, grid memoisation), B (fusion speed, multi-view box), C1 (detection misses) and R3 (regrid).
  - Opus agents C2 (anchors, rule-check GT audit) and V (verifier). V checked against code and run files, not the reports.

## Question
- Where do the anchor errors seen with oracle masks come from?
- Do nested SAM 3 masks, slow fusion and the edge-bound SAM 3 pick of notebook 04 change once fixed?
- Is Grounding DINO's failure on f9f95681fd a real detection limit?

## Hypothesis
Exploratory.

## Setup
- **Containment NMS** (`segdet.containment_keep` = off / larger / higher_score, `containment_frac` 0.8). It is a grid axis.
- **Fusion speed-up:** the exact rule is unchanged.
- **`box_min_views`:** default 1; used only as an ablation.
- **Inference-side relation geometry:** a 5–95 % point clip and a 5 cm plane tolerance (D-32 amendment).
- **Rule-check GT audit:** f9f95681fd towels obj_27 and obj_28 were corrected to "on obj_10".
- **Selection rule:** the D-6 three-scene rule. This was the last tuning round, so by the coordinator's steer no grid axis was extended (see *Deviation*).
- **Grids:**
  - SAM 3: 1,440 cells per scene. Axes: min_score 0.5–0.9, containment × 3, fuse_overlap {0.1, 0.25}, min_support 0.3–0.8, k {3, 4, 6, 8}, gate {0.15, 0.25}.
  - Grounding DINO + SAM 2.1: 960 cells per scene. Axes: min_score {0.25, 0.3, 0.4, 0.5}, min_support 0.1–0.5, k {2, 3, 4, 6}; containment, fuse_overlap and gate as for SAM 3.

## Result
**Anchors** (C2, Opus). With oracle masks, the 19 wrong anchors all come from iPhone-depth geometry. No GT edge or candidate-set difference is involved.
- With GT vertices, inference reproduces 27/27 and 15/15 GT edges.
- The GT audit viewed all 58 things of acd95847c5 and f9f95681fd and found 2 wrong edges (the towels).
- With the clip and tolerance, oracle-mask anchor accuracy over removed things rises:
  - acd95847c5: 14/27 → 25/27 (trivial baseline 14/27);
  - f9f95681fd: 6/15 → 12/15 (baseline 0/15 after the towel correction; 12/15 is also the mesh ceiling).
- The values were picked from 7 counterfactual variants on the three scenes.

**Fusion speed** (B). The exact rule now uses one coverage index per track instead of pairwise KD-tree queries.

| Detections | Before | After | Speed-up |
|---|---|---|---|
| cc5237fd77, oracle masks | 76 s | 17 s | 4.4× |
| acd95847c5, SAM 3 | 212 s | 37 s | 5.7× |

V re-checked the outputs against commit 99583b3 on four detection sets: no object differs.

**`box_min_views` 2** (3 cm cells). On cc5237fd77 oracle masks, the median box-volume ratio goes from 1.25 to 1.03 and p90 from 4.8 to 3.9. The median IoU does not improve. At the chosen cells it changes no F1. Not adopted.

**Containment NMS.** At the chosen thresholds there is nothing to contain.

| min_score | Nested same-class pairs after NMS (cc5237fd77, SAM 3) |
|---|---|
| 0.05 | 35,412 |
| 0.3 | 2,438 |
| 0.7 | 1 |
| 0.8 | 0 |

- The "9,063 pairs" quoted in notebook 04 does not reproduce at any threshold.
- Containment changes F1 only at min_score ≤ 0.6 for SAM 3 and ≤ 0.3 for Grounding DINO + SAM 2.1. It never touches the chosen cells.
- Both options also drop masks of different objects by design. On cc5237fd77 at score 0.3, `larger` dropped 55 of 2,275 and `higher_score` 13 of 868.

**Chosen cells** (class-aware F1 at τ 0.25, seed means):

| Model | Cell (score, containment, fuse_overlap, support, k, gate) | cc / acd / f9f | Mean | Notebook 04 |
|---|---|---|---|---|
| SAM 3 | 0.8, off, 0.1, 0.6, 8, 0.25 | 0.222 / 0.352 / 0.211 | 0.262 | 0.217 |
| GDINO + SAM 2.1 | 0.4, off, 0.1, 0.2, 3, 0.15 | 0.498 / 0.441 / 0.037 | 0.326 | 0.326 |

- **SAM 3:** k 8 is on the upper edge. V ran a partial k extension to 10 and 12 and the pick did not change. The pick beats the top-mean cell (0.2695) by 0.0013 in worst-case shortfall, so it is fragile.
- **Grounding DINO + SAM 2.1:** the pick ties on shortfall with cells of higher mean at k 6, the edge, and wins by the earlier-cell rule. A re-pick with in-vocabulary recall moves k to 6.
- **Frame policy:** `pose_flag` loses to `all` for both models, by 0.016 and 0.012.

**Core table at the chosen cells** (pooled over 3 seeds):

| Model, scene | Removed | Never segmented | Fusion k/support | Association | Wrong class | Matched | Anchor wrong given match |
|---|---|---|---|---|---|---|---|
| SAM 3 cc | 21 | 1 | 13 | 0 | 1 | 6 | 0 |
| SAM 3 acd | 27 | 2 | 11 | 1 | 2 | 11 | 0 |
| SAM 3 f9f | 15 | 2 | 3 | 0 | 0 | 10 | 3 (towels) |
| GDINO cc | 21 | 6 | 5 | 0 | 0 | 10 | 0 |
| GDINO acd | 27 | 10 | 5 | 0 | 0 | 12 | 0 |
| GDINO f9f | 15 | 9 | 1 | 0 | 4 | 1 | 0 |

- **Anchors:** accuracy over all removed things is above the trivial baseline everywhere.
  - SAM 3 cc 0.29 vs 0.00; GDINO acd 0.44 vs 0.26.
  - Given a match, it is wrong only for the 3 f9f95681fd towels, which the rule cannot reach.
- **Touching same-class merges:** zero objects in all six runs at these thresholds.

**Grounding DINO on f9f95681fd** (C1; V reproduced the GDINO numbers). Most things are seen; the failure is in scoring and labels.
- **Cup:** labelled "mug" in 131 of 148 frames, so the class-aware scorer rejects it.
- **Towel and paper:** masked well (IoU 0.75–0.95), but the scores sit at 0.1–0.4 under the 31-phrase joint prompt.
- **Ruled out:** token truncation (the prompt is 70 of 256 tokens) and class order.
- **Chunked prompts of 3 classes raise box AP:** cup 0.20 → 0.51, paper 0.40 → 0.54, box 0.19 → 0.36. Towel and power strip do not improve.
- **"Dish towel" wording:** raises Grounding DINO towel AP from 0.45 to 0.88. The evidence is 2 instances in 1 scene.
- **Box and power strip:** SAM 3 detects them, and its loss there is the fusion filter.

## Conclusion
- The relation stage is no longer the bottleneck: the remaining anchor errors are recall.
- **SAM 3** loses most at the fusion k/support filter: 27 of 63 removed things.
- **Grounding DINO + SAM 2.1** loses most at detection, and on f9f95681fd that comes partly from its prompt layout and the cup/mug label split. Freezing it now would lock that artefact in.
- **Decisions before the freeze** (D-2 amendment, orchestrator):
  - cup and mug are scored as one class for both models and the GT, with prompts unchanged;
  - Grounding DINO's chunked prompt is adopted only if it wins a declared A/B over all vocabulary classes;
  - the "towel" prompt stays.
- The final regrid (v5) follows these decisions. It is notebook 06.

## Deviation
- The D-6 amendment says a chosen value on a grid edge "extends that axis once". On the coordinator's steer (one last round, no chasing of one or two TPs), R3 did not extend.
- V's partial k extension (k 10 and 12) does not change the SAM 3 pick.
- Recorded in D-6.
