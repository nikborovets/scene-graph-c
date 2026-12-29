# Fusion v3 and the first real-segmenter runs on three non-evaluation scenes, exploratory

- commit: 99583b3 (code as run: REVISION `abb96d3f09de-dirty-04d1d759c7d8`; the verifier checked that the run snapshot equals the committed tree for every file under `src/`, `scripts/` and `configs/`) · script: `scripts/run_pipeline.py`, grid driver `/outputs/v3_scratch/r2/gridrun.py` (it memoises fusion and the support ratio across cells; checked equal to plain runs) · raw: `$SGC_OUTPUTS/v3_scratch/r2/` on the GPU server (grid JSONs `o_<job>/runs/<scene>_grid_<job>.json`, final runs `o_fin_{orc,s3,gd}_{cc,acd,f9f}/runs/`)
- scenes: cc5237fd77 (development); acd95847c5 and f9f95681fd (rule-check). The evaluation scenes were not run, loaded or scored; the pipeline now refuses them without a frozen config. Seeds 0, 1, 2 · CPU only, about 4 h of grids on the GPU server · GPU hours 0 (segmentation was precomputed, see `docs/ai_usage.md`)
- written by Sonnet agents (fusion v3, segmenter path, integration, grids). Two Opus verifiers checked the work: one tried to break the geometry, the other checked the segmenter path, the scorer classes, the guard and every number. Every reported number re-derives exactly from the run files. Leakage tests pass: with instance ids erased and removed things' mesh and nodes moved 50 m, `g_out` is identical, also for SAM 3.

## Question
Where do the two real segmenters lose removed things, stage by stage? How do fusion v3 and the GT-free support ratio change the oracle-mask result? Which operating points does the pre-declared three-scene rule (D-6, amended) choose?

## Hypothesis
Exploratory.

## Setup
- **Fusion v3** (`fusion.py`):
  - Frame exclusivity: per frame, one-to-one Hungarian assignment of that frame's detections to tracks.
  - Two tracks seen in a common frame never post-merge.
  - Point-based view rejection: a view is rejected if more than 50 % of its points lie more than 5 cm from the other kept views (only with ≥ 3 views).
  - `merge_iou` is off.
- **Support ratio** (`support.py`): detected frames over expected-visible frames. A frame counts as expected when at least 50 % of 64 sampled object points project inside the image, lie within 4 m and are not occluded by more than 10 cm in the iPhone depth. Only COLMAP poses and iPhone depth are used. Objects need ≥ k frames and ratio ≥ `min_support`.
- **Real segmenters** (`segdet.py`): stored masks (score ≥ 0.05, both configurations) go through:
  - a score threshold;
  - downsampling to depth resolution, identical to the oracle path;
  - a 20 px minimum mask size;
  - same-class mask NMS at IoU 0.5, then cross-class NMS at 0.7.

  Class-aware matching compares vocabulary classes on both sides. Recall is also reported over in-vocabulary removed things.
- **Rule** (declared before results): mean over seeds of class-aware F1 at τ = 0.25 m per scene. The pick is the highest three-scene mean; among cells within 0.01 of it, the smallest worst-case shortfall from each scene's best; ties go to the earlier cell. One extension per edge axis. F1 uses recall over all removed things; a re-pick with in-vocabulary recall gives the same cells.
- **Grids:**
  - oracle: 288 cells after extension;
  - SAM 3: 324;
  - Grounding DINO + SAM 2.1: 225.

## Result
**Chosen cells** (iPhone depth, inference frames `all`):

| model | score ≥ | min_support | k | gate | F1 cc / acd / f9f | mean | note |
|---|---|---|---|---|---|---|---|
| oracle masks | – | 0.4 | 8 | 0.25 | 0.933 / 0.947 / 1.000 | 0.960 | k still on the edge; 16 cells tie; not transferable |
| SAM 3 | 0.7 | 0.5 | 4 | 0.15 | 0.140 / 0.337 / 0.173 | 0.217 | score, support and k all still on the edge after the extension |
| Grounding DINO + SAM 2.1 | 0.4 | 0.2 | 3 | 0.15 | 0.498 / 0.441 / 0.037 | 0.326 | interior on every axis |

- **Fusion v3 at the v2 setting** (oracle, k = 4, support filter off): cc 0.36 vs 0.26 for v2, acd 0.25 vs 0.21, f9f 0.71 vs 0.68.
- **Support ratio:** with it, oracle masks reach 0.93–1.0. That is an oracle-mask number and does not transfer.
- **Pose flag (D-33):** at every chosen cell, `all` wins or ties over `pose_flag`. SAM 3: 0.2165 vs 0.2119. The flag is not used for the real segmenters.

**Where removed things are lost** (pooled over 3 seeds; class-aware, τ = 0.25 m):

