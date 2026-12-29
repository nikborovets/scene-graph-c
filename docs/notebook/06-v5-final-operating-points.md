# v5: final operating points of both real segmenters (frozen)

- **Commits:** 47c98b4 (code), configs/frozen/{sam3,gdino_sam2}.json (frozen configs).
- **Grid snapshot:** the grids ran from snapshot `690ed9534f83-dirty`, which contained the same changes. The six final runs were repeated from the clean commit 47c98b4 (see *Reproduction*).
- **Script:** `scripts/run_pipeline.py --grid`.
- **Raw outputs**, on the GPU server under `$SGC_OUTPUTS/v5_scratch/`:
  - grids: `r4/o_g_<seg>_<scene>_<min_score>_<containment>/runs/<scene>_grid_g.json`;
  - final runs: `r4/o_fin_{base,pf,mesh}_<seg>_<scene>/runs/`;
  - prompt A/B: `g/`, `V/vab_*`;
  - vocabulary audit: `audit/`;
  - re-runs from the commit: `refreeze/`.
- **Scenes:** cc5237fd77 (development), acd95847c5, f9f95681fd (rule-check). The evaluation scenes were not run, loaded or scored. Their stored segmentations (from the overnight blind run) were checked only for completeness.
- **Compute:**
  - grids: 77.5 min wall time, 4 containers, CPU;
  - prompt A/B and the verifier's check: about 0.6 GPU-h on GPU 0.
- **Written by:**
  - Sonnet agents: G (Grounding DINO prompt A/B), M (cup/mug merge), R4 (regrid), and the vocabulary auditor.
  - Opus agent V verified everything against code and run files.

## Question
These are the final operating points of SAM 3 and Grounding DINO + SAM 2.1. They were chosen by the pre-declared three-scene rule after two fixes made before the freeze: scoring cup/mug as one class, and the Grounding DINO prompt layout.

## Hypothesis
Exploratory selection with a declared rule; no hypothesis.

## What was revised after seeing non-evaluation results
The vocabulary scoring and the Grounding DINO prompt format were revised after seeing results on non-evaluation scenes (notebook 05). The evaluation scenes stayed blind throughout.
- **cup/mug scored as one class:**
  - both sides: predictions before same-class NMS, and GT;
  - prompts unchanged; vocabulary version 2.
- **Synonym-map audit:** declared rules (D-2). Only cup/mug passed. "piano book" and "delivery bag" were added as GT subtypes; they occur in stretch scenes only.
- **Chunked Grounding DINO prompt:** tested by a declared A/B and **not adopted** (below).
- **Inference-side relation geometry and the rule-check GT audit:** see notebook 05 and the D-32 amendment.

## Result
**Grounding DINO: single joint prompt vs chunked prompts.** Mean box AP at IoU 0.5 over all vocabulary classes with GT, on 140 frames of the three scenes. Adoption needed C3 ≥ J + 0.02.

| Frames, GT, score ≥ | J (joint, 31 phrases) | C3 (chunks of 3) | C3A (chunks of 3 + anchors) |
|---|---|---|---|
| verifier's frames, GT graph, 0.1 | 0.530 | 0.522 | 0.483 |
| G's frames, GT graph, 0.1 | 0.529 | 0.508 | 0.466 |
| G's frames, CSV GT, 0.1 | 0.531 | 0.500 | 0.465 |
| G's frames, CSV GT, 0.05 | 0.550 | 0.502 | 0.480 |

- **Decision:** across all 8 combinations of frame set, GT definition and score floor, C3 − J ranges from −0.007 to −0.048, so J stays.
- **f9f95681fd alone:** C3 does win there (+0.09: cup 0.47 → 0.61, paper 0.41 → 0.55). The single-scene gains in notebook 05 are real, but they wash out when the three scenes are pooled.
- **Cost:** C3 produces about 4× more false positives per frame at score ≥ 0.2, and runs 6× slower.

**Selection** (rule verbatim in D-6; no extension):
- grids: SAM 3, 1,440 cells per scene; Grounding DINO + SAM 2.1, 1,200;
- the verifier's own implementation picks the same cells;
- grid cells equal plain runs byte for byte.

| Model | Frozen cell (score, containment, fuse_overlap, support, k, gate) | F1 cc / acd / f9f | Mean | Top mean in grid | Limitation |
|---|---|---|---|---|---|
| SAM 3 | 0.7, off, 0.1, 0.8, 3, 0.25 | 0.298 / 0.380 / 0.233 | 0.304 | 0.308 (k 8) | min_support on its upper edge, rising monotonically; k picked by tie-break |
| GDINO + SAM 2.1 | 0.4, off, 0.1, 0.2, 3, 0.15 | 0.498 / 0.441 / 0.153 | 0.364 | 0.373 (k 6) | k picked by tie-break over the k 6 edge; an in-vocabulary re-pick would take k 6 |

- **Other choices at the frozen cells:**
  - `pose_flag` loses to `all` for both models, by 0.043 and 0.012.
  - `box_min_views` 2 changes no F1.
  - Containment NMS has no effect at either frozen cell.
- **Mesh-depth reference** (not a result): SAM 3 0.299, GDINO 0.373.

