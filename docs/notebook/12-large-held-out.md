# Large held-out set: rule GT, not audited (part B3), exploratory

## Pre-declaration (2026-12-14)

This section is written and committed before any segmentation or pipeline run on these scenes. It lists every step and every reported number.

The author asked, through the coordinator, to segment more of the downloaded scenes blind and run the frozen configs on them, on GPUs 0–2 overnight.

### What stays

- **The primary result stays.** The two evaluation scenes (notebook 07) remain the primary held-out result, and notebook 11 is the second block.
- **A third block.** These scenes are reported as a third block, "large held-out set, rule GT, not audited", and never pooled into the primary result.
- **Nothing changes:** no config, the thing definition (D-2), the size groups and the vocabulary all stay as frozen.

### The scenes and their order

- **Which scenes:** the 40 scenes of `nvs_sem_val` that are neither selection, evaluation nor extended held-out scenes. All 40 are complete on disk (RGB, depth, COLMAP, ARKit poses, mesh, annotation).
- **Their order:** fixed before launch in `configs/held_out_b3.json`: `sorted(scenes)` permuted by `numpy.random.default_rng(20261215)`. A test checks the order and the guard.
- **Processing:** scenes are processed in this order.
- **What the report includes:** exactly the prefix of the order whose scenes are complete (segmentation, GT graph and both runs) at the cutoff, 2026-12-15 09:00 MSK. A scene that fails is reported as failed with its step and is not replaced.
- **No selection:** no scene is chosen, dropped or reordered by content or expected score.

### What has been looked at on these scenes

- **GT-side statistics of all 50 scenes** were computed for the D-5 scene choice (2026-12-13): thing counts, frame counts and labels. The D-2 vocabulary rule counted GT labels over all 50 scenes, these 40 included (GT side, no model output).
- **Visibility statistics (GT side)** exist for 3e8bba0176, 3f15a9266d and 5f99900f09, from the D-5 candidate check.
- **3e8bba0176:** a GT graph was built during the D-32 rule work (GT side).
- **1ada7a0617:** its COLMAP image names were checked for V7.
- **a24f64f7fb:** a 10-frame segmentation smoke test was run before the overnight precompute. Its outputs were not compared with GT.
- **Otherwise,** no model has been run on any of these scenes.

### Pipeline, detached on the GPU server

Everything runs detached in `tmux` on the server, and nothing waits for an agent or a person.

- **Code snapshot:** a frozen copy of the repository at the declaration commit, in a folder of its own. Later syncs of the working copy do not change what runs.
- **Segmentation:** `scripts/seg_pool.sh` workers on GPUs 0 and 2. The author approved the launch on these two cards on 2026-12-14. About 26 GPU-hours, so about 13 h on two cards; about 5 GB of disk.
  - The workers yield the card when another user's process appears and resume later. They never use GPU 3.
  - Items: `sam3/<scene>` and `gdino_sam2/<scene>` in the scene order, with the stored threshold 0.05 and no overlays.
  - Same vocabulary, prompts and format as the other ten scenes.
  - No CLIP embeddings, since the embedding term is off in the operating points.
- **CPU stage:** `scripts/b3_queue.sh`, per scene, once both segmentations are done:
  1. the GT visibility and id maps (`visibility_stats.py compute --save-ids`), unless present;
  2. the GT graph with the frozen D-32 rule and no hand corrections;
  3. both frozen configs with `--evaluation-run` into `outputs/a12/runs/`.
- **Guard:** the scenes are guarded like the evaluation scenes (`pipeline.HELD_OUT_B3_SCENES`).
- **Status and logs:**
  - status in `outputs/a12/status.tsv`: per scene the segmentation states and the CPU stage (`pending`, `running:<step>`, `done` or `failed:<step>`);
  - logs in `outputs/a12/queue.log` and `outputs/seg/logs/pool.log`.
  - No token is used anywhere in these steps.

### Reported numbers (on the complete prefix)

All at τ = 0.25 m, class-aware unless stated.

1. **Per scene and model:**
   - things, removed units, TP / FP / FN, recall, precision and F1;
   - recall over the vocabulary;
   - centroid error median over TPs;
   - the class-agnostic recall and precision.
2. **Pooled over the prefix, per model:**
   - recall, precision and F1 with Wilson intervals;
   - the stage-loss decomposition.
