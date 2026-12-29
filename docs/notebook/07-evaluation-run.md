# Evaluation run on 0d2ee665be and 9071e139d9 with the frozen configs (one-shot)

- **Commit:** fed1adf. This is the freeze commit e19da6f plus one line in a private work log; the code is the 47c98b4 code.
- **Configs:** `configs/frozen/sam3.json` (d6dcbbcf) and `configs/frozen/gdino_sam2.json` (3c2bf3a5).
- **Script:** `scripts/run_pipeline.py --frozen-config configs/frozen/<seg>.json --evaluation-run`.
- **Raw outputs** (under `$SGC_OUTPUTS/`):
  - runs: `runs/{0d2ee665be,9071e139d9}_{sam3_iphone_d6dcbbcf,gdino_sam2_iphone_3c2bf3a5}/`;
  - launcher and log: `eval_v1/`;
  - post-hoc diagnostic: `eval_v1/diag/maxscore.{py,json}`.
- **Scenes:** the two evaluation scenes, run once. Their segmentations had been stored blind overnight and were complete: 418 and 544 frames.
- **Seeds and compute:** seeds 0–2; CPU, about 10 min; 0 GPU-h.
- **Approval:** the author approved the run on 2026-12-14, after a summary of the frozen settings.
- **Guard record:** each manifest records the evaluation clearance (frozen file and its sha1), the vocabulary sha1 and revision fed1adf.

## Question
How do the frozen operating points do on the two blind evaluation scenes, and where do the removed things get lost?

## Hypothesis
None was declared. These are held-out numbers for the operating points frozen in notebook 06.

## Setup
- The frozen configs were used without change; the guard refuses overrides.
- τ = 0.25, class-aware, iPhone depth, cup/mug scored as one class.
- About 25 % of small things are removed per seed: 12 per seed on 0d2ee665be and 23 on 9071e139d9.

## Result
F1 and anchor accuracy are seed means. P and R with 95 % Wilson intervals are pooled over the 3 seeds. The seeds share removed things, so the intervals are optimistic.

| Model | Scene | F1 | P [95 % CI] | R [95 % CI] | In-vocab R [95 % CI] | TP/FP/FN | Anchor acc. over removed (baseline) | Anchor acc. given match (baseline) |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | 0d2ee665be | 0.181 | 0.14 [0.08–0.25] | 0.25 [0.14–0.41] | 0.50 [0.29–0.71] | 9/54/27 | 0.14 (0.14) | 0.56 (0.64) |
| SAM 3 | 9071e139d9 | 0.188 | 0.21 [0.12–0.33] | 0.17 [0.10–0.28] | 0.20 [0.12–0.32] | 12/45/57 | 0.17 (0.06) | 1.00 (0.36) |
| GDINO + SAM 2.1 | 0d2ee665be | 0.226 | 0.28 [0.14–0.48] | 0.19 [0.10–0.35] | 0.39 [0.20–0.61] | 7/18/29 | 0.19 (0.11) | 1.00 (0.67) |
| GDINO + SAM 2.1 | 9071e139d9 | 0.101 | 0.40 [0.17–0.69] | 0.06 [0.02–0.14] | 0.07 [0.03–0.16] | 4/6/65 | 0.06 (0.06) | 1.00 (1.00) |

- **Mean F1 over the two scenes:**
  - SAM 3: 0.184, against 0.304 on the three selection scenes.
  - GDINO + SAM 2.1: 0.163, against 0.364.
- **Both models drop on held-out scenes.** Their order flips, but the intervals overlap widely.

**Where removed things are lost** (pooled over 3 seeds; lifting and all-views-rejected are 0 everywhere):

| Model, scene | Removed | Never segmented | Fusion k/support | Association (wrong class / centroid off / absorbed) | Matched |
|---|---|---|---|---|---|
| SAM 3 0d2 | 36 | 12 | 13 | 1 / 1 / 0 | 9 |
| SAM 3 9071 | 69 | 25 | 28 | 3 / 0 / 1 | 12 |
| GDINO 0d2 | 36 | 23 | 6 | 0 | 7 |
| GDINO 9071 | 69 | 65 | 0 | 0 | 4 |

