# Extended held-out set: five more rooms (part B2), exploratory

## Pre-declaration (2026-12-14)

This section is written and committed before any pipeline run on these scenes. It lists every run and every reported number. The GT corrections are committed before the runs.

The author asked, through the coordinator, whether the pipeline does better in other rooms and on bigger objects, since the held-out drop came from small things seen in few frames. This entry answers that without changing which things count or choosing rooms after the fact.

### What stays

- **The primary result stays.** The two evaluation scenes (notebook 07) remain the primary held-out result. These five scenes are reported as a separate "extended held-out" block and are not pooled into a new headline.
- **Nothing is retuned.** The frozen configs `configs/frozen/sam3.json` and `gdino_sam2.json` run once, unchanged.
- **The thing definition (D-2) and the size groups (D-3, frozen terciles) are unchanged.**

### The scenes, and everything that has ever been looked at on them

The five scenes are 7b6477cb95, 3864514494, 5eb31827b7, 3db0a1c8f3 and 27dd4da69e. They are the stretch scenes named in D-5 on 2026-12-13, before any model ran on any scene. They are taken as a fixed list, all five, with none dropped or added.

**On all five:**
- **Vocabulary:** their raw GT labels were counted for the D-2 vocabulary. The synonyms "piano book" → book and "delivery bag" → bag come from these scenes.
- **Visibility statistics (GT side):** ray casting of the mesh at every COLMAP frame, computed 2026-12-13 22:51–23:33 (`outputs/visibility/`). They were used in D-5 to choose the evaluation scenes. 27dd4da69e was rejected then as an evaluation scene because only 61 of its 83 small things are visible in ≥ 3 frames. It is kept here because the list is fixed. It is the scene where low recall is expected for that reason.
- **Model outputs, stored blind:**
  - SAM 3 and Grounding DINO + SAM 2.1 segmentation, plus CLIP crop embeddings, were computed overnight 2026-12-14 (finished 03:10–04:45).
  - Progress was followed by frame counts only.
  - No mask, box, score, label or embedding of these scenes was opened. No overlay image was written (the overlay folders are empty), and no detection was compared with GT.
  - **One exception:** on 2026-12-14 at about 14:20, while checking which fields a segmentation manifest holds, the SAM 3 manifest of 3864514494 was printed, truncated. It holds per-class counts of raw detections at score ≥ 0.05, such as 12,578 "bottle" boxes. Nothing was compared with GT and nothing was changed after seeing it.
  - A search of all session transcripts finds no other read of a model output of these scenes.

**On 7b6477cb95 only:**
- **Format and size checks** on its raw files (V1, V2, V7, V11: video, depth, COLMAP).
- **GT graph and every one of its GT edges** were checked in the D-32 rule check (Opus, 2026-12-13). Its one wrong edge, a pen in a holder, was fixed by the stack-evidence clause of the GT rule.
- So 7b6477cb95 helped shape the GT rule. It is not untouched on the GT side, although no model output of it was ever looked at.

### GT graphs and their audit

- **Graphs:** built with the frozen D-32 rule (`scripts/build_gt_graph.py`, 2026-12-14 14:25, revision 47abbbc-dirty with the notebook 10 code only).
  - For 7b6477cb95 the rebuilt graph is identical to the one from 2026-12-13: the same 30 edges (20 on/in plus 10 hierarchy).
  - Things per scene: 26, 17, 17, 71 and 81. Edges: on 20, 10, 9, 16, 33; in 0, 0, 0, 2, 0.
  - Things without an edge: 6, 7, 8, 53 and 48.