3. **Breakdowns over the prefix, per model:** recall by frames-visible group and by size group, with the notebook 11 cluster bootstrap. The same tables are also given for all held-out scenes together (2 + 5 + prefix), still not as a headline.
4. **Anchor accuracy is reported with a caveat.**
   - The GT edges of these scenes are not hand-audited. On the audited scenes the rule agreed with the hand check on about 0.80 of the checked things (D-3: 51/64; 0.64 on things without an edge, 0.95 on things with one).
   - So anchor accuracy here is reported only with that caveat, and never next to the audited numbers without it.

### If a step fails

- A failed scene stays failed and is reported as such.
- If a bug in the queue itself stops scenes from completing, it is fixed and the queue is restarted, with the fix recorded here. The order and the cutoff do not change.

## Results (2026-12-15)

### Run record

- **Completed:** all 40 scenes, before the cutoff. The queue finished at 2026-12-15 01:57 MSK with no failed step, so the reported prefix is the whole order (`b3.json`: `prefix` = 40 scenes, `failed` = []). No queue fix was needed.
- **Checks before analysis:**
  - 80 run folders (40 scenes × 2 models), each with 3 seeds and all score files;
  - every manifest `config` equals `configs/frozen/<model>.json` `config` in a full-dict comparison (hashes d6dcbbcf and 3c2bf3a5);
  - `evaluation_clearance` is present in all 80 and names the sha1 of the frozen file;
  - one clean revision, 5827ee407b4a (the declaration commit), in all 80.
- **Analysis:** `scripts/analyse_b3.py --cutoff "2026-12-15 09:00"` → `outputs/a12/b3.json`, copied to `docs/tables/b3.json`. Tables in report §4.10 (`just report`).
- **Independent recount:** a Sonnet agent recomputed every count, pooled value, stage decomposition and breakdown cell from the run folders without importing the analysis scripts (1,774 comparisons). All agreed. Two per-scene fields are seed means of per-seed values, not pooled over seeds: `recall_in_vocab` and `centroid_median` (the "centroid error median over TPs" of item 1 is therefore the mean of the three per-seed medians). The pooled medians are given below.
- **Cost:** 20.8 A40-hours (SAM 3 15.45, Grounding DINO + SAM 2.1 5.36) over 26,531 frames, 14:39 → 01:54 on GPUs 0 and 2 (11.2 h). CPU stage 1.1 h in total. The estimate was 26.

### Declared numbers

Items 1–2, pooled over the 40 scenes (τ 0.25, class-aware, Wilson intervals on units):

| Model | TP / FP / FN | Recall | Precision | F1 | Never segmented / fusion / association / matched |
|---|---|---|---|---|---|
| SAM 3 | 203 / 1329 / 655 | 0.237 [0.209, 0.266] | 0.133 [0.116, 0.150] | 0.170 | 222 / 373 / 60 / 203 |
| GDINO + SAM 2.1 | 139 / 482 / 719 | 0.162 [0.139, 0.188] | 0.224 [0.193, 0.258] | 0.188 | 564 / 116 / 39 / 139 |

Item 3, recall by group (notebook 11 cluster bootstrap over things):

| Model | ≤ 5 frames | 6–25 | > 25 | small | medium | large |
|---|---|---|---|---|---|---|
| SAM 3 | 7/83 = 0.08 [0.03, 0.15] | 21/137 = 0.15 [0.08, 0.23] | 175/638 = 0.27 [0.23, 0.32] | 34/254 = 0.13 [0.08, 0.19] | 57/289 = 0.20 [0.14, 0.26] | 112/315 = 0.36 [0.29, 0.42] |
| GDINO + SAM 2.1 | 0/83 = 0.00 [0, 0] | 10/137 = 0.07 [0.03, 0.13] | 129/638 = 0.20 [0.16, 0.24] | 20/254 = 0.08 [0.04, 0.13] | 28/289 = 0.10 [0.06, 0.14] | 91/315 = 0.29 [0.23, 0.35] |

All held-out scenes together (2 + 5 + 40, descriptive only): SAM 3 ≤ 5 frames 13/146 = 0.09 [0.04, 0.14] against > 25 frames 211/803 = 0.26 [0.23, 0.30]; small 0.15 [0.11, 0.20] against large 0.32 [0.27, 0.38]. Grounding DINO 0/146 against 0.19 [0.16, 0.23]; small 0.08 [0.04, 0.12] against large 0.26 [0.21, 0.32].

Item 1 per scene: report §4.10 and `b3.json`. Item 4, anchor accuracy over removed units **with the caveat** (rule GT, not audited; the audited rule agreement was 0.80–0.97): SAM 3 0.217 (186/858), Grounding DINO 0.152 (130/858), i.e. 92 % and 94 % of matched things.