**Final runs** (τ 0.25, class-aware, iPhone depth). F1 and anchor accuracy are seed means. TP/FP/FN and the 95 % Wilson intervals are pooled over 3 seeds; the seeds share removed things, so the intervals are optimistic.

| Model | Scene | F1 | P [95 % CI] | R [95 % CI] | in-vocab R | TP/FP/FN | Anchor acc. over removed (baseline) |
|---|---|---|---|---|---|---|---|
| SAM 3 | cc5237fd77 | 0.298 | 0.22 [0.12–0.36] | 0.48 [0.28–0.68] | 0.48 | 10/36/11 | 0.48 (0.00) |
| SAM 3 | acd95847c5 | 0.380 | 0.38 [0.23–0.56] | 0.41 [0.25–0.59] | 0.50 | 11/18/16 | 0.41 (0.19) |
| SAM 3 | f9f95681fd | 0.233 | 0.14 [0.08–0.24] | 0.67 [0.42–0.85] | 1.00 | 10/60/5 | 0.47 (0.00) |
| GDINO + SAM 2.1 | cc5237fd77 | 0.498 | 0.53 [0.32–0.73] | 0.48 [0.28–0.68] | 0.48 | 10/9/11 | 0.48 (0.05) |
| GDINO + SAM 2.1 | acd95847c5 | 0.441 | 0.44 [0.28–0.63] | 0.44 [0.28–0.63] | 0.57 | 12/15/15 | 0.44 (0.26) |
| GDINO + SAM 2.1 | f9f95681fd | 0.153 | 0.11 [0.04–0.25] | 0.27 [0.11–0.52] | 0.42 | 4/33/11 | 0.27 (0.00) |

Anchor accuracy is type-agnostic. It equals the type-aware figure in every run.

**Where removed things are lost** (pooled over 3 seeds, class-aware, τ 0.25; lifting is 0 everywhere):

| Model, scene | Removed | Never segmented | Fusion k/support | All views rejected | Merged into another | Wrong class | Matched | Anchor wrong given match |
|---|---|---|---|---|---|---|---|---|
| SAM 3 cc | 21 | 1 | 9 | 0 | 0 | 1 | 10 | 0 |
| SAM 3 acd | 27 | 1 | 12 | 1 | 1 | 1 | 11 | 0 |
| SAM 3 f9f | 15 | 1 | 4 | 0 | 0 | 0 | 10 | 3 (towels) |
| GDINO cc | 21 | 6 | 5 | 0 | 0 | 0 | 10 | 0 |
| GDINO acd | 27 | 10 | 5 | 0 | 0 | 0 | 12 | 0 |
| GDINO f9f | 15 | 9 | 1 | 0 | 0 | 1 | 4 | 0 |

- **Losses by stage:**
  - SAM 3 loses 25 of 63 removed things at the fusion k/support filter.
  - Grounding DINO + SAM 2.1 loses 25 of 63 at detection.
  - Association, the gate and the relation lose almost nothing.
- **Touching same-class merges:** 2 objects per seed for SAM 3 on cc5237fd77 (3 removed books inside them). None anywhere else.
- **Per-class recall:**
  - Box on cc5237fd77 is 0/4 for both models; power strip, monitor, telephone (SAM 3) and the f9f95681fd towels (GDINO) are also missed.
  - Cup is 3/3 for both models after the merge.

**Without the cup/mug merge** (sensitivity; the verifier's controlled run on the same code with the GT and prediction merge switched off):

| Model | cc / acd / f9f | Mean | With merge |
|---|---|---|---|
| SAM 3 | 0.298 / 0.314 / 0.169 | 0.260 | 0.304 |
| GDINO + SAM 2.1 | 0.498 / 0.441 / 0.037 | 0.326 | 0.364 |

## Reproduction from the commit
The six final runs were repeated from the clean commit 47c98b4 (`refreeze/o/runs/`). All 36 result files of each run are byte-identical to the regrid's final runs; only manifest.json and detections.npz were excluded from the comparison. The frozen files bind the config hash (d6dcbbcf, 3c2bf3a5) and the sha1 of `configs/vocabulary.json`. The evaluation guard refuses any other config, any CLI override or grid, and a changed vocabulary.

## Conclusion
- **Frozen operating points:**
  - SAM 3: three-scene mean F1 0.304 (per scene 0.23–0.38).
  - Grounding DINO + SAM 2.1: 0.364 (per scene 0.15–0.50).
- **The models fail in different places:**
  - SAM 3 detects more of the removed things: in-vocabulary recall is 1.00 on f9f95681fd. Its loss is at the fusion support filter, which also keeps its precision low.
  - Grounding DINO + SAM 2.1 has higher precision and misses things at detection.
- **Stated limitations:**
  - SAM 3's min_support sits on its upper edge.
  - Both picks depend on a declared tie-break (k).
  - About 21 removed things per scene cannot resolve differences of one or two TPs.
  - bag/backpack could not be tested.
  - Many fusion, support and cleaning parameters were never varied on real masks; the list is in D-6.
- **Next:** one run on the evaluation scenes with these files, after the author's sign-off.
