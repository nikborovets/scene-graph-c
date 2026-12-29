# Why recall and precision are low: label audit and root-cause audit (post hoc)

## Pre-declaration (2026-12-15, before any of the analysis below)

**The question.** The author asked on 15 December: "are these numbers what one should expect, and where exactly is the loss: the algorithm, the labels or the task?" Everything in this notebook is **post hoc**. The pre-registered results of notebooks 07, 11 and 12, and report revision 2, are left as they are.

**Fallback.** Report revision 2 is tagged `rev2-talk` (9d98554). New results go into this notebook and into a new report section. If the audit ends in nothing usable, revision 2 is presented unchanged.

### What has already been seen

- The per-scene pooled TP/FP/FN, the stage-loss shares and the class and FP aggregates of all 40 large-set scenes (notebook 12, report §4.10).
- No per-unit cause analysis below the stage level, no view of any FP, and no rescoring.

### Split of the 40 large-set scenes, fixed now by the order in `configs/held_out_b3.json`

- **Diagnosis half (order positions 1–20):** 09c1414f1b, 5f99900f09, f3685d06a9, 5942004064, 7bc286c1b6, c5439f4607, 578511c8a9, b0a08200c9, c50d2d1d42, f3d64c30f8, f2dc06b1d2, 3f15a9266d, 38d58a7a31, 825d228aec, 40aec5fffa, 3e8bba0176, 25f3b7a318, 6115eddb86, 31a2c91c43, 13c3e046d7.
- **Confirmation half (order positions 21–40):** 1ada7a0617, d755b3d9d8, 45b0dac5e3, 5748ce6f01, 99fa5c25e1, 286b55a2bf, e7af285f7d, bde1e479ad, a980334473, 5ee7c22ba0, c49a8c6cff, 21d970d8de, 7831862f02, a24f64f7fb, fb5a96b1a2, c4c04e6d6c, bcd2436daf, a8bf42d646, ac48a9b736, e398684d27.

**What may use which scenes:**
- Diagnosis (A, B) may use all 40 scenes, because it changes nothing.
- Any tuning (C) uses only the selection scenes and the diagnosis half.

### A. Label audit of the 40 scenes (protocol of notebook 11, adapted)

- **What is judged:** every thing that is removed in at least one seed (674 things, 858 units). These are the labels that decide recall.
- **Views:** two crops per thing from the stored frames (the best view and a distant second view), with the GT mask and the anchor outlined, plus the support geometry.
- **Questions per thing:**
  1. Is it a real object at that place?
  2. Is the class label right? If not, the right vocabulary class or "out of vocabulary".
  3. Is it a small thing under D-2?
  4. Is it merged with, or split from, a neighbour (for example books on a shelf)?
  5. Is the on/in edge right?
- **Who judges:** Sonnet judges in parallel batches. An Opus verifier re-judges every non-"correct" verdict plus every 10th "correct" one.
- **Corrections:** written to `outputs/a13/gt_audit/corrections/<scene>.json`, not to `gt_corrections/`. The frozen GT of notebook 12 stays as it is.
- **Rescoring (post hoc):**
  - The same predictions are rescored against the corrected labels, at the unit level.
  - Units that are not real or not small things leave the denominator.
  - Class corrections change class-aware matching.
  - Edge corrections change anchor accuracy.
- **Reported:** both versions side by side, the rule-vs-audit agreement with Wilson intervals, and the counts per error type.

### B. Root-cause audit

1. **Ceilings by construction:**
   - recall on in-vocabulary units;
   - recall without 3f15a9266d;
   - the best recall achievable under the protocol: units that are in vocabulary, real, and seen in at least k frames;
   - for each block, selection, evaluation, extended and large.
2. **False positives, by eye, on a declared sample.**
   - **Sample:** seed 0 only, because the FPs of the three seeds largely repeat. 120 per model, drawn from the seed-0 FPs of all 40 scenes with `numpy.random.default_rng(2026)`, uniformly over FPs.
   - **Categories:**
     - a real object that is absent from the labels;
     - a real object labelled as something else;
     - a duplicate or fragment of a thing that is matched or remaining;
     - part of furniture or structure;
     - nothing there;
     - the right object in the wrong place (beyond τ).
   - **Output:** precision against what is in the room, with intervals. A Sonnet judges; an Opus verifier re-judges a sample.
3. **False negatives, per unit, one level below the stage table** (all units, all 40 scenes; the selection and evaluation scenes for comparison). Causes:
   - no stored mask of the right class at any score (the stored threshold is 0.05);
   - masks only below the frozen score threshold;
   - masks above it, but lost at k or at the support ratio;
   - merged into a neighbour;
   - wrong class;
   - centroid beyond τ.

   For the SAM 3 fusion losses: the distribution of the best-track support ratio of lost real things, compared with the selection scenes.
4. **Bug hunt.**
   - Agents that did not write the code trace a sample of misses end to end on real data: frames → masks → lifted points → fusion → association → scorer.
   - They look for defects in coordinate frames, depth scale, the frame filter, class synonyms and scorer double penalties.
   - **Oracle masks** (the declared analysis variants `oracle_sam3dn`, `oracle_gdinodn`) on 4 diagnosis-half scenes (09c1414f1b, 5942004064, 578511c8a9, c50d2d1d42) test whether the downstream ceiling of 0.875–1.0 holds in new rooms.
5. **The selection-scene gap.** F1 is 0.30–0.36 at the tuned operating points, against 0.9+ with oracle masks. Explained from the existing per-unit and per-FP files of the selection runs.
6. **Reference points from the literature:** what comparable open-vocabulary 3D instance methods reach on ScanNet++, with the metric differences stated.

### C. If B finds a defect or a mis-set rule

- **A bug fix** is reported as a bug fix, before and after, on every block.
- **A retuned threshold:**
  - It is chosen only on the selection scenes and the diagnosis half. The D-6 rule is applied to their mean class-aware F1 at τ 0.25.
  - The result is frozen as a second configuration.
  - It runs once on the confirmation half and the two evaluation scenes.
  - Old and new are reported side by side, labelled post hoc. The original frozen result stays the pre-registered headline.
  - The guard admits only the frozen files and the declared analysis variants, so a second configuration needs a code change and the author's approval before it runs.
- **Compute:** masks are cached, so everything is CPU-only. GPU, if ever needed, follows D-10.