- **Out-of-vocabulary things:** on 0d2ee665be, 18 of the 36 removed instances lie outside the vocabulary, e.g. cutting board, pan, kitchen utensil, scissors, toaster. Nearly all are never segmented, as intended.
- **In-vocabulary recall on 0d2ee665be:** 0.50 for SAM 3, 0.39 for GDINO.
- **FP origin:** mostly masks on no GT instance (SAM 3: 45 of 54 and 36 of 45; GDINO: all).

**Per-class recall:**

| Model, scene | Matched classes | Missed classes |
|---|---|---|
| SAM 3, 9071e139d9 | cup 7/12, kettle 4/4 | book 0/18, paper 1/24, picture 0/2 (wrong class) |
| GDINO, 9071e139d9 | kettle 4/4 | book 0/18, cup 0/12, paper 0/24 (all never segmented) |
| SAM 3, 0d2ee665be | trash can 3/3, mouse 2/2, keyboard 1/1, bag 1/1, bottle 1/2, cup 1/2 | box 0/3, kettle, speaker, book (all at the fusion filter) |

**Post-hoc diagnostic** (after the run, no tuning): for each removed in-vocabulary thing, the best score of a mask of its own class with IoU ≥ 0.5 at depth resolution, in any stored frame where the thing covers ≥ 50 depth pixels. *(Correction 2026-12-14: the ≥ 50 px condition was used by `maxscore.py` but missing from this sentence; found when `scripts/report_facts.py` reproduced the table.)*

- **9071e139d9: the removed things are seen in very few frames.** The median number of stored frames where a thing covers ≥ 50 depth pixels:

  | Class | Median frames | GDINO best score (median) | SAM 3 best score (median) | SAM 3 things with a mask ≥ 0.7 |
  |---|---|---|---|---|
  | book | 7 | 0.10 | 0.71 | 7 of 13 |
  | cup | 2 | 0.16 | 0.83 | 5 of 9 |
  | paper | 6 | 0.00 (max 0.08; no correct mask for 15 of 19) | 0.28 | 5 of 19 |

  - **GDINO:** its scores are below its frozen threshold of 0.4, so it never segments them.
  - **SAM 3:** it segments many of them confidently, but a thing seen in 2–7 frames rarely reaches k = 3 frames with support ratio ≥ 0.8.
  - This is the fusion support-filter loss from the selection scenes, but more severe here, because the things are seen in fewer frames.
- **0d2ee665be, GDINO:** for backpack, bag, book and speaker a correct mask exists, but its best score is 0.34–0.39, just under 0.4. This is the same joint-prompt score depression as in notebook 05.
- **0d2ee665be, SAM 3:** every in-vocabulary removed thing has a correct mask scored ≥ 0.9. All in-vocabulary losses are at the fusion filter or the association.
- **Anchors:** SAM 3 on 0d2ee665be is the only cell where pipeline anchors are wrong given a match: 0.56 against the baseline's 0.64, over 9 pooled TPs. These cases were not examined further.

## Conclusion
- **Held-out F1 is about 0.18 for SAM 3 and 0.16 for GDINO + SAM 2.1**, much lower than on the selection scenes (0.30 and 0.36). With 12–23 removed things per seed, neither difference between the models is resolvable.
- **The losses are the same two as on the selection scenes, larger:**
  - SAM 3 detects most in-vocabulary things confidently but loses them at the fusion k/support filter. On 9071e139d9 that filter costs most, because the removed books, cups and papers are seen in 2–7 frames.
  - GDINO + SAM 2.1 loses at detection, because its joint-prompt scores for these things sit below its frozen 0.4 threshold.
- **The relation stage is not the bottleneck:** given a match, anchors are right in three of four cells.
- **These numbers stand as the result.** No parameter was changed after this run.
- **Future work** (stated, not done): a visibility-aware support filter that accepts things seen in few frames, and a better-calibrated GDINO prompt or score.