### Reading by the notebook 11 rules

- **Frames visible:** the ≤ 5 and > 25 intervals do not overlap for either model, so the explanation holds on B3. Here the ≤ 5 group is a real few-view sample: 43 of its 83 units are never seen with ≥ 50 px, 40 are seen in 1–5 frames (SAM 3 matches 5 of these, Grounding DINO none). 45 of the 83 come from two scenes (09c1414f1b 23, 3f15a9266d 22).
- **Size:** the small and large intervals do not overlap for either model. Medium is not the lowest group; the notebook 11 medium dip does not recur.

### Post-hoc additions (not declared; computed after the record)

These come from the Sonnet analysis of 2026-12-15 (unit rows in `outputs/a12/analysis/conclusions/rows.json`; classes, centroids, FPs and cost from `outputs/a12/analysis/spread/`) and were reproduced by an Opus verifier, whose `outputs/a12/analysis/verify_rev2/x.py` is the script that computes the bootstrap numbers (`default_rng(0)`, 10,000 resamples). The report labels them post hoc.
- **Scene bootstrap** (40 scenes resampled, seed 0, 10,000 resamples): pooled recall SAM 3 [0.15, 0.35], Grounding DINO [0.10, 0.27]; precision [0.10, 0.17] and [0.18, 0.28]. The recall intervals are about 3.5 times wider than the Wilson intervals, the precision intervals 1.5–2 times; the scenes vary a lot (SAM 3 per-scene recall 0.00–0.89, median 0.23).
- **Paired model difference** (same bootstrap), SAM 3 minus Grounding DINO: recall +0.075 [+0.020, +0.137], precision −0.091 [−0.135, −0.049], F1 −0.018 [−0.076, +0.031].
- **Group differences under the scene bootstrap:** > 25 minus ≤ 5 frames: SAM 3 +0.19 [0.09, 0.30], Grounding DINO +0.21 [0.12, 0.32]. Large minus small: SAM 3 +0.20 [0.05, 0.32], Grounding DINO +0.20 [0.07, 0.32]. Size is confounded with frames visible: median frames visible 27 / 62 / 85 (small / medium / large); within units seen in > 25 frames, large minus small is +0.19 for both models, not resolved (SAM 3 [−0.01, +0.31], Grounding DINO [−0.01, +0.32]).
- **Seven audited scenes, same bootstrap:** recall SAM 3 0.163 [0.12, 0.22], Grounding DINO 0.106 [0.05, 0.22]; they overlap the B3 intervals.
- **Share of misses that are few-view:** units seen in ≤ 25 frames are 220 of 858 (26 %) and 192 of SAM 3's 655 misses (29 %; Grounding DINO 210 of 719, 29 %). Units seen in ≤ 5 frames are 76 of SAM 3's misses (12 %).
- **One scene dominates:** 3f15a9266d has 249 things and 186 units (146 books); SAM 3 matches 6, Grounding DINO 3. Without it, recall would be 0.293 and 0.202.
- **Empty scenes:** 13c3e046d7 has no thing under D-2 (its annotation is a utility room: pipes, boards, construction material, one trash can that is not a thing). 5748ce6f01 and 7831862f02 have one thing each and 0 removed units. These three add only FPs (SAM 3 30, Grounding DINO 9).
- **Classes:** out-of-vocabulary units 272 of 858 (32 %), none matched. Trash can 24/33 for both models; box 44 and 26 of 79; bottle 28 and 12 of 59; keyboard 19 and 11 of 22; mouse 11 and 8 of 20; book 2 and 3 of 176; cup 1 and 2 of 9; kettle 0 of 4.
- **Centroid error, pooled median over TPs:** 3.94 cm (SAM 3, 203 TPs) and 4.39 cm (Grounding DINO, 139 TPs). The same pooled medians on the extended scenes are 3.84 and 3.78 cm (`outputs/a12/analysis/spread/earlier.json`).
- **Size and frames visible** (`outputs/a12/analysis/verify_rev2/x.py`): 24 % of small units and 2 % of large units are seen in ≤ 5 frames; 52 % and 87 % in > 25 frames.
- **False positives with no GT thing within 0.25 m:** SAM 3 987 of 1329 (74 %), Grounding DINO 321 of 482 (67 %). SAM 3's FP classes: paper 396, bottle 279, box 210; Grounding DINO inserts no paper or picture.