## Amendment 1 (2026-12-15, before any result of A or B was seen)

The author added three items.

1. **FP adjudication at full scale.**
   - **Scope:** every unmatched prediction of both models on the 40 large-set scenes and on the 7 audited held-out scenes (2 evaluation + 5 extended), not only the sample of B2.
   - **Deduplication:** the predictions of the three seeds largely coincide, so FPs are first merged across seeds: same model, same predicted class, centroids within 5 cm. Each verdict is then mapped back to every seed.
   - **Rubric:** the six categories of B2, fixed in the judge prompt.
   - **Agreement check:** every 5th batch is judged independently by a second Sonnet agent, and the agreement rate is reported. Opus decides the disagreements.
   - **Reported:** precision against what is in the room, next to precision against the labels. The added labels are agent-judged, and the report says so. Predictions that become true positives do not change recall on the removed units.
   - The B2 sample stays as declared and serves as a check on the full run.
2. **Scene-exclusion rule, a declared sensitivity analysis.** The rule looks only at the GT, never at model output. A scene is excluded if one normalised class makes up more than 40 % of its things (the shelf-of-books case), or if it has fewer than 4 things (25 % removal then leaves no unit). The 40-scene result is reported with and without the excluded scenes, side by side; the all-scenes number stays the headline of the block.
3. **Side experiment outside the task: bigger objects.**
   - **What:** the same pipeline on movable objects above the 0.5 m D-2 limit (for example chairs, stools, large boxes, bins), with their own small vocabulary and GT definition.
   - **Where:** a few scenes, with new segmentation on GPU 0 if the cached masks do not cover these classes. Outputs go to `outputs/a14/`. *(Note, 15 Dec night: the results were written to `outputs/a13/large_side/` instead.)*
   - **Reported:** clearly labelled as outside the task, with the result even if it is no better. Object size is separated from frames visible.
   - It must not delay A and B.

## Amendment 2 (2026-12-15, before any verdict was seen)

The author asked for more Opus judging. An Opus agent now judges **every** item a second time, independently of the Sonnet judge:
- all 674 things of the label audit (A);
- all items of the 240-FP sample (B2);
- all items of the full FP adjudication (amendment 1).