- **The audit** follows the second round of the evaluation-scene check (D-3):
  - **What is checked:**
    - every thing without an edge;
    - a random sample of 10 things with an edge per scene (`numpy.random.default_rng(2026)`, in the order of the graph's thing list), or all of them if a scene has fewer.
  - **Views:** two per thing, rendered from the GT mesh and the photo: the best frame and a second, distant one. Frames failing the D-33 rule are not used.
  - **Who judges:** Opus agents judge each edge, and an Opus verifier re-judges a sample.
- **Corrections:**
  - Wrong edges are corrected by hand in `gt_corrections/<scene>.json`, with the same conventions as the evaluation scenes. The rule is not retuned.
  - Things that D-2 already excludes (plugs, cables, ceiling vents, lights, smoke alarms) stay as they are; they are listed, not removed.
  - The corrections are committed before any pipeline run on these scenes.
  - Reported: rule-vs-hand agreement per stratum with Wilson intervals, the corrections, and the estimate of remaining wrong edges.

### Runs

- **Configs and scope:** both frozen configs, once each, on the five scenes, 3 seeds, `--evaluation-run`.
- **Guard:** the scenes are guarded like the evaluation scenes (`pipeline.EXTENDED_EVALUATION_SCENES`, a test checks this).
- **Outputs:** `outputs/a11/runs/`.

### Reported numbers

All at τ = 0.25 m, class-aware unless stated.

1. **Per scene and model:**
   - things, removed (seed, thing) units, TP / FP / FN, recall, precision and F1 (seed mean and pooled);
   - anchor accuracy over removed things;
   - the class-agnostic recall and precision next to them.
2. **Pooled over the five scenes, per model:**
   - recall, precision and F1, with the scorer's pooled 95 % intervals;
   - the stage-loss decomposition of the removed units (the notebook 08 groups).
3. **Pooled held-out set: the two evaluation scenes plus these five, per model.** These are the two breakdowns that answer the question; neither is a new headline.
   - recall by frames-visible group (the notebook 08 bins: stored frames in which the thing covers ≥ 50 depth-resolution px);
   - recall by size group (the frozen D-3 terciles).
   - Each cell has a 95 % interval from a bootstrap over things: a thing's seeds are resampled together, 10,000 resamples with seed 0.
   - The same two tables are given for the extended set alone.
   - **Reading:** the frames-visible explanation carries over to the new rooms if recall rises from the ≤ 5-frames groups to the > 25-frames groups and the intervals of those two do not overlap. The size question is read the same way: the smallest tercile against the largest.

### If a bug is found

If a bug found during these runs changes results, it is fixed and all ten runs are repeated once, with the fix recorded here. Nothing is retuned.

### More scenes

More of the 50 downloaded scenes could be segmented blind and added the same way. This is not started without the author's approval. *(Note 2026-12-24: approved and run later the same day, see notebook 12.)*

## GT audit result (2026-12-14, before any B2 run)

- **What was judged:** 171 things. These are all 122 things that the rule left without an on/in edge (6 / 7 / 8 / 53 / 48 in 7b6477cb95, 3864514494, 5eb31827b7, 3db0a1c8f3, 27dd4da69e), plus a seeded sample of 49 things that have an edge (10 per scene; 5eb31827b7 has only 9 with an edge, so all of them). The sample used `default_rng(2026)` per scene.
- **How:**
  - 13 Opus judges each received two crops per thing from the stored frames, with the GT mask and anchor outlined, plus the support geometry: footprint overlap, plane heights, vertex counts under the thing, contacts.
  - 14 things in 27dd4da69e and 5eb31827b7 have no usable crop and were judged from the geometry alone.
  - An Opus verifier re-judged a fixed sample: all 13 non-"correct" verdicts plus every 9th "correct" one, 31 in all. It agreed with every one.
- **Agreement of the frozen rule with the visual check** (Wilson 95 % intervals):

| Stratum | Judged | Rule right | Wrong | Uncertain | Agreement [95 % CI] |
|---|---|---|---|---|---|
| No edge (all) | 122 | 111 | 9 | 2 | 0.910 [0.846, 0.949] |
| With edge (sample) | 49 | 47 | 2 | 0 | 0.959 [0.863, 0.989] |
| All judged | 171 | 158 | 11 | 2 | 0.924 [0.874, 0.955] |

- **Corrections**, written to `gt_corrections/<scene>.json` and applied by `build_gt_graph.py` (D-3):

| Scene | Thing | Rule | Corrected | Why |
|---|---|---|---|---|
| 5eb31827b7 | obj_56 monitor holder | none | on obj_24 | arm clamp on a pole standing on the desk; the pole is not a node |
| 3db0a1c8f3 | obj_153 pan | on obj_38 | on obj_141 | on the cooktop in the counter; obj_38 won only by a tied plane height |
| 3db0a1c8f3 | obj_76 mouse | in obj_70 | none | rests on a beanbag; the edge came from a board 30 cm lower |
| 27dd4da69e | obj_79 tissue box | none | on obj_75 | on the desk, 2.3 cm below the plane, just past the tolerance (geometry only) |
| 27dd4da69e | obj_140 trousers, obj_143 cloth | none | on obj_138 | on a clothes pile on the sofa (stack; geometry only) |
| 27dd4da69e | obj_147, obj_148, obj_150, obj_151 | none | on obj_31 | on the toaster oven or microwave, which stand on the counter (stack) |
| 27dd4da69e | obj_182 box | none | on obj_31 | on the counter strip; z_min under the fitted plane |

- **Uncertain** (recorded, not applied): 27dd4da69e obj_167 and obj_168, two bottles 11 cm above a cabinet with nothing scanned under them. They keep the rule's "no edge".
- **The rebuilt graphs** differ from the rule-only graphs by exactly these 11 edges. 7b6477cb95 and 3864514494 are unchanged. Final on/in edges: 20/0, 10/0, 10/0, 16/1, 41/0.
- **Reading:** on these five scenes the rule agrees with the visual check at 0.92 [0.87, 0.96], higher than the evaluation scenes' 0.80 [0.68, 0.88] (with a different sampling). Most errors are the known stack case: a thing standing on an appliance or a pile that is not a node.

## Results (2026-12-14)

### What ran

- 10 runs in `outputs/a11/runs/`, one per (scene, model), with the frozen files (d6dcbbcf, 3c2bf3a5), 3 seeds and `--evaluation-run`, from snapshot 30b65ce-dirty (diff hash f379dfc3499c: the then-uncommitted `scripts/report_facts.py`, which the pipeline does not import). They ran after the GT corrections were committed and all exited 0 (14:53–14:56).
- Analysis: `scripts/analyse_extended.py` → `outputs/a11/extended.json`, copied to `docs/tables/extended.json`. The script asserts that its size-group counts equal the scorer's `per_size` counts in every run. Nothing was looked at before this section was written.

### 1. Per scene (τ = 0.25 m, pooled over seeds)

| Model | Scene | Things | Removed units | TP / FP / FN | R / P / F1 (pooled) | R / P / F1 (seed mean) | Anchor over removed | Class-agnostic R / P |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | 7b6477cb95 | 26 | 21 | 5 / 12 / 16 | 0.238 / 0.294 / 0.263 | 0.238 / 0.289 / 0.261 | 0.238 | 0.429 / 0.529 |
| SAM 3 | 3864514494 | 17 | 12 | 1 / 54 / 11 | 0.083 / 0.018 / 0.030 | 0.083 / 0.018 / 0.029 | 0.083 | 0.167 / 0.036 |
| SAM 3 | 5eb31827b7 | 17 | 12 | 4 / 90 / 8 | 0.333 / 0.043 / 0.075 | 0.333 / 0.042 / 0.075 | 0.333 | 0.500 / 0.064 |
| SAM 3 | 3db0a1c8f3 | 71 | 54 | 5 / 57 / 49 | 0.093 / 0.081 / 0.086 | 0.093 / 0.079 / 0.085 | 0.056 | 0.130 / 0.113 |
| SAM 3 | 27dd4da69e | 81 | 60 | 7 / 42 / 53 | 0.117 / 0.143 / 0.128 | 0.117 / 0.140 / 0.127 | 0.100 | 0.200 / 0.245 |
| GDINO + SAM 2.1 | 7b6477cb95 | 26 | 21 | 7 / 0 / 14 | 0.333 / 1.000 / 0.500 | 0.333 / 1.000 / 0.483 | 0.333 | 0.333 / 1.000 |
| GDINO + SAM 2.1 | 3864514494 | 17 | 12 | 0 / 27 / 12 | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.000 | 0.000 | 0.083 / 0.037 |
| GDINO + SAM 2.1 | 5eb31827b7 | 17 | 12 | 6 / 18 / 6 | 0.500 / 0.250 / 0.333 | 0.500 / 0.242 / 0.326 | 0.500 | 0.500 / 0.250 |
| GDINO + SAM 2.1 | 3db0a1c8f3 | 71 | 54 | 3 / 63 / 51 | 0.056 / 0.045 / 0.050 | 0.056 / 0.045 / 0.050 | 0.056 | 0.111 / 0.091 |
| GDINO + SAM 2.1 | 27dd4da69e | 81 | 60 | 1 / 39 / 59 | 0.017 / 0.025 / 0.020 | 0.017 / 0.024 / 0.020 | 0.000 | 0.117 / 0.175 |

### 2. Pooled over the five extended scenes, next to the two evaluation scenes

| Model | Set | TP / FP / FN | Recall [95 % CI] | Precision [95 % CI] | F1 | Never segmented | Lost in lifting | Lost in fusion | Lost in association | Matched |
|---|---|---|---|---|---|---|---|---|---|---|
| SAM 3 | extended (5 scenes) | 22 / 255 / 137 | 0.138 [0.09, 0.20] | 0.079 [0.05, 0.12] | 0.101 | 50 (31%) | 0 (0%) | 65 (41%) | 22 (14%) | 22 (14%) |
| SAM 3 | evaluation (2 scenes) | 21 / 99 / 84 | 0.200 [0.13, 0.29] | 0.175 [0.12, 0.25] | 0.187 | 37 (35%) | 0 (0%) | 41 (39%) | 6 (6%) | 21 (20%) |
| GDINO + SAM 2.1 | extended (5 scenes) | 17 / 147 / 142 | 0.107 [0.07, 0.16] | 0.104 [0.07, 0.16] | 0.105 | 106 (67%) | 0 (0%) | 23 (14%) | 13 (8%) | 17 (11%) |
| GDINO + SAM 2.1 | evaluation (2 scenes) | 11 / 24 / 94 | 0.105 [0.06, 0.18] | 0.314 [0.19, 0.48] | 0.157 | 88 (84%) | 0 (0%) | 6 (6%) | 0 (0%) | 11 (10%) |

### 3. Recall by frames visible and by size (matched / removed units; bootstrap over things, 10,000 resamples, seed 0)

**Frames visible (stored frames with ≥ 50 depth-resolution px):**

| Model | Set | 0 | 1-2 | 3-5 | 6-10 | 11-25 | 26-50 | >50 |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | extended | 0/29 = 0.00 [0.00, 0.00] | 0/1 = 0.00 [0.00, 0.00] | 0/1 = 0.00 [0.00, 0.00] | 0/3 = 0.00 [0.00, 0.00] | 0/10 = 0.00 [0.00, 0.00] | 5/39 = 0.13 [0.02, 0.26] | 17/76 = 0.22 [0.12, 0.34] |
| SAM 3 | held-out (2 + 5) | 4/49 = 0.08 [0.00, 0.19] | 1/4 = 0.25 [0.00, 0.75] | 1/10 = 0.10 [0.00, 0.33] | 0/17 = 0.00 [0.00, 0.00] | 1/19 = 0.05 [0.00, 0.18] | 8/59 = 0.14 [0.04, 0.25] | 28/106 = 0.26 [0.16, 0.37] |
| GDINO + SAM 2.1 | extended | 0/29 = 0.00 [0.00, 0.00] | 0/1 = 0.00 [0.00, 0.00] | 0/1 = 0.00 [0.00, 0.00] | 0/3 = 0.00 [0.00, 0.00] | 1/10 = 0.10 [0.00, 0.33] | 9/39 = 0.23 [0.07, 0.40] | 7/76 = 0.09 [0.03, 0.18] |
| GDINO + SAM 2.1 | held-out (2 + 5) | 0/49 = 0.00 [0.00, 0.00] | 0/4 = 0.00 [0.00, 0.00] | 0/10 = 0.00 [0.00, 0.00] | 0/17 = 0.00 [0.00, 0.00] | 1/19 = 0.05 [0.00, 0.18] | 11/59 = 0.19 [0.07, 0.32] | 16/106 = 0.15 [0.07, 0.25] |

**Frames visible, coarse groups used by the declared reading:**

| Model | Set | <=5 | 6-25 | >25 |
|---|---|---|---|---|
| SAM 3 | extended | 0/31 = 0.00 [0.00, 0.00] | 0/13 = 0.00 [0.00, 0.00] | 22/115 = 0.19 [0.11, 0.28] |
| SAM 3 | held-out (2 + 5) | 6/63 = 0.10 [0.02, 0.19] | 1/36 = 0.03 [0.00, 0.09] | 36/165 = 0.22 [0.14, 0.30] |
| GDINO + SAM 2.1 | extended | 0/31 = 0.00 [0.00, 0.00] | 1/13 = 0.08 [0.00, 0.25] | 16/115 = 0.14 [0.07, 0.22] |
| GDINO + SAM 2.1 | held-out (2 + 5) | 0/63 = 0.00 [0.00, 0.00] | 1/36 = 0.03 [0.00, 0.09] | 27/165 = 0.16 [0.09, 0.24] |

**Size (frozen D-3 terciles of bbox volume):**

| Model | Set | small | medium | large |
|---|---|---|---|---|
| SAM 3 | extended | 5/34 = 0.15 [0.03, 0.29] | 3/52 = 0.06 [0.00, 0.15] | 14/73 = 0.19 [0.09, 0.31] |
| SAM 3 | held-out (2 + 5) | 16/74 = 0.22 [0.11, 0.33] | 4/87 = 0.05 [0.00, 0.11] | 23/103 = 0.22 [0.12, 0.33] |
| GDINO + SAM 2.1 | extended | 5/34 = 0.15 [0.03, 0.29] | 2/52 = 0.04 [0.00, 0.12] | 10/73 = 0.14 [0.05, 0.24] |
| GDINO + SAM 2.1 | held-out (2 + 5) | 7/74 = 0.09 [0.03, 0.18] | 2/87 = 0.02 [0.00, 0.07] | 19/103 = 0.18 [0.09, 0.28] |

### Reading, by the declared rules

- **Frames visible: by the declared rule the explanation carries over, but the test is weak** (see the caveat below).
  - On the extended scenes alone, both models match no thing seen in ≤ 5 stored frames: 0 of 31 units, interval [0.00, 0.00]. Things seen in > 25 frames are matched at 0.19 [0.11, 0.28] (SAM 3) and 0.14 [0.07, 0.22] (GDINO). The intervals do not overlap, so by the declared rule the explanation carries over.
  - On the pooled held-out set (2 + 5) it carries over for GDINO, with 0.00 against 0.16 [0.09, 0.24].
  - For SAM 3 on the pooled set the intervals overlap: 0.10 [0.02, 0.19] against 0.22 [0.14, 0.30]. So by the strict rule it is "not shown" for SAM 3 there. The 6 matched SAM 3 units in that group all come from the two evaluation scenes.
  - **Caveat (added after the verifier pass):** 29 of the 31 units in the extended ≤ 5 group are from 27dd4da69e and are never seen with ≥ 50 depth px in a stored frame (17 of them have no visible pixel at all); the other 2 are out of vocabulary. So the contrast mostly shows that unseen things are not found. The [0.00, 0.00] interval comes from zero matches (a Wilson interval for 0/31 reaches 0.11). Units seen in 1–25 frames are matched 0/15 (SAM 3) and 1/15 (GDINO).
- **Size: no size effect is detectable.** For both models and both sets, the small and large terciles' intervals overlap: SAM 3 held-out 0.22 [0.11, 0.33] against 0.22 [0.12, 0.33], GDINO 0.09 [0.03, 0.18] against 0.18 [0.09, 0.28]. The medium tercile is the lowest everywhere (0.02–0.06). The declared reading compares only small with large, so this is noted, not read.
- **Scores fall on the new rooms, mostly in precision.**
  - SAM 3 recall is 0.138 [0.09, 0.20] on the extended scenes against 0.200 [0.13, 0.29] on the evaluation scenes; the intervals overlap. Its precision is lower: 0.079 [0.05, 0.12] against 0.175 [0.12, 0.25]. Most of that comes from 3864514494 and 5eb31827b7, with 54 and 90 FP on 12 removed units each.
  - GDINO recall is the same as on the evaluation scenes: 0.107 against 0.105. Its precision is lower: 0.104 against 0.314.
  - Per scene, recall ranges from 0.08 to 0.33 for SAM 3 and from 0.00 to 0.50 for GDINO. With 12–60 units per scene, these per-scene values are noisy.
- **Where recall is lost.** The decomposition has the same shape as on the evaluation scenes:
  - Grounding DINO loses two thirds of the units before any mask (67 % never segmented; 84 % on the evaluation scenes).
  - SAM 3 loses them mostly in fusion (41 %) and segmentation (31 %).
  - Association loses more than on the evaluation scenes: 14 % against 6 % for SAM 3.
- **Anchor accuracy over removed** follows recall: anchors are right for almost every TP, and wrong for 3 of SAM 3's TPs (two on 3db0a1c8f3, one on 27dd4da69e) and for GDINO's single TP on 27dd4da69e.
- **Status:** this block is reported separately as "extended held-out". The primary held-out result (notebook 07) is unchanged, and nothing here feeds back into a configuration.

## Post-hoc analysis (2026-12-14, after the results above were recorded)

The author allowed a look into the B2 results once the frozen run was recorded. The order was: run, record (commit 2a54b7e), then look. Nothing here feeds back into a configuration, and none of it is a pre-declared test.

**How:**
- Four Sonnet analysts covered failure categories, per class, per size and illustrative cases.
- An Opus verifier recomputed 26 of their claims with its own code. 24 were confirmed. 2 were wrong in a detail of the cases, corrected below.
- Every analyst's per-unit table reproduces the recorded stage counts, TP/FP/FN and size terciles exactly.
- Scripts and per-unit JSON are on the server under `outputs/a11/posthoc/`, outside the repo.

### Why removed things are missed (extended scenes, 159 units per model; evaluation scenes for comparison)

| Stage | Sub-cause | SAM 3 ext | GDINO ext | SAM 3 eval | GDINO eval |
|---|---|---|---|---|---|
| never segmented | class outside the vocabulary | 29 | 50 | 21 | 25 |
| never segmented | in vocabulary, 0 px in every stored frame | 12 | 12 | 0 | 0 |
| never segmented | in vocabulary, at most 1–49 px | 6 | 6 | 5 | 16 |
| never segmented | in vocabulary, visible, masks only below the score threshold | 3 | 38 | 10 | 47 |
| never segmented | in vocabulary, visible, mask dropped by min-px | 0 | 0 | 1 | 0 |
| fusion | support ratio below min_support | 46 | 10 | 35 | 3 |
| fusion | fewer than k = 3 frames with a detection | 11 | 11 | 4 | 3 |
| fusion | other (no track of 3 kept frames; all views rejected) | 1 | 1 | 2 | 0 |
| fusion | merged into a neighbour's object (3 same-class touching, 4 other class; GDINO 1 same class) | 7 | 1 | 0 | 0 |
| association | absorbed by a remaining same-class node | 8 | 2 | 1 | 0 |
| association | wrong class (7 of SAM 3's 11 are out-of-vocabulary GT: basket → trash can, water boiler → kettle, post-it → paper) | 11 | 8 | 4 | 0 |
| association | centroid beyond τ (also wrong class) | 3 | 3 | 1 | 0 |
| matched | | 22 | 17 | 21 | 11 |

- **Out of vocabulary:** 62 of the 159 extended units, all with zero recall. In-vocabulary recall is 22/97 = 0.23 (SAM 3) and 17/97 = 0.18 (GDINO).
- **Not seeable:** all 18 in-vocabulary units with too few pixels, and all 29 units in no stored frame, come from 27dd4da69e.
- **Grounding DINO's threshold** drops 38 visible in-vocabulary units. A right-class mask exists for 36 of them, with best scores 0.11–0.40 against the frozen 0.4. This is the same score depression as on the evaluation scenes (§4.2 of the report).
- **SAM 3** loses 46 units at the support ratio (39 on their own track, 7 as a minor part of another track); the best-track ratio has median 0.55, interquartile range 0.26–0.63 and range 0.05–0.80, against 0.8.

### Where the false positives come from

- **Counting:** the same objects are inserted in each seed, so the pooled FP count is about 3 × the distinct objects. SAM 3 has 255 FP from 85 distinct objects, GDINO 147 from 49.
- **No GT thing within 0.25 m:** SAM 3 189, GDINO 99.
  - SAM 3's are mostly paper (87), picture (36) and bottle (33). They are persistent tracks (support ≥ 0.8, as are all SAM 3 FPs; median 63 frames).
  - By the mesh label under them, 102 of the 189 lie on walls, doors, cabinets and tables (111 counting dishwasher, pillar and air conditioner). 69 are on a door covered with notes.
  - GDINO's are mostly bottle (69), many on mesh labelled "bottles" or "object". So many are probably real unlabelled objects (§6 of the report).
- **Next to a remaining thing, other class:** SAM 3 39, GDINO 32. More than half of these are out-of-vocabulary GT things.
- **Wrong class at a removed thing** (a class-agnostic TP): SAM 3 14, GDINO 10.
- **Next to a removed, unmatched thing, other class:** SAM 3 4, GDINO 3.
- **Duplicates and fragments:** SAM 3 9, GDINO 3.
- **The two scenes with the most SAM 3 FP:**
  - 3864514494 has 54 FP from 18 objects: paper 27, bottle 15. They lie on the wall (21), on mesh labelled "object" (15) and on the kitchen cabinet (6).
  - 5eb31827b7 has 90 FP from 30 objects: paper 51, picture 27. 63 of them lie on the door.
  - By the scorer's FP type none is a duplicate. By FP origin, 12 and 9 of them are extra parts of GT things.

### Per class (held-out pool, 2 + 5 scenes, 264 units)

- **Most misses:** paper (SAM 3 2/26, GDINO 0/26), book (0/24 for both), bottle (3/21, 0/21), box (2/19, 3/19) and shoe (0/13, 3/13). Paper and book come mostly from the evaluation scenes.
- **Best classes:** kettle (4/5 for both), mouse (3/4, 4/4), telephone (3/4, 2/4), trash can (5/8 for both), cup (SAM 3 11/19, GDINO 3/19) and picture (SAM 3 4/7, GDINO 0/7).
- **FP classes:** paper and bottle are 65 % of SAM 3's extended FP. Bottle alone is 59 % of GDINO's.

### The medium size tercile

- Medium has the lowest recall: SAM 3 held-out 4/87, against 16/74 small and 23/103 large.
- **Part of it is composition:**
  - Medium holds almost none of the classes that carry the TPs: no trash can or kettle, and 1 cup and 2 picture (poster) units, none matched.
  - It is dominated by paper (15 units, 0 TP), bottle (12) and book (11, 0 TP).
  - 73 of its 87 held-out units come from three scenes: 9071e139d9, 27dd4da69e and 3db0a1c8f3 (weak in every tercile for GDINO; for SAM 3, 9071e139d9's overall recall is near the pool's).
- **Expected TP:** from the pool-wide class rates, medium would get 7.2 TP; from the scene rates, 13.2. It gets 4. So a residual dip remains that these files do not explain.
- **Not visibility, not vocabulary:**
  - Medium things are at least as visible as small ones (52 of 87 seen in > 25 frames, against 36 of 74).
  - Their in-vocabulary share is higher (62/87 against 51/74).
- With 43 TPs these are counts, not tests.

### Illustrative cases (for the gallery or slides; frames are stored frames with the most GT pixels)

| # | Role | Scene, model, seed | Thing | Why | Frames |
|---|---|---|---|---|---|
| 1 | success | 7b6477cb95, SAM 3 (GDINO the same), seeds 0 and 2 | obj_47 telephone on table obj_79, 82 frames | matched at 9.7 cm, anchor right | 1670, 1630 |
| 2 | success | 5eb31827b7, both models, seed 0 | obj_49 laptop on table obj_14, 113 frames | matched at 2.9 cm, anchor right | 3210, 3340 |
| 3 | never segmented although well seen | 3db0a1c8f3, both models, seed 2 | obj_84 keyboard, 145 frames | No mask above the threshold covers it. SAM 3's sub-threshold masks say speaker / picture / power strip. GDINO's say keyboard 23 times (in 22 frames), all below its 0.4 threshold | 6220, 6210 |
| 4 | lost in fusion | 3864514494, SAM 3, seed 2 | obj_26 cup on counter obj_21, 100 frames | 26 detections in 26 frames fall short of the support ratio | 2970, 2960 |
| 5 | lost in association | 7b6477cb95, SAM 3, seeds 0 and 2 | obj_61 box, 36 frames | fused with the touching remaining box obj_3 and matched to it at 0.19 m, so never inserted; GDINO gets it | 6980, 6990 |
| 6 | FP cluster | 5eb31827b7, SAM 3, all seeds | 10 paper / picture objects on the door by the remaining picture obj_32 and post-it obj_33 | 8 on no GT instance, 2 extra parts of a remaining thing | 8260, 7910 |

### Corrections after the verifier pass (2026-12-14)

An Opus verifier rechecked this entry against the run files and the post-hoc outputs. Every recorded count reproduced. These wordings were corrected above:
- the extended ≤ 5-frames contrast now has a caveat (mostly unseen units of one room);
- "29 units in no stored frame, no detector can recover them" was wrong: 17 have no visible pixel, and the rest have 1–33 px;
- support ratios: 0.26–0.63 is the interquartile range, not the range;
- FP medians and mesh counts were recomputed for the 189 units; the missing FP row was added;
- the medium tercile does hold 1 cup and 2 picture units;
- the 30 edges of 7b6477cb95 include 10 hierarchy edges;
- the audit agreement is no longer called "close" to the evaluation audit;
- the snapshot of the runs is named with its dirty-tree hash;
- case 6 sits on the door, not on the wall.

### Note added 2026-12-15: case 3 is probably a GT label error

While choosing example frames, the visualizer session found that obj_84 on 3db0a1c8f3, labelled "keyboard", is a flat black slab with no keys in front of a TV. It is probably the base of the TV stand. If so, case 3 is a GT label error and not a detector miss. The recorded numbers stay as they are, because the frozen GT was scored as declared. This thing is one of the 159 extended units per model (one unit per seed it was removed in).