| model | scene | removed | never segmented | lifting | fusion: k / support filter | fusion: merged into another | association | matched | anchor wrong given match |
|---|---|---|---|---|---|---|---|---|---|
| oracle | cc | 21 | 0 | 0 | 0 | 0 | 0 | 21 | 0 |
| oracle | acd | 27 | 0 | 0 | 0 | 0 | 0 | 27 | 13 |
| oracle | f9f | 15 | 0 | 0 | 0 | 0 | 0 | 15 | 6 |
| SAM 3 | cc | 21 | 1 | 0 | 5 | 2 | 1 (gate) | 12 | 0 |
| SAM 3 | acd | 27 | 1 | 0 | 8 | 1 | 3 (class) | 14 | 6 |
| SAM 3 | f9f | 15 | 1 | 0 | 4 | 0 | 0 | 10 | 3 |
| GDINO+SAM2.1 | cc | 21 | 6 | 0 | 5 | 0 | 0 | 10 | 1 |
| GDINO+SAM2.1 | acd | 27 | 10 | 0 | 5 | 0 | 0 | 12 | 5 |
| GDINO+SAM2.1 | f9f | 15 | 9 | 0 | 1 | 0 | 4 (class) | 1 | 0 |

- **Totals and precision** (P / R / F1; pooled TP / FP):
  - SAM 3: cc 0.08 / 0.57 / 0.14 (12 / 138); acd 0.25 / 0.52 / 0.34 (14 / 41); f9f 0.10 / 0.67 / 0.17 (10 / 90).
  - Grounding DINO + SAM 2.1: cc 0.52 / 0.48 / 0.50 (10 / 9); acd 0.44 / 0.44 / 0.44 (12 / 15); f9f 0.03 / 0.07 / 0.04 (1 / 36).
- **Recall over in-vocabulary removed things:**
  - SAM 3: 0.57 / 0.65 / 1.00 (cc / acd / f9f).
  - Grounding DINO + SAM 2.1: 0.48 / 0.57 / 0.08.
- **Where each model loses:**
  - SAM 3 loses at the fusion filter: 17 of 63 removed things. Its precision is low: most FPs are duplicate objects of one thing, or masks on no GT thing.
  - Grounding DINO + SAM 2.1 loses at detection: 25 of 63 never segmented. On f9f95681fd it finds 0 of 3 cups and 0 of 3 towels, which SAM 3 finds 3/3 each.
  - Box (0/4 on cc for both) and power strip (0/3 on acd for both) are never found. Things outside the vocabulary are never matched class-aware, as intended.
- **Anchors:** with oracle masks on acd95847c5, the anchor is wrong for 13 of 27 matched things. That equals the trivial baseline, so the relation stage has a problem on that scene that the masks do not explain. Not yet diagnosed.
- **Named failure category, touching same-class merge:**
  - oracle masks on cc: 6 objects per seed;
  - SAM 3 on cc: 5 per seed;
  - Grounding DINO + SAM 2.1: none, because it does not detect those books.

**Verifier findings that change what to do next:**
- **IMPORTANT, SAM 3 part + whole masks.** On cc5237fd77 there are 9,063 same-frame, same-class nested mask pairs, 8,859 of them books, with a median size ratio of 0.38. Frame exclusivity puts the part in its own track, and the co-visibility guard then forbids merging it back. About 100 extra same-instance objects survive `min_support` 0.3. The current IoU NMS does not catch nested pairs. This is a large part of SAM 3's FP.
  > **Correction (2026-12-14, notebook 05).** The 9,063 figure does not reproduce. The v4 verifier counted nested pairs at containment 0.8 on cc5237fd77 SAM 3 at every threshold. After both NMS steps: 35,412 at score ≥ 0.05, 2,438 at 0.3, 141 at 0.5, 1 at 0.7, 0 at 0.8. The finding holds qualitatively at low thresholds. At the thresholds the selection rule chooses (≥ 0.7) there is almost nothing to contain, so "a large part of SAM 3's FP" is not supported there. The text above is left as written.
- **View rejection:** it removes only 4 % of bad views. A mask that bleeds contiguously onto the table is not cut, and one such view can widen the box. Building the box only from voxels seen by ≥ 2 views shrinks the p90 volume ratio from 4.8 to 2.0. Worth an ablation; not adopted.
- **Book stacks:** a stack mask in early frames inflates one book permanently and duplicates the other. Remains open.
- **Speed:** fusion v3 is about 7× slower than v2 (90 s for oracle masks on cc, 4–10 min for SAM 3).
- **Process:** `fuse_overlap` 0.1 for the real-segmenter grids came from a tie on oracle masks and was never varied on real masks. Several defaults (NMS 0.5 / 0.7, 20 px, the support sub-parameters) were never tuned and must be stated in the frozen config.
- **Guard:** it originally accepted any file under `configs/frozen/`. It now binds the run to the frozen config's hash and refuses CLI overrides, seeds and grids (commit 99583b3).

## Conclusion
- The stage that loses most differs by model: SAM 3 loses at fusion (duplicate part masks, then an aggressive support filter), Grounding DINO + SAM 2.1 at detection.
- The operating points are **not frozen**:
  - SAM 3's chosen cell sits on three grid edges.
  - Its nested-mask duplicates are a fixable design issue, and fixing them changes its detections, so its grid must run again anyway.
  - Grounding DINO + SAM 2.1's f9f95681fd failure needs a look before its pick is trusted.
- Next iteration, aimed at the real-mask losses (the coordinator's time-box: no more oracle-only fusion tuning):
  - containment NMS for nested same-class masks, as an axis;
  - a full SAM 3 regrid with ranges declared in advance to cover the old edges;
  - `fuse_overlap` as an axis on real masks;
  - a diagnosis of Grounding DINO + SAM 2.1 on f9f95681fd and of the acd95847c5 anchors.