It uses the same images, the same questions and the same fixed rubric. Reported: the agreement between Sonnet and Opus per field (raw agreement and Cohen's kappa). Final verdicts: where the two judges agree, their verdict stands; where they disagree, the Opus verdict is used, and the number of such items is reported. The sampled Opus verifiers declared above still run, and the second judge's verdicts are compared against theirs.

## Amendment 3 (2026-12-15 11:34, after the first B results)

**What is known at this point:**
- The bug hunt found no code defect in lifting, poses, depth, fusion bookkeeping or the scorer.
- It found two design asymmetries:
  1. The D-2 size cut (max side < 0.5 m) is applied to the GT but not to the predictions. Inserted nodes of 0.5 m or more are 234 of 1,329 SAM 3 FPs and 147 of 482 GDINO FPs on the large set.
  2. The support ratio counts expected frames in which the object cannot produce a mask of `min_mask_px`.
- The threshold what-ifs on the selection scenes and the diagnosis half lower the mean scene F1 for both models. The frozen operating points stay.

**Declared fixes:**
1. **Prediction-side size rule (a rule fix, no free parameter).**
   - A node whose fused bounding box has a max side of 0.5 m or more is not inserted. This mirrors D-2.
   - It is applied post hoc to every stored run of every block (selection, evaluation, extended, large set, oracle).
   - Reported as a protocol fix, before and after, on every block.
2. **Occlusion-aware expected frames for the support ratio (a design fix).**
   - A frame counts as expected only if the track's points project to at least `min_mask_px` depth-consistent pixels.
   - Implemented in a copy of the code first.
   - Evaluated only on the selection scenes and the diagnosis half. If it raises the mean class-aware F1 there under the D-6 rule, it is frozen as configuration v2 (with fix 1). v2 then runs once on the confirmation half and the two evaluation scenes, CPU only, from the cached masks.
3. **Reporting fix.** Units with fewer than k frames of lifted detections are counted as segmenter or threshold misses, not as fusion losses, in the stage tables.

**Label audit coverage.** The Sonnet judge covered only 67 of 674 things, because only 3 of 45 batches were passed on. Sonnet now judges the other 42 batches. Final verdicts follow amendment 2: where Sonnet and Opus agree, their verdict stands; where they disagree, Opus is used.

## Results (2026-12-15; everything below is post hoc)

The result files are on the server under `outputs/a13/<part>/` (`fn`, `bughunt`, `oracle`, `rescore`, `rescore2`, `fix_size`, `v2`, `fp_prep`, `fp_full`, `large_side`). They are not published, except for the verdicts of the full FP judging, without images (`docs/tables/n13_verdicts.json`, added on 2026-12-24); the verdicts of the label audit are not published; the scripts are in `scripts/posthoc/`. The agents' working reports were not kept in the repository. Every number below comes from those files. Units are (seed, removed thing), τ 0.25 m, class-aware, Wilson 95 % intervals unless a line says otherwise.

### Short answer: algorithm, labels or task?

*Note (2026-12-24): written from the 240-item sample. The full adjudication below gives 91 % (SAM 3) and 79 % (Grounding DINO) real objects.*

- **Precision is mostly a labelling artefact.** About 90 % of the sampled false positives are real objects: either absent from the labels or labelled as another thing. Measured against what is in the room, precision is far higher than against the labels. One real asymmetry adds to it: the 0.5 m size cut applies to the labels but not to the predictions.
- **Recall is mostly the algorithm and the task.**
  - A third of the removed things are outside the vocabulary.
  - Many things are seen in few frames.
  - Within what the protocol allows, SAM 3 finds 36 % of the things and Grounding DINO 25 %. The losses are in our pipeline: SAM 3 loses things at the support filter and its score threshold, Grounding DINO at its score threshold.
- **Label errors among the removed things are few.** Correcting them moves recall by about 2 points.
- **No code bug was found.**

### B4. Bug hunt (Opus, end-to-end traces on 4 diagnosis-half scenes; 17 misses and 20 FPs)

**No code defect** was found in poses, depth, lifting, fusion bookkeeping or the scorer.
- iPhone depth against mesh-rendered depth differs by a median 1.5–1.7 cm with the camera-to-world pose, and by 0.7–1.3 m with the inverted one.
- The depth scale ratio is 0.992–0.996.
- Lifted points are a median 1.45 cm from the GT instance vertices.
- TP centroid offsets average about 1 cm per axis, with no systematic shift.
- Re-running fusion from `detections.npz` reproduces all 562 objects of the 8 runs.
- The removed thing is hidden from G′, from association and from the relation evidence.
- Same-class FN–FP pairs within τ: 0.

**Design issues found:**
1. **The D-2 exclusions are not mirrored on the prediction side.** Inserted nodes with a max side of 0.5 m or more are 234 of 1,329 SAM 3 FPs and 147 of 482 GDINO FPs on the large set, against 10 and 3 TPs.
2. **Score thresholds cause most of the traced misses.**
3. **The stage table's "lost in fusion" includes units with fewer than k frames of lifted detections.** These are in effect segmenter or threshold misses.
4. **The support ratio counts frames in which the object cannot give a 20 px mask.**
5. **Cross-class NMS on raw per-prompt scores flips some classes,** e.g. box → book, backpack → bag.
6. **The plant / plant-pot split puts predicted plants 0.23–0.46 m above the GT pot.**
7. **The fixture list is matched exactly,** so spelling variants pass as things: 36 removed units (4.2 %).

### B1. Ceilings by construction

| Block | Model | Recall | In-vocabulary recall | Best achievable (in vocabulary, seen in ≥ 3 frames) | Recall on those units |
|---|---|---|---|---|---|
| selection | SAM 3 | 0.492 | 0.596 | 0.825 | 0.596 |
| selection | GDINO | 0.413 | 0.500 | 0.825 | 0.500 |
| evaluation | SAM 3 | 0.200 | 0.269 | 0.571 | 0.267 |
| evaluation | GDINO | 0.105 | 0.141 | 0.571 | 0.183 |
| extended | SAM 3 | 0.138 | 0.227 | 0.497 | 0.278 |
| extended | GDINO | 0.107 | 0.175 | 0.497 | 0.215 |
| large set (40) | SAM 3 | 0.237 | 0.346 | 0.647 | 0.360 [0.32, 0.40] |
| large set (40) | GDINO | 0.162 | 0.237 | 0.647 | 0.250 [0.22, 0.29] |
| large set without 3f15a9266d | SAM 3 | 0.293 | 0.466 | 0.613 | 0.471 |
| large set without 3f15a9266d | GDINO | 0.202 | 0.322 | 0.613 | 0.330 |

### B3. False negatives per unit, one level below the stage table (large set, share of misses)

| Cause | SAM 3 (655) | GDINO (719) |
|---|---|---|
| out of vocabulary | 42 % | 38 % |
| never visible | 2 % | 3 % |
| no mask of the class at any score | 3 % | 8 % |
| masks only below the frozen score threshold | 18 % | 43 % |
| fewer than k frames with a kept mask | 10 % | 4 % |
| lost at the support ratio | 22 % | 4 % |
| merged, wrong class, beyond τ, absorbed | 4 % | 1 % |

**Below-threshold misses.** The median best correct-class score is 0.56 for SAM 3, with 42 of 117 units in [0.6, 0.7). For GDINO it is 0.19.

**Support ratios of lost SAM 3 things.** They are spread widely on the diagnosis half: median 0.44, and 58 % below 0.5. On the selection scenes they sit just below 0.8 (7 of 15 at 0.7–0.8).

**Threshold what-ifs** (selection + diagnosis half only):
- **SAM 3, min_support 0.7, 0.6 or 0.5:** recall rises to at most 0.302, but the D-6 mean scene F1 falls from 0.193 to 0.166.
- **GDINO, score threshold 0.35 or 0.3:** recall rises to 0.264, pooled F1 rises from 0.203 to 0.216, but the mean scene F1 falls from 0.227 to 0.205.

**The frozen operating points are not mis-set by the declared rule.**

*Note added 2026-12-15 (notebook 15):*
- The mean scene F1 above leaves out scenes whose F1 is undefined; 13c3e046d7 has no removed things.
- The declared D-6 convention (`scripts/select_cells.py`) counts such a scene as 0. Under it, Grounding DINO's frozen point scores 0.217 and threshold 0.35 scores 0.2173, a tie.
- On the confirmation half, moderately loosened settings score higher than the frozen points; see notebook 15.

**Stage table, corrected (fix 3).** Units with fewer than 3 frames of lifted detections are moved from "fusion" to "never segmented".

| Model (large set) | Never segmented | Fusion | Association |
|---|---|---|---|
| SAM 3, revision 2 | 26 % | 43 % | 7 % |
| SAM 3, corrected | 35 % | 34 % | 7 % |
| GDINO, revision 2 | 66 % | 14 % | 5 % |
| GDINO, corrected | 70 % | 9 % | 5 % |

### B4. Oracle masks on 4 diagnosis-half scenes

| Variant | Diagnosis scenes, pooled F1 | Without 09c1414f1b | Old 5 scenes, pooled F1 |
|---|---|---|---|
| SAM 3 downstream | 0.858 | 0.936 | 0.857 |
| GDINO downstream | 0.557 | — | 0.620 |

- The downstream ceiling holds in 3 of 4 new rooms: F1 0.91–0.98 with the SAM 3 downstream.
- It breaks on 09c1414f1b (F1 0.752), where 17 of the 28 lost units are touching same-class jars and knives that fusion merges. This is the same mechanism as 9071e139d9.

### B5. The selection-scene gap

On the selection scenes the gap to the oracle is about half recall and half precision.
- **Recall:** SAM 3 loses 25 of its 32 misses at the k/support filter; GDINO never segments 25 of its 37.
- **Precision:** 78 of SAM 3's 114 FPs and 48 of GDINO's 57 have no GT thing within 0.25 m.

### B6. Literature

No published number is directly comparable.
- Open-vocabulary 3D instance segmentation reaches AP of about 8–25 on ScanNet++ and ScanNet200. The class-aware ScanNet++ AP on a 100-class subset is about 12–13 (Any3DIS, Open3DIS), and the semantic AP of MaskClustering is 7.8. *(Corrected 15 Dec night, from the literature re-check: about 8–26 AP under different protocols, 12–26 on ScanNet200 and 7.8 for MaskClustering on ScanNet++ with its full label set; see report §4.11, "Reference points".)*
- Small and tail objects are the weakest.
- The oracle-mask gap has the same direction: OpenMask3D goes from AP 15.4 to 29.1 with oracle masks.

### B2. False positives by eye

**Sample** (declared): 120 seed-0 FPs per model, judged three ways:
- by Sonnet;
- by an Opus verifier on 63 of them (93.7 % exact agreement);
- by an independent Opus second judge on all 240.

| Category | SAM 3, final | SAM 3, Opus second judge | GDINO, final | GDINO, Opus second judge |
|---|---|---|---|---|
| real object, absent from the labels | 0.63 [0.54, 0.71] | 0.78 | 0.53 [0.44, 0.61] | 0.62 |
| real object, labelled as another thing | 0.28 | 0.17 | 0.34 | 0.19 |
| duplicate or fragment | 0.05 | 0.01 | 0.12 | 0.11 |
| furniture or structure part | 0.02 | 0.01 | 0.01 | 0.05 |
| nothing there | 0.02 | 0.03 | 0.00 | 0.00 |
| right object, wrong place | 0.01 | 0.01 | 0.01 | 0.01 |

**The split between the two "real object" categories depends on the judge; their sum does not.** It is 0.82–0.94 for both models and all judges.

**Precision at seed 0:**

| Model | Against the labels | Unlabelled real objects counted as correct | Both real-object categories counted as correct |
|---|---|---|---|
| SAM 3 | 0.150 | 0.69 [0.61, 0.76] | 0.92 [0.87, 0.96] |
| GDINO | 0.242 | 0.64 [0.57, 0.71] | 0.90 [0.84, 0.94] |

These are class-agnostic upper readings. The judges decided whether a real object is there, not whether the predicted class is right.

**Recall on the removed units is not changed by any of this.** The added objects are agent-judged.

### A. Label audit of the 674 removed things

All 674 things were judged by Sonnet and, independently, by Opus. The final verdict is Opus on every field (amendment 2).

**Sonnet–Opus agreement:**

| Field | Raw agreement | Kappa |
|---|---|---|
| real | 0.97 | 0.45 (low only because "no" never occurs) |
| label | 0.89 | 0.61 |
| small thing | 0.94 | 0.66 |
| merge/split | 0.77 | 0.32 |
| edge | 0.91 | 0.85 |

| Error type | Things (of 674) | Share [CI] |
|---|---|---|
| not real | 0 | 0 [0, 0.006] |
| wrong class (17 vocabulary → OOV, 9 OOV → vocabulary, 3 vocabulary → vocabulary, 18 OOV → other OOV) | 47 | 0.07 [0.05, 0.09] |
| not a small thing (fixtures and lights that slip the exact-match list, large objects) | 49 | 0.07 [0.06, 0.10] |
| merged with a neighbour | 43 | 0.06 [0.05, 0.09] |
| split part (e.g. pot and plant) | 22 | 0.03 [0.02, 0.05] |
| wrong edge | 22 | 0.03 [0.02, 0.05] |
| missing edge | 50 | 0.07 [0.06, 0.10] |
| any of these | 201 | 0.30 [0.27, 0.33] |

**3f15a9266d** (143 things, 115 of them books) is mostly single, correctly labelled books: 9 merged and 15 unsure. Its low recall is a task effect, not a labelling one.

**Rescoring, large set:**

| Model | Variant | Recall | Precision | F1 | Anchor accuracy |
|---|---|---|---|---|---|
| SAM 3 | original | 0.237 [0.209, 0.266] | 0.133 | 0.170 | 0.217 |
| SAM 3 | corrected labels | 0.260 [0.230, 0.291] | 0.135 | 0.177 | 0.221 |
| SAM 3 | corrected labels + size rule | 0.250 [0.221, 0.281] | 0.154 [0.135, 0.175] | 0.190 | 0.213 |
| GDINO | original | 0.162 [0.139, 0.188] | 0.224 | 0.188 | 0.151 |
| GDINO | corrected labels | 0.179 [0.154, 0.207] | 0.229 | 0.201 | 0.158 |
| GDINO | corrected labels + size rule | 0.176 [0.152, 0.205] | 0.297 [0.258, 0.340] | 0.222 | 0.155 |

The recall gain comes almost entirely from the 49 "not a small thing" things (65 units) leaving the denominator.

### C. Fixes

**Fix 1: prediction-side size rule (post hoc, every block).** Inserted nodes with a fused box of 0.5 m or more are dropped.

| Block | Model | Precision | Recall | Pooled F1 |
|---|---|---|---|---|
| selection | SAM 3 | 0.214 → 0.233 | 0.492 → 0.476 | 0.298 → 0.312 |
| selection | GDINO | 0.313 → 0.366 | 0.413 | 0.356 → 0.388 |
| evaluation | SAM 3 | 0.175 → 0.212 | 0.200 | 0.187 → 0.206 |
| evaluation | GDINO | 0.314 → 0.379 | 0.105 | 0.157 → 0.164 |
| extended | SAM 3 | 0.079 → 0.082 | 0.138 → 0.126 | 0.101 → 0.099 |
| extended | GDINO | 0.104 → 0.112 | 0.107 | 0.105 → 0.109 |
| large set | SAM 3 | 0.133 → 0.151 | 0.237 → 0.227 | 0.170 → 0.182 |
| large set | GDINO | 0.224 → 0.291 | 0.162 → 0.160 | 0.188 → 0.206 |

- It costs 10 SAM 3 and 3 GDINO TPs on the large set: true small things whose fused box is inflated to 0.5 m or more.
- With oracle masks it only costs recall (selection 1.000 → 0.936).
- The fused box and the GT box are the same quantity (world AABB, max side) built from different points: lifted depth against mesh vertices.

**Fix 2: occlusion-aware expected frames — not adopted.**
- It lowers the D-6 criterion on the selection scenes + diagnosis half for SAM 3 at every min_support. Frozen 0.193; 0.188 at 0.8 with fix 1; 0.176 without fix 1.
- For GDINO it changes nothing beyond fix 1.
- It mainly admits short, distant fragment tracks that the support ratio was meant to reject: +8 TP and +246 FP.
- No second configuration was frozen, and nothing ran on the confirmation half or the evaluation scenes.

**Scene-exclusion sensitivity (amendment 1, GT-only rule).** 12 scenes are excluded.

| Model | Recall, all 40 → kept 28 | Precision, all 40 → kept 28 |
|---|---|---|
| SAM 3 | 0.237 → 0.252 | 0.133 → 0.140 |
| GDINO | 0.162 → 0.161 | 0.224 → 0.229 |

### Side experiment outside the task: bigger objects (amendment 1, item 3)

**Setup:**
- The same frozen SAM 3 pipeline (d6dcbbcf), with its own vocabulary of 12 large movable classes and a GT of movable objects of 0.5 m or more.
- Segmentation on every 2nd frame.
- Scenes, chosen before the segmentation ran: the 3 selection scenes plus the 3 confirmation-half scenes with the most large things by GT count (bde1e479ad, 21d970d8de, c4c04e6d6c). ac48a9b736 was added as a sensitivity scene. *(Corrected 15 Dec night: this said "declared in advance", but amendment 1 names only "a few scenes"; the list was first committed with the results, 1be9058.)*
- Same protocol: 25 % of the large things removed, 3 seeds, τ 0.25, class-aware.
- Code changes, all opt-in, are in a separate copy. The results are in `outputs/a13/large_side/`.

| 6 scenes, pooled | Large things | Small things, same scenes | Small things, every 2nd frame (post-hoc control) |
|---|---|---|---|
| recall | 0.77 [0.68, 0.84] | 0.42 [0.32, 0.53] | 0.44 [0.34, 0.55] |
| precision | 0.47 [0.39, 0.54] | 0.19 [0.14, 0.26] | 0.20 [0.15, 0.26] |
| pooled F1 | 0.58 | 0.27 | 0.27 |

Reading:
- **Visibility.** All 99 large units are seen in more than 25 frames. In that stratum large things reach 0.77 and small things 0.44 [0.34, 0.55].
- **Confounds.** The removed large things are almost all chairs (68 of 90 matched), and the scenes were chosen by their number of large things. So the gap is size, class and room together, not size alone.
- **Frame rate.** Halving it leaves the small-object result unchanged, so the frame rate does not explain the gap.
- **Failure modes.** Fusion is still the main loss: 28 of 32 misses, including 7 neighbouring chairs merged into one object. *(Note, 2026-12-24: the 32 misses are those of all 7 scenes, with ac48a9b736; the table above pools 6 scenes.)* In the mixed-class sensitivity scene ac48a9b736, large things do worse (F1 0.30).
- **What it supports.** "On these rooms the pipeline works clearly better for large, well-seen, mostly-chair objects." It supports nothing beyond these 6–7 scenes.

### Corrections after the Opus verification of revision 3 (2026-12-15)

An independent Opus verifier checked the revision-3 text against the result files. These corrections apply to the sections above and to report §4.11, which was rewritten.

**Timing of the fixes:**
- Amendment 3 was committed at 11:34; its header said 11:40 and has been corrected.
- Its title said "before any fix was evaluated". That holds for fix 2 only. The bug hunt had already counted the large-set effect of fixes 1 and 3, and amendment 3 quotes those counts. So fixes 1 and 3 are post hoc in the full sense.

**FP sample (B2):**
- Amendment 2 makes the Opus second judge final where the two judges disagree. The B2 table above used the round-1 Sonnet + verifier verdicts.
- Sonnet and the independent Opus judge agree on 193 of 240 (0.80, κ 0.64). Under the declared rule the final verdicts are Opus's:

  | Category | SAM 3 | GDINO |
  |---|---|---|
  | real object absent from the labels | 0.78 [0.69, 0.84] | 0.62 [0.54, 0.71] |
  | of these, smaller than 0.5 m | 0.59 | 0.40 |
  | real object with another label | 0.17 | 0.19 |
  | duplicate or fragment | 0.01 | 0.11 |
  | furniture or structure part | 0.01 | 0.05 |
  | nothing there | 0.03 | 0.00 |
  | unsure | — | 0.02 |

- Seed-0 precision counting all unlabelled real objects as correct: 0.81 (SAM 3) and 0.72 (GDINO). Counting only those under 0.5 m: 0.65 and 0.55.
- The sampled FPs include objects of 0.5 m or more: 25 of 120 (SAM 3) and 37 of 120 (GDINO); 24 and 29 of them were judged to be real objects. They overlap with fix 1.
- "Another label" is not a label error. Many such FPs lie within 0.25 m of a GT thing that was never removed, and some are class errors of the pipeline.

**Other corrections:**
- **Support ratios on the selection scenes.** Their median is 0.59, not "just under 0.8". 7 of 15 lie at 0.7–0.8.
- **3f15a9266d.** Its low recall is not a labelling effect, but it is not "a task effect" either. SAM 3 recovers 6 of its 143 in-vocabulary, well-seen units and loses most of the rest at the score threshold (59) or the support ratio (38).
- **Fix 1** approximates D-2 rather than mirroring it.
  - Recall falls by up to 0.016 (SAM 3, selection).
  - With oracle masks the rule only costs: selection F1 0.955 → 0.922.
- **Fix 2 for GDINO** lowers the criterion by 0.002 beyond fix 1. The "+8 TP, +246 FP" figure is for SAM 3, fix 2 alone, on the 23 scenes.
- **Jars and knives** (oracle, 09c1414f1b) are out of vocabulary.
- **Label corrections.** About three quarters of the recall gain comes from the "not a small thing" exclusions, not "almost all".
- **Matched-centroid offsets** are about 1–2 cm.
- **Excluded scenes.** The excluded rooms are single-class-dominated, not hard; some of them have high recall.
- **The full adjudication of amendment 1** (767 deduplicated FPs) was not finished in time for revision 3. Its renders are in `outputs/a13/fp_full/`.

## Full false-positive adjudication (amendment 1), 2026-12-15 afternoon

This completes amendment 1, which revision 3 listed as not reported.
- The renders took about 2 hours, in 20 CPU containers.
- As in the label audit, the preparation agent first passed only 2 of the 44 batches to the judge. The other 42 were judged in a second Sonnet run.
- The Opus second judge (amendment 2) ran on all 44 batches.
- Sources: `outputs/a13/fp_full/` (renders, `items_all.json`, `verdicts_final.json`) and `outputs/a13/opus2/`.
- The aggregation was done from `docs/tables/b3.json` and the merged items.

- **What was judged:** every FP of both models on the 47 held-out scenes, 2,336 seed-level FPs. They are merged into 767 items: same scene, model and class, with centroids within 5 cm across seeds.
- **Judges:**
  - A Sonnet judge judged every item, and a second Sonnet judge every 5th batch (156 items).
  - An independent Opus judge judged every item. Opus is final (amendment 2).
- **Agreement:** Sonnet and Opus agree on 686 of 767 (0.89, κ 0.75), and the two Sonnet judges on 141 of 156 (0.90, κ 0.81). The commonest disagreement is "duplicate" against "absent from the labels" (31 items, both ways).
- **Large set, all three seeds, Opus final.** Intervals are 95 % scene bootstraps. Sizes are the largest box side of the item's representative node.

  | Category (final) | SAM 3 (1,329 FPs) | Grounding DINO + SAM 2.1 (482 FPs) |
  |---|---|---|
  | real object, absent from the labels | 0.80 [0.75, 0.85] | 0.60 [0.46, 0.73] |
  | of these, smaller than 0.5 m | 0.64 [0.58, 0.70] | 0.38 [0.26, 0.51] |
  | real object, labelled as another GT thing | 0.11 | 0.19 |
  | duplicate or fragment | 0.05 | 0.11 |
  | part of furniture or structure | 0.00 | 0.07 |
  | nothing there | 0.03 | 0.00 |
  | right object, beyond τ | 0.00 | 0.02 |
  | unsure | 0.00 | 0.01 |
  | real objects, both categories | 0.91 [0.87, 0.95] | 0.79 [0.69, 0.88] |
  | objects of 0.5 m or more, any category | 231 (0.17), 216 of them real | 147 (0.30), 108 of them real |

- **Precision against what is in the room** (large set, all seeds; class-agnostic upper readings):

  | Counted as correct | SAM 3 | Grounding DINO |
  |---|---|---|
  | nothing (labels only) | 0.133 | 0.224 |
  | small real objects absent from the labels | 0.69 [0.64, 0.74] | 0.52 [0.41, 0.63] |
  | all real objects absent from the labels | 0.83 [0.78, 0.87] | 0.69 [0.58, 0.79] |

- **Sensitivity:**
  - **Judge.** With Sonnet as final, the real-object share is 0.89 and 0.84, and precision is 0.67 and 0.56 (small) and 0.80 and 0.74 (all unlabelled).
  - **Seed 0 alone.** The shares are the same to two decimals.
  - **Scene-exclusion rule** (28 scenes kept): SAM 3 hardly changes (all-unlabelled precision 0.79). Grounding DINO's unlabelled share falls to 0.47 [0.34, 0.61] and its all-unlabelled precision to 0.59 [0.49, 0.71]. Much of Grounding DINO's unlabelled-object share is in single-class-dominated rooms.
  - **Other blocks.** Real objects are 0.85 (SAM 3) and 1.00 (Grounding DINO, 24 FPs) of the evaluation-scene FPs, and 0.92 and 0.90 on the extended scenes.
- **Commonest predicted classes** among the small unlabelled real objects: paper (327 seed-level FPs), bottle (201) and box (108) for SAM 3; bottle (48), computer tower (36) and box (30) for Grounding DINO.
- **Checks:**
  - An independent Opus recount from the raw files reproduced every number above. It confirmed that the per-scene FP totals of `b3.json` equal the merged items.
  - An adversarial Opus check of 40 "absent from the labels" verdicts (20 per model, chosen by hash) upheld 38. It refuted 1 (plant foliage whose labelled pot is within 0.5 m: the plant/pot split again) and left 1 unclear (a cube that may be a seat).
  - In about 36 of the 40 the predicted class is right or a close synonym. So these are mostly missing labels, not misnamed objects.
- **Caveats:**
  - 8 SAM 3 items merge 2–4 nodes of the same seed (63 seed-level FPs under one verdict).
  - 40 items lie within 2 cm of the 0.5 m size cut.
  - The verdicts are agent-judged.

**Against the declared sample:**
- The full set confirms the sample within its intervals.
- Real objects are 0.79–0.91 of the FPs across models and judges, against 0.82–0.94 in the sample.
- Small unlabelled real objects are 0.38–0.64, against 0.37–0.59.
- Precision with the small ones counted as correct is 0.69 and 0.52, against 0.65 and 0.55 at seed 0 in the sample.

## Human check of the FP verdicts (2026-12-15, 17:01–20:37; written up after revision 5)

- **Design** (a check page on a local dashboard, which is not published): the sample was fixed at 14:44, before the check, and not changed since. Within each stratum listed here, in this order, the item ids were sorted and the given number drawn with Python's `random.Random(20261216).sample`; then the cards were shuffled with the same generator. The sample is 40 of the 767 adjudicated items, seed 20261216, stratified by model and Opus category with a fixed allocation, not a proportional one. SAM 3: 8 absent from the labels, 4 another label, 3 duplicates, 1 furniture part, 3 nothing there, 1 other (right object beyond τ, or unsure). Grounding DINO: 8, 4, 3, 3, 0 and 2. Each card shows two crops; the checker answers "is there a real object of roughly this kind here?" (yes / no / unsure), counting an object whether or not the benchmark labels it, before the card shows the agents' verdict, and may change the answer afterwards.
- **Page changed during the check.** After card 1 (answered 17:04), prompted by the author's requests (a comment field, a plainer reveal), the page was changed (0836e73, 17:09): the instruction now also counts an object that is already in the graph as another node, the reveal was reworded, and the page judges agreement on "object present" instead of the strict two-category rule it used at first. Cards 2–40 were answered on the changed page (card 2 at 18:10).
- **Checker:** the author, alone; started 17:01, saved 20:37. The result file is not part of this repository; only counts are used here.
- **Counts** (recomputed by the executor from the raw `answer` and `agents_final` fields and again by an independent Opus verifier; they match two earlier counts by other agents):

  | Opus category | Items | His final answer |
  |---|---|---|
  | real object, absent from the labels | 16 | yes 16 |
  | real object, labelled as another GT thing | 8 | yes 8 |
  | duplicate or fragment | 6 | yes 6 |
  | right object, beyond τ | 2 | yes 2 |
  | unsure | 1 | yes 1 |
  | part of furniture or structure | 4 | yes 2, no 2 (both changed after the reveal) |
  | nothing there | 3 | yes 2, unsure 1 |

- **Changed answers:** 2 (cards 31 and 33, both Grounding DINO furniture parts), each changed to "no" 5.2 s and 3.3 s after the first answer, that is after the reveal. The page records only the final answer and the time of the last change, so the first answer was "yes" or "unsure" unless he changed it more than once within those seconds. As far as the page records, he answered "no" on none of the 40 items before the reveal.
- **Agreement on "is an object there"** (agents: present for the two real-object categories, duplicates and right object beyond τ; absent for furniture parts and nothing there): 34 of 38 items where both gave a yes or no, 32 of them with his answer before the reveal. By model: SAM 3 15 of 18, Grounding DINO 19 of 20 (17 before the reveal). All 4 disagreements are items where he saw an object and the agents did not: 2 furniture parts (predicted as computer tower and speaker) and 2 nothing there (predicted as plant and picture).
- **Under the strict definition** (the page's original rule and the report's "real": the two real-object categories only): 26 agree, 13 disagree, 1 not compared. The 13 are mostly duplicates and right-object-beyond-τ items, which the question does not separate from real objects; this count is not used.
- **Category after the reveal:** he marked 31 cards, agreed with the agents' category on 30 and disagreed on 1 (card 1, a Grounding DINO duplicate he would call absent from the labels). This is not blind and is not used in the report.
- **What the check does not test:** it tests only whether an object of roughly the predicted kind is there; the question told him to ignore whether it is labelled (and, from card 2, whether it is already in the graph). So it does not separate "absent from the labels" from "another label", and it does not test the duplicate category (a card shows the nearest labelled thing in 0.5 m, not the graph node the item duplicates). The 34 of 38 is not an agreement rate over the 767, because of the fixed allocation. "Before the reveal" means only that the card had not yet shown the verdict; the verdicts of all 767 items were viewable on the FP page from 14:18.
- **Report:** one bullet under the full adjudication's checks in §4.11, and a clause in its caveats (revision 6).

## Notes from the final self-check (2026-12-15 night)

- **Sources of four report numbers that no committed file held** (all reproduced from saved outputs):
  - §4.11 and §5, "72 / 35 frames visible": medians of frames visible over SAM 3's large-set misses lost at the support ratio (141 units) and with masks only below the threshold (117 units), from `outputs/a13/fn/extra.py` (output saved as `outputs/a13/fn/extra.txt`). Grounding DINO: 94 (29 units) and 53.5 (308 units).
  - §4.11, "by +0.020, all of it from fix 1": Grounding DINO's D-6 criterion on the selection scenes and the diagnosis half (undefined F1 left out) is 0.2267 frozen, 0.2464 with fix 1 + fix 2 and 0.2486 with fix 1 alone (`outputs/a13/v2/extra.txt`).
  - §4.11, the intervals of the declared sample: "of these, smaller than 0.5 m" 0.59 [0.50, 0.68] and 0.40 [0.32, 0.49] are 95 % Wilson intervals on 71 and 48 of 120 sampled FPs; the seed-0 precision with the small ones counted as correct, 0.65 [0.58, 0.72] and 0.55 [0.48, 0.61], carries that interval through precision = labels-only precision + (1 − labels-only precision) × share (0.150 and 0.242 labels-only).
- **Fix 2's freeze rule.** Amendment 3 says a fix-2 configuration that raises the criterion is frozen as v2 (with fix 1). It was read as "fix 2 must add to fix 1". Read literally (fix 1 + fix 2 against frozen), Grounding DINO's v2 would have qualified, by +0.020, all of it from fix 1 (above). Under that reading a v2 equal in effect to fix 1 would have run once on the confirmation half and the evaluation scenes; it was not run. Report §4.11 states this reading.
- **Corrections in report revision 7** (revision 6 is tagged `rev6-check` in the private development history):
  1. §7 said that on the development scenes lowering either threshold or using fix 2 "did not pay off by the declared rule". Under the declared D-6 convention Grounding DINO at `min_score` 0.35 ties the frozen point (0.2173 against 0.2169), as §4.11 has said since revision 4. Wrong since the first revision-3 version (36dc748); §7 now states the tie.
  2. §5 item 9 gave 18 % for SAM 3's FPs of 0.5 m or more; the §4.11 table, §6 and In-short give 17 % (231 of 1,329, representative node). The 18 % is this notebook's fused-box count (234 of 1,329, above), which stays as it is. Wrong since 11feeda (15 Dec 11:55).
  3. In-short, §4.11 and §6 said the FPs of 0.5 m or more are objects "that ScanNet++ labels but our thing definition excludes". Nobody checked that ScanNet++ labels them, and 15 (SAM 3) and 39 (Grounding DINO) of them are not real objects. They now read "predictions of 0.5 m or more; the real objects among them, 16 % and 22 % of all FPs, are ones our thing definition excludes (whether ScanNet++ labels them was not checked)". The 91 % / 79 % real-object shares and the precision readings are unchanged. Wrong since 36dc748.
  4. §4.11 "Reference points" and §8 item 2, from the researcher's literature re-check: the AP range is 8–26 under different protocols (not 8–25 on one footing), the small-object remark concerns ScanNet++'s supervised baselines, and SAM 3's 2D lead is given with its benchmarks (SA-Co/Gold, LVIS) instead of "on web images". Wrong since 11feeda and 36dc748 (§4.11) and 2297d1b (§8, 14 Dec).

## Report revision 8 (2026-12-24, after the talk)

Revision 8 prepares the report for publication. It follows an audit of revision 7 by agents, whose findings were checked by verifier agents. **No measured result changed**, and the generated tables between the markers are the same as in revision 7. Numbers that are new in the text come from committed files or from the simple calculations stated here.

**Structure:**
1. Author and date are given, and "In short" comes first. The revision history and "About this report" moved to §9. Section numbers are unchanged; only the heading of §4.2 has new words (item 6).
2. "In short" defines what counts as found, marks the selection F1 as in-sample, adds in-vocabulary recall on the large set (203/586 and 139/586), and explains "rule GT", "development set", "confirmation half" and the selection rule at first use.

**Claims narrowed or corrected:**
3. **The oracle ceiling.** "So the segmenter stage is the bottleneck" is replaced. Oracle masks mostly pass our support filter, so the ceiling does not separate mask quality from the filter; on the large set SAM 3 loses about as many in-vocabulary things at the filter (22 % of its misses) as at the score threshold (18 %, and 3 % with no mask at any score). GT masks also include out-of-vocabulary things.
4. **Precision readings** (In short). "Counting the unlabelled real objects as correct, 0.83 and 0.69" gave only the upper of the two readings of §4.11. Both are given now, 0.69 / 0.52 with the small objects only and at most 0.83 / 0.69 with all of them.
5. **Label errors.** "Mostly edges, merges and class names" left out the third-largest group, things that are not small things.
6. **Few-view objects** (§4.2). The heading said "account for much of" the drop; the few-view units close 27 % (SAM 3: 0.200 → 0.280, against 0.492) and 37 % (Grounding DINO: 0.105 → 0.220, against 0.413) of the recall gap. It now says "explain part of".
7. **"0 frames" cups** (§4.2). The bin means "never 50 depth pixels in a stored frame", not "invisible". The 5 matches below 3 frames are explained.
8. **Medians of Grounding DINO's best scores** (§4.2). 26 of the 45 removed in-vocabulary things have no correct mask at any stored score and count as 0; this was not said.
9. **H-3** (§4.3). The verdict stands under the declared rule, but it uses point estimates whose intervals overlap on two scenes, and the two frozen points are not at equal precision.
10. **Recall difference between the models** (In short, §4.10, §4.12, §8). It holds at the frozen operating points. The precision–recall curves cross, so it is partly a choice of operating point.
11. **Threshold ranks** (In short, §4.12, §6). 12th and 4th are ranks by the D-6 mean, over differences of at most 0.03 and without intervals. By pooled F1 they are 5th and 3rd, recomputed from `docs/tables/n15_pr.json`. "The D-6 optimum does not carry over" became "the best setting differs between the two scene sets".
12. **Depth source** (§4.5). "Because most of its losses come before lifting" was too strong for identical matches, and zero-width intervals do not prove a zero difference. The intervals treat the seeds as independent and leave out scene variation; both are said now.
13. **Class-agnostic matches** (§4.7, §5 item 8). The 8 extra matches are not cup/mug mix-ups, since cup and mug are one scored class. §5 said "cup/mug, picture/poster".
14. **Poses on cc5237fd77** (§5 item 7). "Put objects on the wrong anchor and split tracks" was not measured. The text now says that masks from the affected frames are lifted to the wrong place.
15. **Out-of-vocabulary things** (§5 item 5). "Nearly all of them are never segmented" is replaced by the counts, 12 of 18 and 16 of 18 units.
16. **Size rule with the wider vocabulary** (§4.13). "About a fifth" is 23 % (0.220 → 0.170).
17. **Human check** (§4.11). The four disagreements could also mean that the question invites a yes; without control items the check cannot tell.
18. **Literature range** (§4.11). The ranges now start at 9 (ScanNet200) and 10 (ScanNet++ subset), because lower published values had been left out. Both upper ends come from one unreviewed preprint.

**Added:**
19. **How much was tuned** (§3): the six settings per model, the values tried, the frozen values and the three selection rounds. All values tried in the last round are those read from its grid files (`docs/tables/n16_loso.json`). The effect of the cup/mug merge is given (0.260 → 0.304 and 0.326 → 0.364): it accounts for the whole gain of the last round. The text first said that no cross-validation over the selection scenes was run; item 26 replaces that sentence.
20. **Method text that matches the code** (§2): mask cleaning, the fusion and association assignments (they maximise the number of joins first), the definition of detected and expected frames in the support ratio, and that the relation stage does not see the other removed things.
21. **What anchor accuracy measures** (§4.4): agreement with rule-derived GT edges; and why the trivial baseline is weak.
22. **Limitations** (§6): the effect of the 25 % removal fraction on precision, with a rough calculation (TP scaled by 2 and 4 with the same FPs: 0.13 → 0.23 → 0.38); lens distortion (computed from one iPhone camera's distortion coefficients); the vocabulary, which was built from label counts that include the held-out scenes; the instability of SAM 3's settings; two analyses declared in D-6 and not done; no negative control in the FP judging (also in §4.11).
23. **Related work** (§8): REACT, Khronos and the 3RScan rescan papers; and that the Grounding DINO checkpoint size alone does not explain the difference to the published 2D gap.
24. **Dataset citation** (§1) and a table of worked examples in place of the picture gallery (§5), because the pictures show ScanNet++ frames.
25. **§9**: a table of declaration and first-result commit times, the note that commit hashes and tags refer to a private development history, the pointer to `docs/REPRODUCE.md`, and where the post hoc scripts and verdicts are.

**Changed after a second reading, before publication:**
26. **Leave-one-scene-out check** (§3, §6, §9). It was run on 24 December (notebook 16), and its result replaces the sentence that no cross-validation was run.
27. **"In short"** is cut to the task, one table of pooled scores and the main causes. Its other statements were already in §3, §4.11, §4.12 and §4.13, or moved: the scale block to §1, the limits of the oracle ceiling to §4.3, in-vocabulary recall on the large set to §4.10. Items 2, 4, 10 and 11 above describe the longer version.
28. **Precision wording.** "Precision is largely an artefact of incomplete labels" became "much of the low precision appears to come from incomplete labels and from our own size mismatch", because the judging had no control items. "Are real objects" became "were judged to be real objects".
29. **"Well-seen".** For the 36 % / 25 % recall the text now says "in the vocabulary and visible in at least 3 stored frames". "Well seen" keeps its other meaning, more than 25 frames.
30. **Few views** (§4.2). "About a quarter to a third of the drop" became the two values, 27 % and 37 %.
31. **Published verdicts.** `docs/tables/n13_verdicts.json` holds the false-positive verdicts only. Revision 8 first said that it also holds the label-audit verdicts.
32. **Figures.** Legends, labels and colours of three plots changed (`selection_vs_heldout`, `stage_loss`, `pr_curve`); their values did not.

**In the notebooks.** Dated notes were added in notebook 08 (frames visible) and above in this one (short answer, bigger objects). Host names, private paths and references to unpublished tools were replaced by neutral wording in both.
