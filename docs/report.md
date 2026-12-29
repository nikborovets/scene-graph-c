# Inserting small objects into a 3D scene graph from posed RGB-D: Subproject C report

**Nikolai Borovets** · Revision 9, 29 December 2026 · DTL Track D "Living Scene Graphs", subproject C

How the tables are generated, the revision history, the use of AI and the costs are in §9. Codes such as D-6 and H-1 refer to entries in [decisions.md](decisions.md) and [hypotheses.md](hypotheses.md).

**In short:**
- **Why.** A robot that has to fetch a cup must know which table or shelf the cup is on. Small objects move often, so this part of a 3D scene graph is the first to go out of date.
- **Task.** About 25 % of the small objects are removed from the ground-truth (GT) graph of a ScanNet++ room. A pipeline has to find them in posed iPhone RGB-D frames and put them back. Two segmenters share one 3D pipeline: SAM 3, and Grounding DINO + SAM 2.1.
- **Found** means an inserted node of the same class (cup and mug count as one) with its centre within 0.25 m of the removed object's, matched one-to-one. Every other inserted node is a false positive (FP), even if it is a real object that has no label.

| Scenes | Removed objects | SAM 3: recall / precision / F1 | Grounding DINO + SAM 2.1: recall / precision / F1 |
|---|---|---|---|
| 3 selection scenes (settings chosen here) | 63 | 0.492 / 0.214 / 0.298 | 0.413 / 0.313 / 0.356 |
| 2 held-out scenes (main test) | 105 | 0.200 / 0.175 / 0.187 | 0.105 / 0.314 / 0.157 |
| 5 more held-out scenes (partly looked at before) | 159 | 0.138 / 0.079 / 0.101 | 0.107 / 0.104 / 0.105 |
| 40 more held-out scenes (edges not audited beforehand) | 858 | 0.237 / 0.133 / 0.170 | 0.162 / 0.224 / 0.188 |

*Pooled over the scenes of a row and three random rounds of removal; an object removed in two rounds counts twice. Neither model is shown to be better in F1.*

- **Why objects are missed** (40 scenes, SAM 3 / Grounding DINO; post hoc, §4.11): the class is not among our 24 (42 % / 38 % of the misses), the masks score below the threshold (18 % / 43 %), or the object is detected in too few of the frames where it should be visible (22 % / 4 %).
- **Why precision is low** (§4.11): much of it appears to come from incomplete labels and from our own size mismatch (agent-judged, no control items). Of the FPs on the 40 scenes, 64 % and 38 % were judged to be small real objects without a label. Another 16 % and 22 % are real objects of 0.5 m or more, which our definition of a small object excludes but the pipeline does not filter.
- **Tuning** (§3): six settings per model were chosen on the three selection scenes, so the scores there are optimistic. When the settings are chosen on two of these scenes, mean F1 on the third is 0.219 and 0.259, against 0.304 and 0.364 for the frozen settings.
- **Ceiling** (§4.3): with ground-truth masks, pooled F1 is about 0.86 with SAM 3's settings and 0.56–0.62 with Grounding DINO's. This is an upper bound and does not show whether the masks or our filter are at fault.
- **Versions:** all results in §1 to §6 are those of version 1, the frozen pipeline, or of variants tested against it. A later version 2 of the SAM 3 pipeline was tested once on 20 of the 40 scenes: mean scene F1 0.222 → 0.298 (§7, post hoc). That test uses fuller labels made by AI agents and 100 removal seeds, so its values cannot be compared with the table above.

## 1. Task and setup

**Task.** Given posed RGB-D frames of a scanned room and its scene graph (rooms → anchors such as tables, shelves and cabinets → things), find small objects, place them in 3D and insert each as a thing node, attached to an anchor by an *on* or *in* edge.

**Names.** This report says "thing" for a small object, "anchor" for a piece of furniture and "evaluation scenes" for the two held-out scenes of the main test. The front page, the website and the slides say "object", "furniture" and "2 held-out scenes".

**Benchmark** (the controlled update protocol of the task, D-3):
- **Removal:** remove about 25 % of the small things from the ground-truth (GT) graph, run the pipeline on the frames, and score what comes back.
- **Metrics:**
  - precision, recall and F1 of the inserted nodes, by class and 3D centroid distance (τ = 0.1 / 0.25 / 0.5 m, one-to-one matching). The headline is class-aware at τ = 0.25 m: a removed thing is found if an inserted node of the same class has its centroid within 0.25 m, and every unmatched inserted node is an FP. The nodes that stayed in the graph are not scored;
  - anchor accuracy (the right anchor);
  - centroid error.
- **Seeds:** three removal seeds per scene. Pooled counts are over (seed, thing) units.

**Data:**
- **Scans:** [ScanNet++](https://scannetpp.mlsg.cit.tum.de/scannetpp/) (Yeshwanth, Liu, Nießner and Dai, *ScanNet++: A High-Fidelity Dataset of 3D Indoor Scenes*, ICCV 2023), used for non-commercial research: iPhone scans (RGB at 1920×1440, LiDAR depth at 256×192, COLMAP poses) and the laser-scan mesh with instance annotations.
- **GT graphs:** built from the annotations with a gravity-aligned on/in rule (D-32).
- **GT audits:** visual audits by an Opus agent on rendered crops (D-3; an Opus verifier re-judged 8 verdicts).
  - On the rule-check scenes acd95847c5 and f9f95681fd, all 58 things were viewed. Two had wrong edges, both towels on f9f95681fd.
  - On the evaluation scenes, 64 things were checked in two rounds. The rule agreed with the audit on 51 of 64 (0.80, Wilson 0.68–0.88), and 13 edges were corrected.
  - The 15 corrections of the five main scenes are in `gt_corrections/`. About 4 wrong edges may remain among the 75 unchecked ones.
  - The extended held-out scenes have their own audit (171 things, rule agreement 0.92) and 11 corrections, also in `gt_corrections/` (§4.9). The large held-out set of §4.10 is not audited; its removed things were audited post hoc by agents (§4.11).
- **Scenes:**
  - three selection scenes (cc5237fd77, acd95847c5, f9f95681fd), on which every threshold was chosen (the vocabulary itself comes from label counts over all 50 nvs_sem_val scenes, D-2);
  - two evaluation scenes (0d2ee665be, 9071e139d9), which stayed blind until the configurations were frozen and were then run once (notebook 07).
- **Vocabulary:** 24 thing classes (D-2). Cup and mug are scored as one class (`class_merges`).
  - GT labels outside the vocabulary still count as removed things.
  - Recall over all removed things and recall over in-vocabulary things are always reported separately.

**Scale:**
- Five scenes for the main results: three for selection and two held out.
- Part B adds five more held-out scenes with an audited GT (the "extended held-out" block, §4.9), and a larger set of 40 held-out scenes with a "rule GT", meaning that the graph edges come from the automatic on/in rule and were not audited beforehand (§4.10; its removed things were audited post hoc in §4.11). Both are reported as separate blocks and never pooled into the main result.
- For the five main scenes, 5–23 removed things per seed and scene (7, 9, 5, 12 and 23); the extended scenes have 4–20, and the 40 large-set scenes 0–62 (858 units in all, about a fifth of them in one scene).
- Three removal seeds that share things.
- On the main scenes the intervals are wide, and differences of one or two matches cannot be resolved.
- Neither segmenter is shown to be better in F1. On the 40 large-set scenes, SAM 3 has resolvably higher recall and Grounding DINO + SAM 2.1 resolvably higher precision (post hoc scene bootstrap, rule GT; §4.10). This compares the two frozen operating points, not the models in general: Grounding DINO at a lower score threshold reaches similar recall (§4.12).

**Two segmenters (D-6)**, compared in the same 3D pipeline:
- SAM 3 with one text prompt per class;
- Grounding DINO (base) boxes from one joint prompt, refined by SAM 2.1.

## 2. Pipeline

1. **Segmentation:**
   - Masks are stored once per frame for every COLMAP frame: 7,353 frames over 10 scenes, 7.25 GPU-hours for both models, plus 26,531 frames over the 40 large-set scenes (20.8 GPU-hours, §4.10).
   - At run time they are filtered by score threshold, same-class and cross-class mask NMS, and a minimum mask size (`segdet.py`).
2. **Lifting and cleaning:**
   - Each mask is resized to the depth resolution and lifted with iPhone depth (or mesh-rendered depth, for the comparison) and the COLMAP pose.
   - Depth beyond 4 m and flying pixels are removed. Each mask is eroded by 1 px at depth resolution (unless fewer than 4 px would remain), depths more than 2.5 MAD (at least 1 cm) from the mask median are dropped, and at least 3 points are required (`lifting.py`, `cleaning.py`).
   - The camera is treated as a pinhole; lens distortion is ignored (§6).
3. **Fusion** (`fusion.py`, v3):
   - Per frame, detections are assigned one-to-one to same-class tracks (Hungarian). A pair is allowed if at least 10 % of the detection's points lie within 3 cm of the track, or else if the centroids are within 0.15 m.
   - The assignment first maximises the number of joins and then prefers overlap to distance. So among close same-class things, a detection that overlaps its own track can still join a neighbouring track by distance.
   - Outlier views are rejected, and a post-merge joins tracks that overlap and are never seen together.
   - An object is kept only if it was detected in at least k frames and has a GT-free *support ratio* of at least `min_support` (`support.py`).
   - The ratio is detected frames over expected frames. A frame is expected if at least half of 64 sampled object points project inside the image, within 4 m and not hidden by more than 10 cm in the depth map in use (iPhone depth for the operating points). Detected frames always count as expected.
   - Detected frames are those whose view survived the outlier rejection. A frame with a rejected view is not counted as detected, but it still counts as expected if the object passes the visibility test there. The k filter uses the same kept frames.
4. **Association** (`association.py`): each fused object is matched one-to-one to a remaining node by class and centroid distance within a gate g, or inserted as new.
   - The assignment maximises the number of matched pairs before it minimises distance. So among close same-class things, an object can be matched to an undetected neighbour's node instead of being inserted. Absorption by a remaining node, from any cause, cost SAM 3 1 of 105 evaluation units and 8 of 159 extended units (notebooks 07, 11), and 5 of 69 units on 9071e139d9 with oracle masks (§4.3).
   - The visual-embedding term (§4.6) is off in the operating points.
5. **Relation** (`relation.py`): the D-32 rule assigns *on* (resting on a top or shelf plane) or *in* (inside a container's box) to one of the anchors.
   - The planes, floor and support points come from the mesh of the anchors and of the remaining G′ things, which is the same kind of evidence the GT rule uses, but without the removed things. A thing that stood on another removed thing can therefore lose its parent. Only the inserted object's geometry is predicted.
   - The inference side uses a 5 cm plane tolerance and a 5–95 % point clip, to absorb iPhone depth noise (D-32 amendment). The GT side keeps 2 cm and no clip.
6. **Insertion and scoring** (`insertion.py`, `benchmark.py`):
   - Every run writes a self-describing folder (`docs/run_outputs.md`): a manifest (code revision, full config and its hash, vocabulary sha1, the frozen file's sha1, input paths and sizes), a summary and per-seed files.
   - Each removed thing is traced to the first stage where it was lost (the recall decomposition).

The frozen operating points (`configs/frozen/`, notebook 06), as (score ≥, containment NMS, fusion overlap, min_support, k, gate):

| Model | Frozen cell |
|---|---|
| SAM 3 | (0.7, off, 0.1, 0.8, 3, 0.25 m) |
| Grounding DINO + SAM 2.1 | (0.4, off, 0.1, 0.2, 3, 0.15 m) |

Both use iPhone depth, all frames and vocabulary v2. The values tried for each setting are in §3.

## 3. Benchmark protocol and guard rails

- **Blind evaluation:**
  - The two evaluation scenes were chosen before any result (D-5). Their segmentation was computed and stored blind.
  - The pipeline refuses them unless given a frozen config file and an explicit evaluation flag. The check runs before any input is read (`pipeline.check_evaluation_access`).
  - After the evaluation run, the guard also admits declared *analysis variants* of the two operating points: depth source, frame policy, oracle masks, the embedding term and, in part B, the pose source (D-6 amendment).
  - Part B guards the five extended scenes and the 40 large-set scenes the same way (`EXTENDED_EVALUATION_SCENES`, `HELD_OUT_B3_SCENES`).
  - **Guard history:** the evaluation run and the 46 analysis runs of notebook 08 used the first version of that guard.
    - An adversarial review afterwards found four loopholes.
    - None was used: all 10 files equal base + declared changes in a full-dict comparison.
    - They were closed in 5e800d3 with no re-run, since only validation changed. The guard now compares the full config digest.
- **Frozen configs, chosen by a rule declared before the final rounds:**
  - **Rule (D-6):** for each combination of settings, the highest mean class-aware F1 at τ 0.25 over the three selection scenes; within 0.01 of that, the smallest worst-case shortfall; then the earlier cell.
  - The rule was amended once after development results (one scene → three), and one deviation was declared (no edge extension in v4/v5).
  - The final regrid had 1,440 cells per scene for SAM 3 and 1,200 for Grounding DINO + SAM 2.1. The configs were frozen even where an axis sat on a grid edge (notebook 06). The values tried and the earlier rounds are listed under "How much was tuned" below.
- **Changes made after seeing non-evaluation results, disclosed** (notebooks 05, 06; D-2, D-6, D-32):
  - the cup/mug scoring merge. It raised the mean selection F1 of the frozen cells from 0.260 to 0.304 (SAM 3) and from 0.326 to 0.364 (Grounding DINO) (notebook 06);
  - the GT subtypes "piano book" and "delivery bag";
  - the inference-side relation geometry (5 cm, 5–95 %), picked from 7 variants on the selection scenes after the oracle anchor errors. It affects anchors only, not which things are found: with oracle masks, the right anchors rose from 14 to 25 of 27 on acd95847c5 and from 6 to 12 of 15 on f9f95681fd (notebook 05);
  - the selection-rule amendment above (from one scene to three; made before any evaluation run);
  - a Grounding DINO chunked-prompt test, which lost its declared A/B, so the joint prompt was kept.
  - The evaluation scenes stayed blind throughout.
- **GT corrections:**
  - The 2 rule-check corrections were made before the v4/v5 rounds; v1–v3 had scored the uncorrected edges.
  - The 13 evaluation-scene corrections were made before the evaluation run (D-3).
- **Pose quality (D-33):**
  - Some COLMAP poses are wrong by several degrees and tens of centimetres. On cc5237fd77, 47 of the frames that PnP can verify are off by ≥ 3° or ≥ 10 cm, the worst two (frames 6940 and 7620) by about 8–11° / 27–38 cm and 10.5–10.8° / 25–26 cm (notebook 01).
  - **Evaluation-side rule:** drop frames whose median |iPhone depth − mesh depth| exceeds 6 cm. It drops 81 / 7 / 3 / 2 / 19 frames on cc5 / acd / f9f / 0d2 / 9071.
    - It is used for GT-rendered artefacts (visibility, best views, crops) and in the depth-source analysis.
    - The operating points and the reported oracle ceilings use all frames.
  - The GT-free ARKit pose flag lost on the selection scenes.
- **Reproducibility:**
  - Re-running the frozen configs on the three selection scenes reproduces every output file except `manifest.json` (notebooks 06, 08).
  - The evaluation runs were never repeated, by design.
- **Pre-declaration:** every run and test statistic of notebooks 08–12 was declared in a committed entry before it ran (the post-hoc analyses of notebooks 11 and 12 were not, and are labelled so), with one exception: the notebook 09 node embeddings, an input, were computed about a minute before the commit. The commits are in the private development history; §9 lists their times.
  - Notebook 09 records two deviations: E1 and E2 ran at two commits, and the hash of the E1 cell differs from the variant file's (weight 0 vs 0.0).
  - A few descriptive numbers were added afterwards and are marked as such.

### How much was tuned

Six settings per model were searched as a full grid on the three selection scenes (63 removed units). The last round, whose pick is frozen:

| Setting | What it controls | SAM 3: values tried | Frozen | Grounding DINO + SAM 2.1: values tried | Frozen |
|---|---|---|---|---|---|
| score threshold | minimum detection score | 0.5, 0.6, 0.7, 0.8, 0.9 | **0.7** | 0.2, 0.3, 0.4, 0.5, 0.6 | **0.4** |
| containment NMS | nested masks of one class: keep all, the larger, or the higher-scoring | off, larger, higher score | **off** | off, larger, higher score | **off** |
| fusion overlap | share of points needed to join a track | 0.1, 0.25 | **0.1** (lower edge) | 0.1, 0.25 | **0.1** (lower edge) |
| min_support | minimum support ratio (§2) | 0.3–0.8 in steps of 0.1 | **0.8** (upper edge) | 0.1–0.5 in steps of 0.1 | **0.2** |
| k | minimum number of detected frames | 3, 4, 6, 8 | **3** (lower edge) | 2, 3, 4, 6 | **3** |
| gate | association distance | 0.15, 0.25 m | **0.25 m** (upper edge) | 0.15, 0.25 m | **0.15 m** (lower edge) |
| combinations | | 5 · 3 · 2 · 6 · 4 · 2 = 1,440 | | 5 · 3 · 2 · 5 · 4 · 2 = 1,200 | |

- **All six axes** of the last round, as read from its grid files, are stored in `docs/tables/n16_loso.json`.
- **Grid edges.** Two axes had only two values, so any pick is on an edge. For SAM 3, min_support and k are also on an edge, so better values may lie outside the grid.
- **One more choice** was checked at the chosen cells: using all frames beat dropping the frames with a GT-free pose flag, by 0.043 (SAM 3) and 0.012 (Grounding DINO) (notebook 06).

This was the third selection round with real masks on the same three scenes. Cells are (score, containment NMS, fusion overlap, min_support, k, gate), and F1 is the mean over the three scenes:

| Round | SAM 3: combinations, pick, mean F1 | Grounding DINO + SAM 2.1: combinations, pick, mean F1 |
|---|---|---|
| 1 (notebook 04) | 324; (0.7, –, 0.1, 0.5, 4, 0.15 m); 0.217 | 225; (0.4, –, 0.1, 0.2, 3, 0.15 m); 0.326 |
| 2 (notebook 05) | 1,440; (0.8, off, 0.1, 0.6, 8, 0.25 m); 0.262 | 960; (0.4, off, 0.1, 0.2, 3, 0.15 m); 0.326 |
| 3 (notebook 06), frozen | 1,440; (0.7, off, 0.1, 0.8, 3, 0.25 m); 0.304 | 1,200; (0.4, off, 0.1, 0.2, 3, 0.15 m); 0.364 |

In round 1 there was no containment setting, the fusion overlap was fixed at 0.1, and the values tried for the other settings are not listed in the notebook.

- **Stability.** Grounding DINO's pick was the same in all three rounds. SAM 3's score threshold, min_support and k changed each time, so its optimum is poorly determined by 63 removed units.
- **The rise in the last round comes from the scoring change, not from the search.** Without the cup/mug merge, the frozen cells score 0.260 (SAM 3) and 0.326 (Grounding DINO), about the same as the round 2 picks.
- **The selection F1 is in-sample.** The mean scene F1 falls from 0.304 on the selection scenes to 0.184 on the two evaluation scenes and 0.161 on the 40 large-set scenes (SAM 3), and from 0.364 to 0.163 and 0.189 (Grounding DINO). A scene with undefined F1 counts as 0. The scenes also differ in difficulty, so the drop is not a measure of overfitting alone.
- **Leave-one-scene-out check** (post hoc, 24 Dec, notebook 16). The selection rule was applied to two selection scenes at a time and the chosen settings were scored on the third, from the stored grids of the last round.

  | Mean F1 over the three folds | SAM 3 | Grounding DINO + SAM 2.1 |
  |---|---|---|
  | on the two scenes used for choosing | 0.307 | 0.374 |
  | on the left-out scene | 0.219 | 0.259 |
  | frozen settings on the left-out scene | 0.304 | 0.364 |
  | best settings of the left-out scene (a ceiling) | 0.351 | 0.408 |

  - The choice depends on cc5237fd77. Without it, both models get another score threshold, and F1 on that scene falls from 0.298 to 0.044 (SAM 3) and from 0.498 to 0.247 (Grounding DINO). With it, SAM 3's settings do not change, and Grounding DINO's change only in k and the gate.
  - The frozen settings have an advantage here, because every left-out scene took part in choosing them. Three folds show how stable the choice is and give no error bar. The vocabulary, the scoring and the design were fixed on all three scenes, so the check does not measure them.
- **Would re-tuning help?** In a post hoc sweep of the two main thresholds (§4.12), the best of the 16 and 15 settings on the 20 confirmation scenes scores only 0.030 (SAM 3) and 0.018 (Grounding DINO) above the frozen point. So re-tuning these two thresholds would not close the gap to the selection scenes.
- **Not searched.** Many other fusion, support and cleaning parameters were set by hand and never varied on real masks (list in notebook 06).

## 4. Results

### 4.1 Where removed things are lost

<!-- table:stage -->
| Model | Scene | Removed (3 seeds) | Never segmented | Lost in lifting | Lost in fusion | Lost in association | Matched |
|---|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 21 | 1 | 0 | 9 | 1 | 10 |
| SAM 3 | acd | 27 | 1 | 0 | 14 | 1 | 11 |
| SAM 3 | f9f | 15 | 1 | 0 | 4 | 0 | 10 |
| SAM 3 | 0d2 | 36 | 12 | 0 | 13 | 2 | 9 |
| SAM 3 | 9071 | 69 | 25 | 0 | 28 | 4 | 12 |
| GDINO + SAM 2.1 | cc5 | 21 | 6 | 0 | 5 | 0 | 10 |
| GDINO + SAM 2.1 | acd | 27 | 10 | 0 | 5 | 0 | 12 |
| GDINO + SAM 2.1 | f9f | 15 | 9 | 0 | 1 | 1 | 4 |
| GDINO + SAM 2.1 | 0d2 | 36 | 23 | 0 | 6 | 0 | 7 |
| GDINO + SAM 2.1 | 9071 | 69 | 65 | 0 | 0 | 0 | 4 |
<!-- /table -->

![Stage loss](figures/stage_loss.png)

**The two models lose in different stages:**
- **SAM 3** segments almost every removed thing on the selection scenes (only 1 never segmented per scene). It loses them at the fusion support filter.
- **Grounding DINO + SAM 2.1** loses most of them before lifting: 113 of its 131 missed units are never segmented, and on 9071e139d9 that is 65 of 69.
- **Lifting** loses nothing anywhere.
- **Association** loses few, by wrong class, a centroid off, or absorption into a remaining node.

### 4.2 Few-view objects explain part of the evaluation-scene drop

<!-- table:vis -->
| Model | Scenes | 0 frames | 1-2 frames | 3-5 frames | 6-10 frames | 11-25 frames | 26-50 frames | >50 frames |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | 5 scenes | 4/20 | 1/3 | 1/9 | 0/14 | 1/9 | 5/24 | 40/89 |
| SAM 3 | selection | – | – | – | – | – | 2/4 | 29/59 |
| SAM 3 | evaluation | 4/20 | 1/3 | 1/9 | 0/14 | 1/9 | 3/20 | 11/30 |
| SAM 3 | cc5 | – | – | – | – | – | – | 10/21 |
| SAM 3 | acd | – | – | – | – | – | 0/2 | 11/25 |
| SAM 3 | f9f | – | – | – | – | – | 2/2 | 8/13 |
| SAM 3 | 0d2 | – | 0/1 | 0/1 | – | – | 2/14 | 7/20 |
| SAM 3 | 9071 | 4/20 | 1/2 | 1/8 | 0/14 | 1/9 | 1/6 | 4/10 |
| GDINO + SAM 2.1 | 5 scenes | 0/20 | 0/3 | 0/9 | 0/14 | 0/9 | 3/24 | 34/89 |
| GDINO + SAM 2.1 | selection | – | – | – | – | – | 1/4 | 25/59 |
| GDINO + SAM 2.1 | evaluation | 0/20 | 0/3 | 0/9 | 0/14 | 0/9 | 2/20 | 9/30 |
| GDINO + SAM 2.1 | cc5 | – | – | – | – | – | – | 10/21 |
| GDINO + SAM 2.1 | acd | – | – | – | – | – | 0/2 | 12/25 |
| GDINO + SAM 2.1 | f9f | – | – | – | – | – | 1/2 | 3/13 |
| GDINO + SAM 2.1 | 0d2 | – | 0/1 | 0/1 | – | – | 2/14 | 5/20 |
| GDINO + SAM 2.1 | 9071 | 0/20 | 0/2 | 0/8 | 0/14 | 0/9 | 0/6 | 4/10 |
<!-- /table -->

![Recall vs frames visible](figures/recall_vs_frames_visible.png)

"Visible" here means that the thing covers at least 50 depth pixels in a stored frame. **"0 frames" therefore does not mean invisible.** SAM 3's 5 matches below 3 frames are four cups on 9071e139d9 that it segments correctly as very small masks (best scores 0.77–0.92; counts in `comparisons.json`, `vis_recall`; classes and scores in `report_facts.json`, fact 1).

**Selection scenes:** every removed thing covers at least 50 depth pixels in at least 33 stored frames.

**Evaluation scenes:** 55 of the 105 (seed, thing) units cover at least 50 depth pixels in 25 frames or fewer.
- On 9071e139d9, the removed books, cups and papers are seen in a median of 2–7 frames (notebook 07).
- Recall on these units is 7/55 for SAM 3 and 0/55 for Grounding DINO + SAM 2.1. For SAM 3 they are 48 of its 84 missed evaluation units.
- **Why:** both frozen configs were tuned without this regime.
  - SAM 3's support filter needs an object detected in at least 3 frames, in at least 80 % of the frames where it should be visible.
  - Grounding DINO's best score for a correct mask of these things on 9071e139d9 (IoU ≥ 0.5 with the GT mask, on frames where the thing covers ≥ 50 depth pixels) is at most 0.21 for the missed classes (book, cup, paper, picture; median 0.00–0.16 per class), below its 0.4 threshold. For 26 of the 45 removed in-vocabulary things there is no such mask at any stored score; they count as 0 in the medians. Kettles reach 0.72 and are matched (`docs/tables/report_facts.json`, fact 1; notebook 07).

**Few views explain about 27 % (SAM 3) and 37 % (Grounding DINO) of the drop.** Leaving out the units seen in 25 frames or fewer raises pooled evaluation recall from 0.20 to 0.28 (SAM 3) and from 0.10 to 0.22 (Grounding DINO), against 0.49 and 0.41 on the selection scenes. That closes 27 % and 37 % of the gap. Evaluation things visible in more than 25 frames are still recalled about half as often as on the selection scenes:
- SAM 3: 14/50 vs 31/63;
- Grounding DINO + SAM 2.1: 11/50 vs 26/63.

Out-of-vocabulary things (§4.3) also contribute. Object size may, through composition (the evaluation scenes hold more small and medium things), but no size effect is shown once frames visible are held fixed (§4.10):

<!-- table:sizes -->
| Model | Scenes | small | medium | large |
|---|---|---|---|---|
| SAM 3 | selection | 4/8 | 5/11 | 22/44 |
| SAM 3 | evaluation | 11/40 | 1/35 | 9/30 |
| GDINO + SAM 2.1 | selection | 4/8 | 4/11 | 18/44 |
| GDINO + SAM 2.1 | evaluation | 2/40 | 0/35 | 9/30 |
<!-- /table -->

- 44 of the 63 removed units on the selection scenes are in the large tercile.
- 75 of the 105 on the evaluation scenes are small or medium.
- On the five main scenes the size groups are too small to compare. The 40 large-set scenes show a size difference for both models, confounded with frames visible, and also that few views explain only part of the misses (§4.10).

### 4.3 Selection vs held out, with oracle-mask ceilings

<!-- table:main -->
| Model | Scene | F1 (seed mean) | P pooled [95 % CI] | R pooled [95 % CI] | In-vocab R pooled [95 % CI] | TP/FP/FN pooled |
|---|---|---|---|---|---|---|
| SAM 3 | cc5237fd77 (selection) | 0.298 | 0.22 [0.12–0.36] | 0.48 [0.28–0.68] | 0.48 [0.28–0.68] | 10/36/11 |
| SAM 3 | acd95847c5 (selection) | 0.380 | 0.38 [0.23–0.56] | 0.41 [0.25–0.59] | 0.52 [0.32–0.72] | 11/18/16 |
| SAM 3 | f9f95681fd (selection) | 0.233 | 0.14 [0.08–0.24] | 0.67 [0.42–0.85] | 1.00 [0.72–1.00] | 10/60/5 |
| SAM 3 | 0d2ee665be (evaluation) | 0.181 | 0.14 [0.08–0.25] | 0.25 [0.14–0.41] | 0.50 [0.29–0.71] | 9/54/27 |
| SAM 3 | 9071e139d9 (evaluation) | 0.188 | 0.21 [0.12–0.33] | 0.17 [0.10–0.28] | 0.20 [0.12–0.32] | 12/45/57 |
| SAM 3 | **mean: selection / evaluation** | **0.304 / 0.184** |  |  |  |  |
| GDINO + SAM 2.1 | cc5237fd77 (selection) | 0.498 | 0.53 [0.32–0.73] | 0.48 [0.28–0.68] | 0.48 [0.28–0.68] | 10/9/11 |
| GDINO + SAM 2.1 | acd95847c5 (selection) | 0.441 | 0.44 [0.28–0.63] | 0.44 [0.28–0.63] | 0.57 [0.37–0.76] | 12/15/15 |
| GDINO + SAM 2.1 | f9f95681fd (selection) | 0.153 | 0.11 [0.04–0.25] | 0.27 [0.11–0.52] | 0.40 [0.17–0.69] | 4/33/11 |
| GDINO + SAM 2.1 | 0d2ee665be (evaluation) | 0.226 | 0.28 [0.14–0.48] | 0.19 [0.10–0.35] | 0.39 [0.20–0.61] | 7/18/29 |
| GDINO + SAM 2.1 | 9071e139d9 (evaluation) | 0.101 | 0.40 [0.17–0.69] | 0.06 [0.02–0.14] | 0.07 [0.03–0.16] | 4/6/65 |
| GDINO + SAM 2.1 | **mean: selection / evaluation** | **0.364 / 0.163** |  |  |  |  |
<!-- /table -->

![Selection vs held out, with oracle-mask ceilings](figures/selection_vs_heldout.png)

**Held out, both models score much lower:** mean F1 0.304 → 0.184 for SAM 3 and 0.364 → 0.163 for Grounding DINO + SAM 2.1.
- **Model order:** in F1 it flips between the selection and the two evaluation scenes, and flips back on the extended and large held-out sets (pooled F1 0.101 vs 0.105 and 0.170 vs 0.188); the pooled P/R intervals overlap widely. Neither model is shown to be better here. On the 40 large-set scenes the recall and precision differences are resolved in opposite directions (post hoc, rule GT), and no F1 difference is resolved (§4.10).
- **In-vocabulary recall:** on 0d2ee665be it is twice the all-things recall. Half of that scene's removed units (18 of 36; e.g. cutting board, pan, kitchen utensil, toaster) are outside the vocabulary.

**H-3** ("SAM 3 has higher recall at equal precision") **is refuted** for the two models *as frozen, each with its own downstream settings* (not a shared one):
- On the evaluation scenes, SAM 3 has the higher recall (pooled 0.200 vs 0.105) but 14 points lower precision (0.175 vs 0.314), beyond H-3's 5-point margin.
- **Caveat.** The declared rule uses point estimates. On these two scenes the precision intervals overlap (21 of 120 against 11 of 35), so they alone do not resolve the difference; the 40 large-set scenes point the same way (precision −0.091 [−0.135, −0.049], post hoc, §4.10). The two frozen points are not at equal precision, so this does not test H-3's wording directly (§4.12).
- Class-agnostic scoring changes SAM 3's figures (recall 0.286, precision 0.250) but not Grounding DINO's (0.105, 0.314). Part of SAM 3's precision gap is therefore wrong labels, not wrong places, but 6 points remain:

<!-- table:h3 -->
| Scenes | Model | R aware (pooled) | P aware (pooled) | R agnostic (pooled) | P agnostic (pooled) |
|---|---|---|---|---|---|
| selection | SAM 3 | 0.492 (31/63) | 0.214 (31/145) | 0.524 (33/63) | 0.228 (33/145) |
| selection | GDINO + SAM 2.1 | 0.413 (26/63) | 0.313 (26/83) | 0.429 (27/63) | 0.325 (27/83) |
| evaluation | SAM 3 | 0.200 (21/105) | 0.175 (21/120) | 0.286 (30/105) | 0.250 (30/120) |
| evaluation | GDINO + SAM 2.1 | 0.105 (11/105) | 0.314 (11/35) | 0.105 (11/105) | 0.314 (11/35) |
<!-- /table -->

**Oracle-mask ceilings:** the same frozen downstream, run with rendered GT masks instead of a segmenter (notebook 08):

<!-- table:ceilings -->
| Downstream | Scene | F1 model | F1 oracle masks | R model | R oracle | Anchor acc. model | Anchor acc. baseline | Anchor acc. oracle |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.298 | 0.875 | 0.48 | 1.00 | 0.48 | 0.00 | 1.00 |
| SAM 3 | acd | 0.380 | 1.000 | 0.41 | 1.00 | 0.41 | 0.19 | 0.93 |
| SAM 3 | f9f | 0.233 | 1.000 | 0.67 | 1.00 | 0.47 | 0.00 | 0.80 |
| SAM 3 | 0d2 | 0.181 | 0.986 | 0.25 | 0.97 | 0.14 | 0.14 | 0.86 |
| SAM 3 | 9071 | 0.188 | 0.691 | 0.17 | 0.67 | 0.17 | 0.06 | 0.65 |
| GDINO + SAM 2.1 | cc5 | 0.498 | 0.618 | 0.48 | 1.00 | 0.48 | 0.05 | 1.00 |
| GDINO + SAM 2.1 | acd | 0.441 | 0.667 | 0.44 | 1.00 | 0.44 | 0.26 | 0.93 |
| GDINO + SAM 2.1 | f9f | 0.153 | 0.909 | 0.27 | 1.00 | 0.27 | 0.00 | 0.80 |
| GDINO + SAM 2.1 | 0d2 | 0.226 | 0.745 | 0.19 | 0.97 | 0.19 | 0.11 | 0.86 |
| GDINO + SAM 2.1 | 9071 | 0.101 | 0.522 | 0.06 | 0.96 | 0.06 | 0.06 | 0.94 |
<!-- /table -->

- **SAM 3 downstream:** F1 reaches 0.875–1.000 on four scenes but only 0.691 on 9071e139d9.
  - Even with GT masks it loses 23 of 69 units there (`report_facts.json`, fact 2):
    - 16 in fusion: 11 by the k/support filter and 5 merged into another object;
    - 6 at association: 5 absorbed by a remaining node;
    - 1 never segmented.
- **Grounding DINO + SAM 2.1 downstream** (min_support 0.2, gate 0.15 m): recall is at least 0.96 everywhere, but its permissive filter admits duplicates and fragments, so F1 is 0.52–0.91.
- **What the ceiling does not show.** Oracle masks mostly pass the support filter, so the ceiling does not separate bad masks from a filter that is too strict. With real masks on the large set, SAM 3 loses the in-vocabulary things about equally at the score threshold (21 % of all its misses, including things with no mask at any score) and at the support filter (22 %; §4.11). The ceiling is also optimistic in two ways: GT masks include things outside the vocabulary, which the real models are never asked for, and they never contain unlabelled objects.
- **Pooled ceilings.** Pooled F1 is 0.857 on the five main scenes and 0.858 on four of the large-set scenes with the SAM 3 downstream, and 0.620 and 0.557 with the Grounding DINO downstream (notebook 13, post hoc).
- **Anchor accuracy over removed things:** 0.65–1.00 with oracle masks. This is the ceiling of the whole downstream with rendered GT masks, which also cover things outside the vocabulary. Given a match, the anchor is right in 80–100 % of oracle cases (lowest on f9f95681fd: the towels; `report_facts.json`, fact 3), and with real masks everywhere except two cells (§4.4).

### 4.4 Anchors vs the trivial baseline

**Baseline (D-32 item 7):** it takes the same inserted objects and attaches each one *on* the anchor nearest in XY among those whose top lies below the object's centroid. It is a weak baseline: it can never choose the shelf or cabinet that encloses an object, because the top of that anchor lies above the object.

Anchor accuracy over all removed things (pipeline / baseline), from the ceiling table:

| Model | cc5 | acd | f9f | 0d2 | 9071 |
|---|---|---|---|---|---|
| SAM 3 | 0.48 / 0.00 | 0.41 / 0.19 | 0.47 / 0.00 | 0.14 / 0.14 | 0.17 / 0.06 |
| Grounding DINO + SAM 2.1 | 0.48 / 0.05 | 0.44 / 0.26 | 0.27 / 0.00 | 0.19 / 0.11 | 0.06 / 0.06 |

**Given a match, the anchor is right except in two places:**
- three (seed, thing) units of the two towels on f9f95681fd, which hang from a towel bar, a case the on/in rule cannot express;
- SAM 3 on 0d2ee665be: 0.56 vs the baseline's 0.64, over 9 matches (notebook 07).

**What anchor accuracy measures.** ScanNet++ has no relations. The GT edges come from the project's own on/in rule, with the audited corrections of §1, and the pipeline attaches objects with the same rule, reading the GT mesh of the anchors. So anchor accuracy measures agreement with rule-derived GT, given the predicted object geometry. It does not measure relation inference from the images alone. A matched thing without a GT anchor counts as right if the prediction has none either. Errors that the rule makes on both sides stay invisible unless the audit corrected them.

Within that limit, anchor accuracy over all removed things is bounded by recall, not by the relation stage. Type-aware and type-agnostic anchor accuracy are equal in every class-aware setting.

### 4.5 Depth source: iPhone LiDAR vs mesh-rendered depth (H-1, H-2)

**Setup:**
- The task requires this comparison.
- Both frozen configs were run with mesh-rendered depth, everything else identical.
- Each depth source was run on all frames and on the frames kept by the pose rule, because rendered depth hides pose error (D-33).

<!-- table:depth -->
| Model | Scene | R@0.25 iPhone / mesh, all frames | same, pose-rule frames | F1@0.25 iPhone / mesh | R@0.5 iPhone / mesh | Centroid median @0.5 (cm) iPhone / mesh |
|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.48 / 0.43 | 0.43 / 0.43 | 0.298 / 0.261 | 0.52 / 0.48 | 8.6 / 5.8 |
| SAM 3 | acd | 0.41 / 0.37 | 0.41 / 0.37 | 0.380 / 0.376 | 0.41 / 0.37 | 4.1 / 3.1 |
| SAM 3 | f9f | 0.67 / 0.67 | 0.67 / 0.67 | 0.233 / 0.261 | 0.67 / 0.67 | 1.8 / 1.2 |
| SAM 3 | 0d2 | 0.25 / 0.28 | 0.25 / 0.28 | 0.181 / 0.205 | 0.25 / 0.28 | 3.2 / 1.8 |
| SAM 3 | 9071 | 0.17 / 0.17 | 0.20 / 0.17 | 0.188 / 0.188 | 0.20 / 0.26 | 16.9 / 9.9 |
| GDINO + SAM 2.1 | cc5 | 0.48 / 0.48 | 0.48 / 0.48 | 0.498 / 0.498 | 0.48 / 0.48 | 5.9 / 4.4 |
| GDINO + SAM 2.1 | acd | 0.44 / 0.44 | 0.44 / 0.44 | 0.441 / 0.467 | 0.44 / 0.44 | 3.3 / 2.9 |
| GDINO + SAM 2.1 | f9f | 0.27 / 0.27 | 0.27 / 0.27 | 0.153 / 0.153 | 0.27 / 0.27 | 1.3 / 1.0 |
| GDINO + SAM 2.1 | 0d2 | 0.19 / 0.19 | 0.19 / 0.19 | 0.226 / 0.237 | 0.19 / 0.19 | 3.2 / 1.5 |
| GDINO + SAM 2.1 | 9071 | 0.06 / 0.06 | 0.06 / 0.06 | 0.101 / 0.101 | 0.06 / 0.06 | 1.0 / 1.2 |
<!-- /table -->

<!-- table:verdicts -->
| Model | Scenes | Frames | Role | H-1: ΔR@0.25 rendered − iPhone [95 % CI] | H-1 | H-2: paired (seed, thing) units | H-2: median Δcentroid iPhone − rendered, cm [95 % CI] | R@0.5 drop, points | H-2 |
|---|---|---|---|---|---|---|---|---|---|
| SAM 3 | evaluation | all | **declared** | +0.014 [-0.022, +0.056] | inconclusive | 22 | +1.16 [+0.92, +2.50] | +4.3 | refuted |
| SAM 3 | evaluation | pose_rule | **declared** | -0.001 [-0.029, +0.034] | refuted | 24 | +1.16 [+0.92, +2.09] | +2.8 | refuted |
| SAM 3 | selection | all | secondary | -0.028 [-0.072, +0.000] | – (no verdict) | 30 | +0.53 [-0.26, +0.98] | -2.8 | – (no verdict) |
| SAM 3 | selection | pose_rule | secondary | -0.012 [-0.037, +0.000] | – (no verdict) | 31 | +0.58 [-0.07, +1.01] | -1.2 | – (no verdict) |
| GDINO + SAM 2.1 | evaluation | all | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 11 | +0.22 [+0.20, +1.82] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | evaluation | pose_rule | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 11 | +0.22 [+0.20, +1.82] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | selection | all | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 26 | +0.94 [+0.56, +2.17] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | selection | pose_rule | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 26 | +0.76 [+0.36, +1.74] | +0.0 | – (no verdict) |
<!-- /table -->

These intervals treat the three seeds as independent although they share things (the 22 and 24 paired units of H-2 are 16 and 18 distinct things), and they do not include variation between scenes. They are therefore somewhat too narrow; the H-2 verdict does not depend on them. The paired intervals of §4.8 have the same limits.

**H-1** ("rendered depth gives higher recall"; declared for SAM 3 on the evaluation scenes) **is not supported:**
- inconclusive on all frames (+0.014, CI [−0.022, +0.056]);
- refuted on pose-rule frames (−0.001).
- The two labels rest on 5 and 3 discordant (seed, thing) pairs, so the two frame policies do not differ in substance.
- Grounding DINO + SAM 2.1 matches exactly the same things with either depth. Most of its losses (113 of 131) come before lifting, where depth plays no part. Its zero-width intervals only reflect that no unit differs between the two depth sources; they do not show that the true difference is zero.

**H-2** ("sensor depth mainly costs centroid accuracy, by at least 2 cm") **is refuted:**
- the paired median centroid increase is 1.16 cm on both frame policies;
- recall at τ 0.5 drops 4.3 and 2.8 points.

**iPhone depth costs about a centimetre of centroid accuracy, and recall is lost elsewhere.**
- **Caveat:** the unpaired SAM 3 medians on 9071e139d9 at τ 0.5 (16.9 vs 9.9 cm) rest on few matches and are not part of the paired test.
- A separate AI verifier agent recomputed these statistics from the run files (notebook 08).

### 4.6 Association with the visual embedding (H-4)

**Why it was added after the freeze:**
- The task lists association by class, position *and visual embedding*. The CLIP crop embeddings had been computed, but they were not wired in before the freeze.
- They were added as D-9 describes, as one declared, time-boxed analysis round (notebook 09):
  - a fused object's embedding is the normalised mean of its kept views' crop embeddings;
  - a G′ node's embedding comes from its 3 most visible GT-mask crops;
  - a same-class pair within the gate costs `d/g + w·(1 − cos)` and is vetoed if `cos < c_min`.

**Selection:**
- `w` ∈ {0, 1} and `c_min` ∈ {off, 0.6, 0.7, 0.8, 0.85, 0.9} were chosen on the three selection scenes by the D-6 rule.
- The rule kept the baseline for both models:
  - the weight never changes a decision;
  - a veto strict enough to act never adds a TP and only turns correct matches into duplicates. SAM 3 goes from 12 to 36 duplicates at `c_min` 0.9, Grounding DINO + SAM 2.1 from 3 to 18.
- **On the evaluation scenes:** the best cell with the term on (`c_min` 0.6) was run once. It vetoes nothing, so both models score exactly as in the frozen runs (TP, FP, duplicates and anchors identical).

**Why the term does nothing here:**
- **Little to fix:** at most 6 of the 105 evaluation units are lost in association (SAM 3; none for Grounding DINO + SAM 2.1).
- **No separation:** the crop embeddings do not separate same-class instances. On 9071e139d9, SAM 3's allowed pairs have cosines of 0.930–0.993 when object and node are the same instance, and 0.890–0.973 when they are not.

**H-4** ("the embedding lowers duplicate insertions by ≥ 25 % without lowering recall"):
- **SAM 3: refuted**, with 5 → 5 duplicates and recall 0.200 → 0.200.
- **Grounding DINO + SAM 2.1: not testable**, since its main runs have no duplicates on the evaluation scenes.

**Where an embedding could matter:** the class gate, which the term leaves in place.
- Up to 16 of SAM 3's 99 evaluation FPs lie within the gate of a remaining node of another class. 11 of them, on 9071e139d9, are papers and cups next to mugs, papers and posters.
- A class-relaxed, embedding-based match is future work.
- **Caveat:** node and object embeddings come from the same scan, so same-instance cosines are, if anything, optimistic.

### 4.7 τ and class-aware vs class-agnostic

<!-- table:taus -->
| Model | Scene | F1 τ 0.1 aware / agnostic | F1 τ 0.25 aware / agnostic | F1 τ 0.5 aware / agnostic | R@0.25 all / in-vocab (seed means) |
|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.150 / 0.179 | 0.298 / 0.327 | 0.328 / 0.357 | 0.48 / 0.48 |
| SAM 3 | acd | 0.309 / 0.348 | 0.380 / 0.419 | 0.380 / 0.495 | 0.41 / 0.50 |
| SAM 3 | f9f | 0.233 / 0.233 | 0.233 / 0.233 | 0.233 / 0.233 | 0.67 / 1.00 |
| SAM 3 | 0d2 | 0.181 / 0.202 | 0.181 / 0.202 | 0.181 / 0.241 | 0.25 / 0.49 |
| SAM 3 | 9071 | 0.141 / 0.173 | 0.188 / 0.316 | 0.219 / 0.411 | 0.17 / 0.20 |
| GDINO + SAM 2.1 | cc5 | 0.451 / 0.451 | 0.498 / 0.498 | 0.498 / 0.549 | 0.48 / 0.48 |
| GDINO + SAM 2.1 | acd | 0.367 / 0.367 | 0.441 / 0.441 | 0.441 / 0.553 | 0.44 / 0.57 |
| GDINO + SAM 2.1 | f9f | 0.153 / 0.192 | 0.153 / 0.192 | 0.153 / 0.270 | 0.27 / 0.42 |
| GDINO + SAM 2.1 | 0d2 | 0.226 / 0.226 | 0.226 / 0.226 | 0.226 / 0.226 | 0.19 / 0.38 |
| GDINO + SAM 2.1 | 9071 | 0.101 / 0.101 | 0.101 / 0.101 | 0.101 / 0.101 | 0.06 / 0.07 |
<!-- /table -->

- **τ:** class-aware F1 changes by at most 0.03 between τ 0.25 and τ 0.5. Class-agnostic F1 rises by up to 0.11.
- **Centroid error:** the seed-mean centroid medians of the matched things at τ 0.25 are 1.8–7.6 cm for SAM 3 and 1.0–5.9 cm for Grounding DINO + SAM 2.1; pooled over all matches, 3.1 and 3.0 cm (`report_facts.json`, fact 4).
- **Class-agnostic scoring** raises SAM 3's F1 on 9071e139d9 from 0.188 to 0.316.
  - The 8 extra matches are removed things with an inserted node of another class within 0.25 m: 3 cups (raw GT label mug), 3 papers and 2 pictures (raw GT label poster). Cup and mug are one scored class, so these are not cup/mug mix-ups.

### 4.8 ARKit poses instead of COLMAP (B1, exploratory)

One declared change: inference lifts and filters with ARKit's `aligned_pose` instead of the COLMAP pose. The frames, the stored masks, the iPhone depth and every other setting stay the same, so each removed thing is compared with itself (notebook 10). The GT side keeps COLMAP.

<!-- table:arkit -->
| Model | Scenes | COLMAP R / P / F1 | ARKit R / P / F1 | Anchor over removed | Paired ΔR ARKit − COLMAP [95 % CI] | Reading | Δcentroid @0.5, cm [95 % CI] |
|---|---|---|---|---|---|---|---|
| SAM 3 | selection | 0.492 / 0.214 / 0.298 | 0.460 / 0.199 / 0.278 | 0.444 → 0.413 | -0.028 [-0.072, +0.000] | no detectable difference | +0.20 [-0.01, +0.44] |
| SAM 3 | evaluation | 0.200 / 0.175 / 0.187 | 0.219 / 0.184 / 0.200 | 0.162 → 0.171 | +0.021 [+0.000, +0.056] | no detectable difference | -0.09 [-0.14, +0.18] |
| GDINO + SAM 2.1 | selection | 0.413 / 0.313 / 0.356 | 0.381 / 0.279 / 0.322 | 0.413 → 0.381 | -0.051 [-0.133, +0.016] | no detectable difference | +0.21 [-0.09, +0.26] |
| GDINO + SAM 2.1 | evaluation | 0.105 / 0.314 / 0.157 | 0.114 / 0.333 / 0.170 | 0.105 → 0.086 | +0.014 [+0.000, +0.042] | no detectable difference | -0.05 [-0.15, +0.16] |
<!-- /table -->

R, P and F1 in this table and in §4.9–4.10 are pooled over seeds (F1 from the pooled P and R), so F1 differs slightly from the seed-mean F1 of §4.3.

- **No detectable difference in recall or centroid error** for either model on either scene set: every paired interval of the recall difference contains 0, and the median centroid shift is below 0.5 cm. Precision and anchor accuracy move by 0.01–0.03 pooled; no test was declared for them.
- Three intervals touch 0 exactly. For SAM 3, ARKit never helps on any selection (scene, seed); on the evaluation scenes it never hurts either model. Neither direction is detectable.
- **The intervals are wide.** They do not rule out losses of up to about 13 points (Grounding DINO, selection). The largest single change is Grounding DINO on f9f95681fd, 4 → 1 TP pooled over the three seeds (recall 0.27 → 0.07), among things not seen on bad-pose frames.
- **What this does not show:** ScanNet++'s `aligned_pose` equals the COLMAP pose on 17–49 frames per scene (notebook 01) and is ARKit motion, piecewise rigid, between them (V5, `docs/decisions.md`). So the test finds no detectable recall effect of COLMAP's per-frame refinement between those anchors. It does not show that the pipeline runs without COLMAP; raw ARKit poses with an alignment of their own were not tested.

<!-- table:arkit_frames -->
| Scene | Rotation ARKit vs COLMAP, median / max ° | Translation, median / max cm | D-33 frames | Their depth residual COLMAP → ARKit, cm | Repaired by ARKit | Good frames broken by ARKit |
|---|---|---|---|---|---|---|
| cc5 | 0.33 / 17.8 | 1.0 / 32.5 | 81 | 8.9 → 8.5 | 21 | 2 of 502 |
| acd | 0.28 / 16.3 | 1.0 / 88.0 | 7 | 6.9 → 6.6 | 3 | 6 of 1022 |
| f9f | 0.41 / 17.4 | 0.8 / 30.6 | 3 | 7.5 → 2.6 | 3 | 1 of 723 |
| 0d2 | 0.39 / 6.7 | 1.4 / 24.9 | 2 | 9.4 → 3.2 | 2 | 10 of 416 |
| 9071 | 0.13 / 0.9 | 0.7 / 6.2 | 19 | 6.4 → 6.4 | 1 | 5 of 525 |
<!-- /table -->

- **ARKit is no fix for the bad poses.** On the selection scenes it brings 27 of 91 D-33 frames to ≤ 6 cm and pushes 9 of 2,247 good frames above it; on the evaluation scenes it repairs 3 of 21 and breaks 15 of 941. On the 47 PnP-verified wrong frames of cc5237fd77 the median depth residual rises from 8.9 to 10.0 cm.

### 4.9 Extended held-out set (B2)

The two frozen configurations ran once on five more downloaded scenes (7b6477cb95, 3864514494, 5eb31827b7, 3db0a1c8f3, 27dd4da69e). These are the D-5 stretch scenes, so they are not untouched: 7b6477cb95's GT edges were checked in the D-32 rule work, the "piano book" and "delivery bag" synonyms came from these scenes, and 27dd4da69e had been rejected as an evaluation scene for low visibility. Apart from one truncated SAM 3 manifest of 3864514494 (per-class counts of raw detections, printed while checking which fields a manifest holds), no model output of them was inspected before the runs; notebook 11 lists everything that had been looked at. Their GT edges were audited before the runs, like the evaluation scenes':
- 171 things were checked (all things without an edge plus a sample of those with one), and an Opus verifier agreed with all 31 sampled verdicts.
- The rule agreed with the visual check on 0.92 [0.87, 0.96] of them.
- 11 edges were corrected (`gt_corrections/`), mostly things standing on an appliance or a pile that is not a node.

<!-- table:extended -->
| Model | Scenes | TP / FP / FN | Recall [95 % CI] | Precision [95 % CI] | F1 | Lost: never segmented / fusion / association |
|---|---|---|---|---|---|---|
| SAM 3 | evaluation (2) | 21 / 99 / 84 | 0.200 [0.13, 0.29] | 0.175 [0.12, 0.25] | 0.187 | 35% / 39% / 6% |
| SAM 3 | extended (5) | 22 / 255 / 137 | 0.138 [0.09, 0.20] | 0.079 [0.05, 0.12] | 0.101 | 31% / 41% / 14% |
| GDINO + SAM 2.1 | evaluation (2) | 11 / 24 / 94 | 0.105 [0.06, 0.18] | 0.314 [0.19, 0.48] | 0.157 | 84% / 6% / 0% |
| GDINO + SAM 2.1 | extended (5) | 17 / 147 / 142 | 0.107 [0.07, 0.16] | 0.104 [0.07, 0.16] | 0.105 | 67% / 14% / 8% |
<!-- /table -->

<!-- table:extended_scenes -->
| Model | Scene | Things | Removed units | TP / FP / FN | R / P / F1 | Anchor over removed | Class-agnostic R / P |
|---|---|---|---|---|---|---|---|
| SAM 3 | 7b6477cb95 | 26 | 21 | 5 / 12 / 16 | 0.238 / 0.294 / 0.263 | 0.238 | 0.429 / 0.529 |
| SAM 3 | 3864514494 | 17 | 12 | 1 / 54 / 11 | 0.083 / 0.018 / 0.030 | 0.083 | 0.167 / 0.036 |
| SAM 3 | 5eb31827b7 | 17 | 12 | 4 / 90 / 8 | 0.333 / 0.043 / 0.075 | 0.333 | 0.500 / 0.064 |
| SAM 3 | 3db0a1c8f3 | 71 | 54 | 5 / 57 / 49 | 0.093 / 0.081 / 0.086 | 0.056 | 0.130 / 0.113 |
| SAM 3 | 27dd4da69e | 81 | 60 | 7 / 42 / 53 | 0.117 / 0.143 / 0.128 | 0.100 | 0.200 / 0.245 |
| GDINO + SAM 2.1 | 7b6477cb95 | 26 | 21 | 7 / 0 / 14 | 0.333 / 1.000 / 0.500 | 0.333 | 0.333 / 1.000 |
| GDINO + SAM 2.1 | 3864514494 | 17 | 12 | 0 / 27 / 12 | 0.000 / 0.000 / 0.000 | 0.000 | 0.083 / 0.037 |
| GDINO + SAM 2.1 | 5eb31827b7 | 17 | 12 | 6 / 18 / 6 | 0.500 / 0.250 / 0.333 | 0.500 | 0.500 / 0.250 |
| GDINO + SAM 2.1 | 3db0a1c8f3 | 71 | 54 | 3 / 63 / 51 | 0.056 / 0.045 / 0.050 | 0.056 | 0.111 / 0.091 |
| GDINO + SAM 2.1 | 27dd4da69e | 81 | 60 | 1 / 39 / 59 | 0.017 / 0.025 / 0.020 | 0.000 | 0.117 / 0.175 |
<!-- /table -->

- **Recall is in the range of the evaluation scenes; precision is lower.**
  - SAM 3: recall 0.138 against 0.200 on the evaluation scenes, with overlapping intervals; precision 0.079 against 0.175.
  - Grounding DINO + SAM 2.1: recall 0.107 against 0.105; precision 0.104 against 0.314.
  - Two small scenes (3864514494 and 5eb31827b7, 12 removed units each) produce 54 and 90 of SAM 3's 255 FPs.
- **The stage-loss pattern holds.** Grounding DINO + SAM 2.1 loses two thirds of the removed units before any mask. SAM 3 loses them mostly in fusion and segmentation. Association loses more than on the evaluation scenes (SAM 3: 14 % against 6 %); on the 40 large-set scenes it is 7 % again (§4.10).

<!-- table:held_out_vis -->
| Model | Scenes | <=5 | 6-25 | >25 |
|---|---|---|---|---|
| SAM 3 | extended (5) | 0/31 = 0.00 [0.00, 0.00] | 0/13 = 0.00 [0.00, 0.00] | 22/115 = 0.19 [0.11, 0.28] |
| SAM 3 | held out (2 + 5) | 6/63 = 0.10 [0.02, 0.19] | 1/36 = 0.03 [0.00, 0.09] | 36/165 = 0.22 [0.14, 0.30] |
| GDINO + SAM 2.1 | extended (5) | 0/31 = 0.00 [0.00, 0.00] | 1/13 = 0.08 [0.00, 0.25] | 16/115 = 0.14 [0.07, 0.22] |
| GDINO + SAM 2.1 | held out (2 + 5) | 0/63 = 0.00 [0.00, 0.00] | 1/36 = 0.03 [0.00, 0.09] | 27/165 = 0.16 [0.09, 0.24] |
<!-- /table -->

![Recall by frames visible on the held-out scenes](figures/held_out_frames_visible.png)

- **By the declared rule, the frames-visible explanation carries over, but the test is weak.** On the five extended scenes neither model matches any unit seen in ≤ 5 stored frames (0 of 31), while units seen in > 25 frames are matched at 0.19 [0.11, 0.28] (SAM 3) and 0.14 [0.07, 0.22] (Grounding DINO), and the intervals do not overlap.
  - 29 of those 31 units are from one room (27dd4da69e) and are never seen with ≥ 50 depth pixels in a stored frame (17 have no visible pixel at all); the other 2 are out of vocabulary. So the contrast mostly shows that unseen things are not found.
  - The [0, 0] interval comes from zero matches; a Wilson interval for 0/31 reaches 0.11.
  - The few-view evidence proper is thin: units seen in 1–25 frames are matched 0/15 (SAM 3) and 1/15 (Grounding DINO).
- Pooled over all seven held-out scenes, the rule holds for Grounding DINO. For SAM 3 the ≤ 5-frames group gets 6 matches from the evaluation scenes, and its interval overlaps that of the > 25-frames group, so the declared reading calls it "not shown" there.

<!-- table:held_out_sizes -->
| Model | Scenes | small | medium | large |
|---|---|---|---|---|
| SAM 3 | extended (5) | 5/34 = 0.15 [0.03, 0.29] | 3/52 = 0.06 [0.00, 0.15] | 14/73 = 0.19 [0.09, 0.31] |
| SAM 3 | held out (2 + 5) | 16/74 = 0.22 [0.11, 0.33] | 4/87 = 0.05 [0.00, 0.11] | 23/103 = 0.22 [0.12, 0.33] |
| GDINO + SAM 2.1 | extended (5) | 5/34 = 0.15 [0.03, 0.29] | 2/52 = 0.04 [0.00, 0.12] | 10/73 = 0.14 [0.05, 0.24] |
| GDINO + SAM 2.1 | held out (2 + 5) | 7/74 = 0.09 [0.03, 0.18] | 2/87 = 0.02 [0.00, 0.07] | 19/103 = 0.18 [0.09, 0.28] |
<!-- /table -->

- **Size:** on these seven scenes no difference between the smallest and the largest tercile is detectable for either model; on the 40 large-set scenes a difference is detected, confounded with frames visible (§4.10). The medium tercile is the lowest on these seven scenes (0.02–0.06), which the declared reading does not cover; on the 40 large-set scenes it is not (§4.10).

**After the record, a post-hoc look** (notebook 11, verified by a recount of an AI agent; not pre-declared):
- **Why things are missed:**
  - 62 of the 159 extended units are outside the vocabulary, and none of them is matched. In-vocabulary recall is 0.23 (SAM 3) and 0.18 (Grounding DINO).
  - In 27dd4da69e, 18 in-vocabulary units are never seen with ≥ 50 pixels in a stored frame.
  - Grounding DINO has a right-class mask for 36 visible units but scores it 0.11–0.40, under its 0.4 threshold.
  - SAM 3 loses 46 units at the support ratio (best-track ratio median 0.55, interquartile range 0.26–0.63, against 0.8).
- **False positives:** about three quarters of SAM 3's (189 of 255) have no GT thing within 0.25 m. Most of these are persistent paper, picture and bottle tracks (156 of 189), and 102 lie on walls, doors, cabinets and tables: 63 of the 90 FPs on 5eb31827b7 lie on a door covered with notes, which may well be real but unlabelled notes (§6). Grounding DINO's are mostly bottles on mesh labelled "bottles" or "object".
- **The medium-size dip** is partly composition: that tercile holds almost none of the classes that carry the TPs (no trash can or kettle, 1 cup and 2 picture units, none matched). A residual remains that the files do not explain.

### 4.10 Large held-out set (B3, rule GT, not audited)

The other downloaded scenes were segmented blind in a fixed random order (seed 20261215, `configs/held_out_b3.json`), and both frozen configurations ran on each. The report includes exactly the prefix of that order that was complete at the declared cutoff (notebook 12). The GT edges of these scenes are the frozen rule's, without an audit; on the audited held-out scenes the rule agreed with the visual check on 0.80 (evaluation) and 0.92 (extended) of the checked things, with different sampling, and on only 0.64 of evaluation-scene things without an edge (D-3). So anchor numbers here carry that caveat, and the block is never pooled into the main result.

All 40 scenes were complete before the cutoff (the queue finished at 01:57 on 15 December), so the block is all 40, with no failed scene. All 80 runs used the frozen configurations unchanged (full-dict equality with `configs/frozen/`) at one clean revision. A recount by a separate AI agent from the run folders reproduced every count, pooled value and breakdown cell of `b3.json` (notebook 12).

**What the block looks like:**
- 1,136 things and 858 removed (seed, thing) units, 32 % of them out of vocabulary (post hoc, notebook 12; 25.7 % and 39 % on the evaluation and extended scenes, from `extended.json`).
- **One scene dominates** (post hoc): 3f15a9266d holds 186 of the 858 units (146 of them books), and both models match almost none of them (SAM 3 6, Grounding DINO 3). Without it, recall would be 0.293 (SAM 3) and 0.202 (Grounding DINO); precision changes by less than 0.001.
- Three scenes have no removed unit and add only FPs (post hoc): 13c3e046d7 has no thing under the D-2 definition (a utility room of pipes, boards and construction material), and 5748ce6f01 and 7831862f02 have one thing each.
- Five scenes with removed units (f3685d06a9, bde1e479ad, 21d970d8de, bcd2436daf, a8bf42d646) have no TP for either model.

<!-- table:b3 -->
| Model | Scenes | TP / FP / FN | Recall [95 % CI] | Precision [95 % CI] | F1 | Lost: never segmented / fusion / association |
|---|---|---|---|---|---|---|
| SAM 3 | large held-out set (40) | 203 / 1329 / 655 | 0.237 [0.21, 0.27] | 0.133 [0.12, 0.15] | 0.170 | 26% / 43% / 7% |
| GDINO + SAM 2.1 | large held-out set (40) | 139 / 482 / 719 | 0.162 [0.14, 0.19] | 0.224 [0.19, 0.26] | 0.188 | 66% / 14% / 5% |
<!-- /table -->

**Intervals.** The pooled intervals above are Wilson intervals on units, and the breakdown intervals below resample things; both ignore that units cluster in scenes. The scenes vary a lot (SAM 3 per-scene recall 0.00–0.89, median 0.23). A bootstrap over the 40 scenes (post hoc, notebook 12) gives recall [0.15, 0.35] for SAM 3 and [0.10, 0.27] for Grounding DINO, about 3.5 times wider than the Wilson intervals (precision [0.10, 0.17] and [0.18, 0.28], 1.5–2 times wider). One scene holds 22 % of the units, so even these may be a little optimistic. The rows "all held out, descriptive (2 + 5 + 40)" below are descriptive only: they mix audited and unaudited GT.

<!-- table:b3_breakdowns -->
Frames visible:

| Model | Scenes | <=5 | 6-25 | >25 |
|---|---|---|---|---|
| SAM 3 | large set (40) | 7/83 = 0.08 [0.03, 0.15] | 21/137 = 0.15 [0.08, 0.23] | 175/638 = 0.27 [0.23, 0.32] |
| SAM 3 | all held out, descriptive (2 + 5 + 40) | 13/146 = 0.09 [0.04, 0.14] | 22/173 = 0.13 [0.07, 0.19] | 211/803 = 0.26 [0.23, 0.30] |
| GDINO + SAM 2.1 | large set (40) | 0/83 = 0.00 [0.00, 0.00] | 10/137 = 0.07 [0.03, 0.13] | 129/638 = 0.20 [0.16, 0.24] |
| GDINO + SAM 2.1 | all held out, descriptive (2 + 5 + 40) | 0/146 = 0.00 [0.00, 0.00] | 11/173 = 0.06 [0.02, 0.11] | 156/803 = 0.19 [0.16, 0.23] |

Size terciles:

| Model | Scenes | small | medium | large |
|---|---|---|---|---|
| SAM 3 | large set (40) | 34/254 = 0.13 [0.08, 0.19] | 57/289 = 0.20 [0.14, 0.26] | 112/315 = 0.36 [0.29, 0.42] |
| SAM 3 | all held out, descriptive (2 + 5 + 40) | 50/328 = 0.15 [0.11, 0.20] | 61/376 = 0.16 [0.12, 0.21] | 135/418 = 0.32 [0.27, 0.38] |
| GDINO + SAM 2.1 | large set (40) | 20/254 = 0.08 [0.04, 0.13] | 28/289 = 0.10 [0.06, 0.14] | 91/315 = 0.29 [0.23, 0.35] |
| GDINO + SAM 2.1 | all held out, descriptive (2 + 5 + 40) | 27/328 = 0.08 [0.04, 0.12] | 30/376 = 0.08 [0.05, 0.12] | 110/418 = 0.26 [0.21, 0.32] |
<!-- /table -->

The figure in §4.9 (`held_out_frames_visible.png`) shows the frames-visible groups with the 40 scenes added as outline bars.

Per-scene rows (anchor accuracy with the caveat above):

<!-- table:b3_scenes -->
| Model | Scene | Things | Removed units | TP / FP / FN | R / P / F1 | Anchor over removed (rule GT, not audited) | Class-agnostic R / P |
|---|---|---|---|---|---|---|---|
| SAM 3 | 09c1414f1b | 110 | 84 | 15 / 24 / 69 | 0.179 / 0.385 / 0.244 | 0.179 | 0.238 / 0.513 |
| SAM 3 | 5f99900f09 | 21 | 15 | 1 / 36 / 14 | 0.067 / 0.027 / 0.038 | 0.067 | 0.067 / 0.027 |
| SAM 3 | f3685d06a9 | 13 | 9 | 0 / 3 / 9 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| SAM 3 | 5942004064 | 63 | 48 | 11 / 66 / 37 | 0.229 / 0.143 / 0.176 | 0.167 | 0.354 / 0.221 |
| SAM 3 | 7bc286c1b6 | 24 | 18 | 2 / 24 / 16 | 0.111 / 0.077 / 0.091 | 0.111 | 0.500 / 0.346 |
| SAM 3 | c5439f4607 | 38 | 30 | 6 / 12 / 24 | 0.200 / 0.333 / 0.250 | 0.200 | 0.200 / 0.333 |
| SAM 3 | 578511c8a9 | 41 | 30 | 18 / 123 / 12 | 0.600 / 0.128 / 0.211 | 0.500 | 0.700 / 0.149 |
| SAM 3 | b0a08200c9 | 21 | 15 | 9 / 42 / 6 | 0.600 / 0.176 / 0.273 | 0.600 | 0.667 / 0.196 |
| SAM 3 | c50d2d1d42 | 32 | 24 | 13 / 18 / 11 | 0.542 / 0.419 / 0.473 | 0.542 | 0.625 / 0.484 |
| SAM 3 | f3d64c30f8 | 57 | 42 | 9 / 30 / 33 | 0.214 / 0.231 / 0.222 | 0.214 | 0.357 / 0.385 |
| SAM 3 | f2dc06b1d2 | 12 | 9 | 5 / 36 / 4 | 0.556 / 0.122 / 0.200 | 0.556 | 0.556 / 0.122 |
| SAM 3 | 3f15a9266d | 249 | 186 | 6 / 33 / 180 | 0.032 / 0.154 / 0.053 | 0.022 | 0.081 / 0.385 |
| SAM 3 | 38d58a7a31 | 7 | 6 | 1 / 15 / 5 | 0.167 / 0.062 / 0.091 | 0.167 | 0.167 / 0.062 |
| SAM 3 | 825d228aec | 24 | 18 | 5 / 18 / 13 | 0.278 / 0.217 / 0.244 | 0.278 | 0.278 / 0.217 |
| SAM 3 | 40aec5fffa | 8 | 6 | 3 / 36 / 3 | 0.500 / 0.077 / 0.133 | 0.500 | 0.667 / 0.103 |
| SAM 3 | 3e8bba0176 | 17 | 12 | 6 / 18 / 6 | 0.500 / 0.250 / 0.333 | 0.500 | 0.500 / 0.250 |
| SAM 3 | 25f3b7a318 | 34 | 27 | 4 / 90 / 23 | 0.148 / 0.043 / 0.066 | 0.148 | 0.296 / 0.085 |
| SAM 3 | 6115eddb86 | 14 | 12 | 6 / 39 / 6 | 0.500 / 0.133 / 0.211 | 0.500 | 0.500 / 0.133 |
| SAM 3 | 31a2c91c43 | 12 | 9 | 3 / 9 / 6 | 0.333 / 0.250 / 0.286 | 0.333 | 0.444 / 0.333 |
| SAM 3 | 13c3e046d7 | 0 | 0 | 0 / 24 / 0 | – / 0.000 / 0.000 | – | – / 0.000 |
| SAM 3 | 1ada7a0617 | 15 | 12 | 5 / 9 / 7 | 0.417 / 0.357 / 0.385 | 0.417 | 0.500 / 0.429 |
| SAM 3 | d755b3d9d8 | 50 | 39 | 7 / 105 / 32 | 0.179 / 0.062 / 0.093 | 0.103 | 0.205 / 0.071 |
| SAM 3 | 45b0dac5e3 | 12 | 9 | 6 / 21 / 3 | 0.667 / 0.222 / 0.333 | 0.667 | 0.667 / 0.222 |
| SAM 3 | 5748ce6f01 | 1 | 0 | 0 / 3 / 0 | – / 0.000 / 0.000 | – | – / 0.000 |
| SAM 3 | 99fa5c25e1 | 48 | 36 | 2 / 42 / 34 | 0.056 / 0.045 / 0.050 | 0.056 | 0.111 / 0.091 |
| SAM 3 | 286b55a2bf | 21 | 15 | 7 / 75 / 8 | 0.467 / 0.085 / 0.144 | 0.467 | 0.733 / 0.134 |
| SAM 3 | e7af285f7d | 36 | 27 | 5 / 21 / 22 | 0.185 / 0.192 / 0.189 | 0.185 | 0.222 / 0.231 |
| SAM 3 | bde1e479ad | 9 | 6 | 0 / 3 / 6 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| SAM 3 | a980334473 | 6 | 6 | 3 / 12 / 3 | 0.500 / 0.200 / 0.286 | 0.500 | 0.500 / 0.200 |
| SAM 3 | 5ee7c22ba0 | 17 | 12 | 2 / 63 / 10 | 0.167 / 0.031 / 0.052 | 0.167 | 0.667 / 0.123 |
| SAM 3 | c49a8c6cff | 30 | 24 | 16 / 45 / 8 | 0.667 / 0.262 / 0.376 | 0.500 | 0.833 / 0.328 |
| SAM 3 | 21d970d8de | 7 | 6 | 0 / 3 / 6 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| SAM 3 | 7831862f02 | 1 | 0 | 0 / 3 / 0 | – / 0.000 / 0.000 | – | – / 0.000 |
| SAM 3 | a24f64f7fb | 8 | 6 | 3 / 9 / 3 | 0.500 / 0.250 / 0.333 | 0.500 | 0.500 / 0.250 |
| SAM 3 | fb5a96b1a2 | 17 | 12 | 1 / 3 / 11 | 0.083 / 0.250 / 0.125 | 0.083 | 0.083 / 0.250 |
| SAM 3 | c4c04e6d6c | 6 | 6 | 3 / 21 / 3 | 0.500 / 0.125 / 0.200 | 0.500 | 0.500 / 0.125 |
| SAM 3 | bcd2436daf | 7 | 6 | 0 / 12 / 6 | 0.000 / 0.000 / 0.000 | 0.000 | 0.333 / 0.167 |
| SAM 3 | a8bf42d646 | 16 | 12 | 0 / 33 / 12 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| SAM 3 | ac48a9b736 | 11 | 9 | 8 / 87 / 1 | 0.889 / 0.084 / 0.154 | 0.889 | 0.889 / 0.084 |
| SAM 3 | e398684d27 | 21 | 15 | 12 / 63 / 3 | 0.800 / 0.160 / 0.267 | 0.667 | 0.800 / 0.160 |
| GDINO + SAM 2.1 | 09c1414f1b | 110 | 84 | 2 / 6 / 82 | 0.024 / 0.250 / 0.043 | 0.024 | 0.036 / 0.375 |
| GDINO + SAM 2.1 | 5f99900f09 | 21 | 15 | 1 / 9 / 14 | 0.067 / 0.100 / 0.080 | 0.067 | 0.067 / 0.100 |
| GDINO + SAM 2.1 | f3685d06a9 | 13 | 9 | 0 / 6 / 9 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| GDINO + SAM 2.1 | 5942004064 | 63 | 48 | 2 / 13 / 46 | 0.042 / 0.133 / 0.063 | 0.000 | 0.062 / 0.200 |
| GDINO + SAM 2.1 | 7bc286c1b6 | 24 | 18 | 2 / 27 / 16 | 0.111 / 0.069 / 0.085 | 0.111 | 0.611 / 0.379 |
| GDINO + SAM 2.1 | c5439f4607 | 38 | 30 | 3 / 3 / 27 | 0.100 / 0.500 / 0.167 | 0.100 | 0.100 / 0.500 |
| GDINO + SAM 2.1 | 578511c8a9 | 41 | 30 | 7 / 36 / 23 | 0.233 / 0.163 / 0.192 | 0.233 | 0.300 / 0.209 |
| GDINO + SAM 2.1 | b0a08200c9 | 21 | 15 | 13 / 39 / 2 | 0.867 / 0.250 / 0.388 | 0.867 | 0.867 / 0.250 |
| GDINO + SAM 2.1 | c50d2d1d42 | 32 | 24 | 14 / 9 / 10 | 0.583 / 0.609 / 0.596 | 0.583 | 0.667 / 0.696 |
| GDINO + SAM 2.1 | f3d64c30f8 | 57 | 42 | 2 / 6 / 40 | 0.048 / 0.250 / 0.080 | 0.048 | 0.071 / 0.375 |
| GDINO + SAM 2.1 | f2dc06b1d2 | 12 | 9 | 5 / 9 / 4 | 0.556 / 0.357 / 0.435 | 0.556 | 0.556 / 0.357 |
| GDINO + SAM 2.1 | 3f15a9266d | 249 | 186 | 3 / 12 / 183 | 0.016 / 0.200 / 0.030 | 0.016 | 0.038 / 0.467 |
| GDINO + SAM 2.1 | 38d58a7a31 | 7 | 6 | 1 / 0 / 5 | 0.167 / 1.000 / 0.286 | 0.167 | 0.167 / 1.000 |
| GDINO + SAM 2.1 | 825d228aec | 24 | 18 | 4 / 9 / 14 | 0.222 / 0.308 / 0.258 | 0.222 | 0.222 / 0.308 |
| GDINO + SAM 2.1 | 40aec5fffa | 8 | 6 | 3 / 27 / 3 | 0.500 / 0.100 / 0.167 | 0.500 | 0.667 / 0.133 |
| GDINO + SAM 2.1 | 3e8bba0176 | 17 | 12 | 4 / 9 / 8 | 0.333 / 0.308 / 0.320 | 0.333 | 0.333 / 0.308 |
| GDINO + SAM 2.1 | 25f3b7a318 | 34 | 27 | 13 / 39 / 14 | 0.481 / 0.250 / 0.329 | 0.444 | 0.556 / 0.288 |
| GDINO + SAM 2.1 | 6115eddb86 | 14 | 12 | 7 / 21 / 5 | 0.583 / 0.250 / 0.350 | 0.583 | 0.583 / 0.250 |
| GDINO + SAM 2.1 | 31a2c91c43 | 12 | 9 | 1 / 0 / 8 | 0.111 / 1.000 / 0.200 | 0.111 | 0.111 / 1.000 |
| GDINO + SAM 2.1 | 13c3e046d7 | 0 | 0 | 0 / 0 / 0 | – / – / – | – | – / – |
| GDINO + SAM 2.1 | 1ada7a0617 | 15 | 12 | 7 / 6 / 5 | 0.583 / 0.538 / 0.560 | 0.417 | 0.667 / 0.615 |
| GDINO + SAM 2.1 | d755b3d9d8 | 50 | 39 | 7 / 25 / 32 | 0.179 / 0.219 / 0.197 | 0.077 | 0.179 / 0.219 |
| GDINO + SAM 2.1 | 45b0dac5e3 | 12 | 9 | 4 / 6 / 5 | 0.444 / 0.400 / 0.421 | 0.444 | 0.444 / 0.400 |
| GDINO + SAM 2.1 | 5748ce6f01 | 1 | 0 | 0 / 0 / 0 | – / – / – | – | – / – |
| GDINO + SAM 2.1 | 99fa5c25e1 | 48 | 36 | 1 / 6 / 35 | 0.028 / 0.143 / 0.047 | 0.028 | 0.056 / 0.286 |
| GDINO + SAM 2.1 | 286b55a2bf | 21 | 15 | 4 / 12 / 11 | 0.267 / 0.250 / 0.258 | 0.267 | 0.267 / 0.250 |
| GDINO + SAM 2.1 | e7af285f7d | 36 | 27 | 2 / 3 / 25 | 0.074 / 0.400 / 0.125 | 0.074 | 0.074 / 0.400 |
| GDINO + SAM 2.1 | bde1e479ad | 9 | 6 | 0 / 0 / 6 | 0.000 / – / 0.000 | 0.000 | 0.000 / – |
| GDINO + SAM 2.1 | a980334473 | 6 | 6 | 3 / 9 / 3 | 0.500 / 0.250 / 0.333 | 0.500 | 0.500 / 0.250 |
| GDINO + SAM 2.1 | 5ee7c22ba0 | 17 | 12 | 1 / 36 / 11 | 0.083 / 0.027 / 0.041 | 0.083 | 0.250 / 0.081 |
| GDINO + SAM 2.1 | c49a8c6cff | 30 | 24 | 3 / 15 / 21 | 0.125 / 0.167 / 0.143 | 0.125 | 0.125 / 0.167 |
| GDINO + SAM 2.1 | 21d970d8de | 7 | 6 | 0 / 0 / 6 | 0.000 / – / 0.000 | 0.000 | 0.000 / – |
| GDINO + SAM 2.1 | 7831862f02 | 1 | 0 | 0 / 9 / 0 | – / 0.000 / 0.000 | – | – / 0.000 |
| GDINO + SAM 2.1 | a24f64f7fb | 8 | 6 | 2 / 0 / 4 | 0.333 / 1.000 / 0.500 | 0.333 | 0.333 / 1.000 |
| GDINO + SAM 2.1 | fb5a96b1a2 | 17 | 12 | 3 / 6 / 9 | 0.250 / 0.333 / 0.286 | 0.250 | 0.250 / 0.333 |
| GDINO + SAM 2.1 | c4c04e6d6c | 6 | 6 | 2 / 0 / 4 | 0.333 / 1.000 / 0.500 | 0.333 | 0.333 / 1.000 |
| GDINO + SAM 2.1 | bcd2436daf | 7 | 6 | 0 / 3 / 6 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| GDINO + SAM 2.1 | a8bf42d646 | 16 | 12 | 0 / 3 / 12 | 0.000 / 0.000 / 0.000 | 0.000 | 0.000 / 0.000 |
| GDINO + SAM 2.1 | ac48a9b736 | 11 | 9 | 6 / 36 / 3 | 0.667 / 0.143 / 0.235 | 0.667 | 0.667 / 0.143 |
| GDINO + SAM 2.1 | e398684d27 | 21 | 15 | 7 / 27 / 8 | 0.467 / 0.206 / 0.286 | 0.467 | 0.467 / 0.206 |
<!-- /table -->

**Readings** (declared notebook 11 rules for frames visible and size; the other items are post hoc, as marked):
- **Recall stays far below the selection scenes and is similar to the seven audited held-out scenes.** SAM 3 0.237 against 0.163 on the evaluation and extended scenes together, Grounding DINO 0.162 against 0.106; selection pooled is 0.49 and 0.41. Over the removed things inside the vocabulary, large-set recall is 0.35 (203 of 586) and 0.24 (139 of 586). The scene-bootstrap intervals overlap (seven scenes: [0.12, 0.22] and [0.05, 0.22]; post hoc), and the GT differs (rule vs audited).
- **Precision stays low:** 0.133 (SAM 3) and 0.224 (Grounding DINO).
- **The two models trade recall for precision; on B3 the recall and precision differences are resolved (post hoc scene bootstrap).** A paired bootstrap over the 40 scenes (post hoc, notebook 12) gives SAM 3 minus Grounding DINO: recall +0.075 [+0.020, +0.137], precision −0.091 [−0.135, −0.049], F1 −0.018 [−0.076, +0.031]. So at the frozen operating points SAM 3 finds more and Grounding DINO is more often right, against ScanNet++ labels that miss many small objects (§6): much of SAM 3's precision deficit is paper, bottle and box tracks with no GT thing nearby, some of which may be real objects (§4.11: 91 % and 79 % of all large-set FPs were judged to be real objects, by agents without control items). No F1 difference is resolved. The recall difference is partly a choice of operating point (§4.12). On the seven audited scenes the unpaired intervals of the two models overlap; no paired test was run there.
- **The stage-loss profile holds.** Grounding DINO never segments 66 % of the units (67 % on the extended scenes). SAM 3 loses 43 % in fusion and 26 % before any mask (34 % and 35 % after the stage correction of §4.11). Association loses 7 % (SAM 3), about as on the evaluation scenes (6 %); the 14 % of the extended scenes did not recur.
- **Frames visible: the declared contrast holds again, and part of it now rests on truly few-view units.** Units seen in ≤ 5 frames are matched at 0.08 [0.03, 0.15] (SAM 3) and 0/83 (Grounding DINO), units seen in > 25 frames at 0.27 [0.23, 0.32] and 0.20 [0.16, 0.24]; the intervals do not overlap, and the difference survives a scene bootstrap (post hoc). 43 of the 83 units in the ≤ 5 group are never seen with ≥ 50 depth pixels and 45 come from two scenes; of the 40 seen in 1–5 frames, SAM 3 matches 5 (0.13, Wilson about [0.06, 0.26], overlapping the > 25 group) and Grounding DINO none.
- **But few-view units are a minority of the B3 misses** (post hoc). Units seen in ≤ 25 frames are 26 % of the units and 29 % of the misses of either model (≤ 5 frames: 12 % of SAM 3's). Even well-seen units (> 25 frames) are matched at 0.27 and 0.20, about half the selection-scene rate, as on the evaluation scenes (§4.2).
- **Size: large things are matched more often than small ones, for both models.** Small 0.13 [0.08, 0.19] against large 0.36 [0.29, 0.42] (SAM 3), and 0.08 [0.04, 0.13] against 0.29 [0.23, 0.35] (Grounding DINO); the difference survives a scene bootstrap (post hoc; about +0.20 for both). The seven audited scenes could not detect it. **It is confounded with frames visible** (post hoc): median frames visible is 27 (small), 62 (medium) and 85 (large), and 24 % of small units but 2 % of large ones are seen in ≤ 5 frames. Within units seen in > 25 frames, large minus small is +0.19 for both models, not resolved under the scene bootstrap (SAM 3 [−0.01, +0.31], Grounding DINO [−0.01, +0.32]). The medium-tercile dip of §4.9 does not recur.
- **Classes** (post hoc): trash cans carry on every block (24 of 33 units here for both models), and boxes, bottles, keyboards and mice carry on B3. Cups (1 and 2 of 9) and kettles (0 of 4) do not. Books are 176 units and are almost never matched (2 and 3).
- **Centroid error over TPs** (post hoc): median 3.9 cm (SAM 3) and 4.4 cm (Grounding DINO): about 1 cm more than on the main scenes (3.1 / 3.0 cm), similar to the extended block (3.8 / 3.8 cm).
- **Anchor accuracy (rule GT, not audited):** 0.217 (SAM 3) and 0.152 (Grounding DINO) over removed units, i.e. 92 % and 94 % of the matched things get the rule's anchor (85 % and 88 % against the audited edges, §4.11).
- **False positives** (post hoc): about three quarters of SAM 3's 1,329 FPs (74 %) and two thirds of Grounding DINO's (67 %) have no GT thing within 0.25 m. SAM 3's are mostly paper (396), bottle (279) and box (210) tracks; Grounding DINO inserts no paper or picture at all.

**Cost:** 20.8 A40-hours of segmentation (SAM 3 15.45, Grounding DINO + SAM 2.1 5.36) over 26,531 frames, 11.2 h of wall clock on two cards. The CPU stage (visibility, GT graph, both runs) took 1.1 h in total.

### 4.11 Why the scores are low: label audit and root causes (post hoc, notebook 13)

The results up to §4.10 left one question open: why are recall and precision this low? Was the cause the algorithm, the labels or the task? This section answers it after the fact.

**Status:**
- Everything here is post hoc. No number in §4.1–4.10 is changed; three §4.10 bullets gained pointers to this section.
- **What was declared when:**
  - The plan and the split of the 40 large-set scenes into a diagnosis half and a confirmation half were declared in notebook 13 before any result.
  - Fix 2 was declared before it was evaluated.
  - Fixes 1 and 3 were declared after the bug hunt had already counted their large-set effect (amendment 3 quotes those counts), so they are post hoc in the full sense.
  - Fix 2's freeze rule was read as "fix 2 must add to fix 1". Read literally (fix 1 + fix 2 against frozen), Grounding DINO's v2 would have qualified, by +0.020, all of it from fix 1.
- All image verdicts are agent-judged: Claude Sonnet and Opus models, from rendered crops. The false-positive verdicts, without images, are in `docs/tables/n13_verdicts.json`. The verdicts of the label audit and of the 240-item sample are not published.

**In short:**
- **Much of the low precision appears to come from incomplete labels and from our own size mismatch** (agent-judged, no control items, class-agnostic; all 1,811 large-set FPs over 3 seeds, Opus final):
  - 91 % (SAM 3) and 79 % (Grounding DINO) of the FPs were judged to be real objects; 0.79–0.91 across models and judges.
  - 17 % and 30 % of the FPs are predictions of 0.5 m or more. The real objects among them (216 and 108, 16 % and 22 % of all FPs) are ones our thing definition excludes; whether ScanNet++ labels them was not checked.
  - Small real objects absent from the labels are 64 % and 38 % of the FPs.
  - The rest carry another label (often a thing still in the graph, or an object given the wrong class), are duplicates or fragments, or are furniture parts.
  - The declared seed-0 sample of 240 gave the same picture (82–94 % real objects).
- **Recall is mostly the algorithm and the task.**
  - The task: about 40 % of the misses are outside the vocabulary, and some things are hardly seen.
  - The algorithm: on the large set, SAM 3 recovers 36 % and Grounding DINO + SAM 2.1 25 % of the units that are in the vocabulary and visible in at least 3 stored frames. Those losses are at the score thresholds and the fusion support filter. They are ours, not a ScanNet++ problem.
- **Label errors among the removed things barely move recall.**
  - 30 % of the things carry at least one error, mostly edges, merges, things that are not small things, and class names.
  - Correcting them raises recall by about 0.02.
  - The edge corrections lower anchor accuracy over matched things: from 0.92 to 0.85 (SAM 3) and from 0.94 to 0.88 (Grounding DINO).
- **No code bug was found.**

**Bug hunt** (Opus; end-to-end traces of 17 misses and 20 FPs on four diagnosis-half scenes):
- Poses, depth scale, lifting, fusion bookkeeping, removal and the scorer behave as designed:
  - iPhone depth against mesh-rendered depth differs by a median 1.5–1.7 cm;
  - lifted points lie a median 1.45 cm from the GT surface;
  - matched centroids are off by about 1–2 cm per axis, with no systematic shift;
  - fusion re-runs reproduce all 562 objects of the 8 runs.
- Design issues found, in the bug hunt's order:
  1. the size asymmetry above;
  2. score thresholds;
  3. the stage table's "lost in fusion" counts units that never had k = 3 frames of detections;
  4. smaller ones: the support ratio counts frames where the object is too small to segment; cross-class NMS flips box to book and backpack to bag; the plant / plant-pot split; fixture labels that slip the exact-match exclusion list.

**Ceilings by construction.** "Best achievable" is the share of units in the vocabulary and seen with at least 50 depth pixels in at least 3 stored frames. It is a guide, not a strict bound: a few TPs lie outside it (5 of SAM 3's 21 on the evaluation scenes).

| Block | Best achievable | SAM 3 recall on those units | Grounding DINO recall on those units |
|---|---|---|---|
| selection | 0.825 | 0.60 | 0.50 |
| evaluation | 0.571 | 0.27 | 0.18 |
| extended | 0.497 | 0.28 | 0.22 |
| large set (40) | 0.647 | 0.36 [0.32, 0.40] | 0.25 [0.22, 0.29] |

**Why the large-set misses happen.** Shares of all misses; the causes are mutually exclusive and tested in this order.

| Cause | SAM 3 (655) | Grounding DINO (719) |
|---|---|---|
| out of vocabulary | 42 % | 38 % |
| never visible | 2 % | 3 % |
| no mask of the class at any score | 3 % | 8 % |
| masks of the class, but only below the frozen threshold | 18 % (median best score 0.56) | 43 % (median 0.19) |
| no track holds 3 of its kept masks (mostly fewer than 3 such frames) | 10 % | 4 % |
| lost at the support ratio | 22 % | 4 % |
| merged, wrong class, absorbed, beyond τ | 4 % | 1 % |

- **Most of these misses are well seen.** SAM 3's support-ratio misses have a median of 72 frames visible and its below-threshold misses 35 (Grounding DINO: 94 and 54).
- **The SAM 3 support ratios of lost things are spread widely.** The median is 0.44 on the diagnosis half (58 % below 0.5), against 0.59 on the selection scenes, where 7 of 15 lie just under the threshold (0.7–0.8).
- **Stage-table correction (fix 3).** 82 SAM 3 and 40 Grounding DINO fusion-stage units never had 3 frames of lifted detections of their instance. They move to "never segmented":

  | Model | Never segmented / fusion, §4.10 | After the correction |
  |---|---|---|
  | SAM 3 | 26 % / 43 % | 35 % / 34 % |
  | Grounding DINO | 66 % / 14 % | 70 % / 9 % |

**Are the thresholds mis-set?** No, by the D-6 criterion with scenes of undefined F1 left out. On the selection scenes and the diagnosis half:
- lowering SAM 3's min_support to 0.7, 0.6 or 0.5 raises recall but lowers the D-6 mean scene F1 from 0.193 to 0.17–0.18;
- lowering Grounding DINO's score threshold to 0.35 or 0.3 lowers it from 0.227 to 0.205–0.217.
- Under the declared D-6 convention, which counts an undefined F1 as 0, Grounding DINO at 0.35 ties the frozen point (0.2173 against 0.2169).
- On the confirmation half, which these what-ifs did not touch, moderately loosened settings score higher (§4.12).

**Oracle masks in new rooms** (four diagnosis-half scenes):
- With the SAM 3 downstream, pooled F1 is 0.858, against 0.857 on the five old scenes. Three of the four rooms reach 0.91–0.98.
- The fourth room, 09c1414f1b, reaches 0.752. There, touching jars and knives (both out of vocabulary) merge in fusion, the mechanism already seen on 9071e139d9.

**What the false positives are: the declared sample.** 120 seed-0 FPs per model, drawn as declared. The full adjudication of every FP follows below.
- Sonnet judged all 240, and an independent Opus judge judged all 240 again.
- They agree on 193 of 240 (0.80, κ 0.64). Under amendment 2 the 47 disagreements go to Opus, so the final verdicts are Opus's.
- A separate Opus verifier, who saw the Sonnet verdicts, re-judged 63 of them and agreed on 59.

| Category (final) | SAM 3 | Grounding DINO + SAM 2.1 |
|---|---|---|
| real object, absent from the labels | 0.78 [0.69, 0.84] | 0.62 [0.54, 0.71] |
| of these, smaller than 0.5 m | 0.59 [0.50, 0.68] | 0.40 [0.32, 0.49] |
| real object, labelled as another GT thing | 0.17 [0.11, 0.24] | 0.19 [0.13, 0.27] |
| duplicate or fragment | 0.01 | 0.11 |
| part of furniture or structure | 0.01 | 0.05 |
| nothing there | 0.03 | 0.00 |
| right object, beyond τ | 0.01 | 0.01 |
| unsure | 0.00 | 0.02 |

- **How the judges differ.** Sonnet (with the round-1 verifier's overrides) puts 0.63 and 0.53 in "absent from the labels" and 0.28 and 0.34 in "another label". The sum of the two real-object categories is 0.82–0.94 for both models and both judges: 0.91 and 0.87 by Sonnet, 0.94 and 0.82 by Opus.
- **What "another label" holds.** It is not a label error. Many of these FPs sit within 0.25 m of a GT thing that was never removed, which makes them FPs by the benchmark's design. Others are class errors of the pipeline, such as a copier called "computer tower".
- **Precision at seed 0, measured against what is in the room:**

  | Counted as correct | SAM 3 | Grounding DINO |
  |---|---|---|
  | nothing (labels only) | 0.150 | 0.242 |
  | small real objects absent from the labels | 0.65 [0.58, 0.72] | 0.55 [0.48, 0.61] |
  | all real objects absent from the labels | 0.81 | 0.72 |

  These are class-agnostic upper readings: the judges decided whether a real object is there, not whether the predicted class is right.
- **Recall on the removed units is unchanged** by any of this.

**What the false positives are: the full adjudication** (amendment 1 of notebook 13):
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
  - **A human check** (15 Dec). The author, the only checker (not an independent annotator), judged 40 of the 767 items on a check page: first his own answer to "is there a real object of roughly this kind here?", whether or not it is labelled, then the card showed the agents' verdict. The sample was fixed in advance (seed 20261216) and stratified by model and Opus category with a fixed, not proportional, allocation (SAM 3: 8 absent from the labels, 4 another label, 3 duplicates, 1 furniture part, 3 nothing there, 1 other; Grounding DINO: 8, 4, 3, 3, 0 and 2), so its counts are not rates over the 767. After the first card the page was changed (0836e73): the instruction was extended to count an object that is already in the graph as another node, and agreement is judged on "is an object there" rather than on the two real-object categories (notebook 13 gives both counts).
    - He saw an object of roughly the predicted kind on all 24 items the agents called a real object, on all 8 duplicates and right-object-beyond-τ items, and on the 1 item they left unsure.
    - As far as the page records, he answered "no" on none of the 40 before the reveal. So the check does not confirm the agents' 7 "no object" verdicts (4 furniture parts, 3 nothing there): he saw an object on 4, was unsure on 1, and on 2 changed his answer to "no" seconds after the reveal. With those changes, he and the agents agree on whether an object is there on 34 of the 38 items where both gave a yes or no (32 with his answers before the reveal).
    - The 4 disagreements all point to more objects being present than the verdicts say. Either the two "no object" categories, 0.03 (SAM 3) and 0.07 (Grounding DINO) of the FPs, are too large, or the question invites a yes in a cluttered room. Without control items the check cannot tell. If those categories are too large, the real-object shares above could rise by at most these amounts.
    - It tests only whether an object is there. It does not separate "absent from the labels" from "another label", and it does not test the duplicate category (a card shows the nearest labelled thing, not the graph node the item duplicates). "Before the reveal" means only that the card had not yet shown the verdict; all 767 verdicts were also viewable on another page of the project's local, unpublished dashboard.
- **Caveats:**
  - 8 SAM 3 items merge 2–4 nodes of the same seed (63 seed-level FPs under one verdict).
  - 40 items lie within 2 cm of the 0.5 m size cut.
  - **No negative control.** Only the pipeline's own FPs were judged. No random, shifted or decoy boxes were mixed in, so the rate at which the judges, or the author, would call a random box in a cluttered room a real object is unknown. The real-object shares, and the precision readings built on them, may be too high.
  - The verdicts are agent-judged; the only human check is the 40-item one above.

**Label audit of the removed things** (all 674 things, 858 units):
- Sonnet and Opus judged each thing independently, and Opus decided (amendment 2).
- Inter-judge kappa: label 0.61, small thing 0.66, edge 0.85, merge/split 0.32.

| Finding | Things (of 674) |
|---|---|
| not a real object | 0 |
| wrong class | 47 (7 %) |
| not a small thing (lights and fixtures that slip the exact-match list, large objects) | 49 (7 %) |
| merged with a neighbour / split part | 43 / 22 |
| wrong / missing on-in edge | 22 / 50 |
| at least one of these | 201 (30 %) |

- **The bookshelf scene.** The 143 removed things of 3f15a9266d, 115 of them books, are mostly single, correctly labelled books: 9 merged, 15 unsure.
  - That scene's low recall is not a labelling effect.
  - SAM 3 recovers 6 of its 143 units that are in the vocabulary and visible in at least 3 stored frames. Most of the rest are lost at the score threshold (59) or the support ratio (38).
- **Rescoring the same predictions against the corrected labels.**
  - SAM 3 recall goes from 0.237 to 0.260 [0.230, 0.291], and Grounding DINO from 0.162 to 0.179 [0.154, 0.207].
  - About three quarters of the gain comes from the 49 "not a small thing" items leaving the denominator; class corrections add 4 and 3 TPs.
  - Precision moves by less than 0.01.

**Fixes:**
1. **Prediction-side size rule.** A node whose fused box has a max side of 0.5 m or more is not inserted. It was applied post hoc to every block.
   - It approximates D-2. The fused box is a measured box and is inflated for some true small things.
   - Precision rises on every real-segmenter block: selection 0.214 → 0.233 and 0.313 → 0.366, evaluation 0.175 → 0.212 and 0.314 → 0.379, large set 0.133 → 0.151 and 0.224 → 0.291 (SAM 3 first, then Grounding DINO).
   - Recall falls by at most 0.016. On the large set it drops 10 SAM 3 and 3 Grounding DINO TP nodes with an inflated box, for a net change of −8 and −2 TPs.
   - Pooled F1 rises on every real-segmenter block except SAM 3 extended (0.101 → 0.099).
   - With oracle masks the rule only costs: SAM 3 selection recall 1.000 → 0.936, F1 0.955 → 0.922.
   - Together with the label corrections, large-set F1 goes from 0.170 to 0.190 (SAM 3) and from 0.188 to 0.222 (Grounding DINO).
2. **Occlusion-aware expected frames for the support ratio: not adopted.**
   - It lowers the D-6 criterion on the selection scenes and the diagnosis half for SAM 3: 0.193 → 0.176 alone, 0.188 with fix 1.
   - For Grounding DINO it lowers the criterion by 0.002 beyond fix 1.
   - For SAM 3 alone it mainly admits short fragment tracks: +8 TP and +246 FP on those 23 scenes.
   - No second configuration was frozen, and nothing new ran on the confirmation half or the evaluation scenes.
3. **The stage-table correction** above.

**Scene-exclusion sensitivity.** The rule looks at the GT only: one class above 40 % of a scene's things, or fewer than 4 things.
- It excludes 12 scenes.
- On the remaining 28, recall goes from 0.237 to 0.252 (SAM 3) and from 0.162 to 0.161 (Grounding DINO).
- Dropping single-class-dominated rooms does not change the picture.

**Side experiment, outside the task: bigger objects.**
- **Setup.** The same frozen SAM 3 pipeline ran with a vocabulary of 12 large movable classes and a GT of movable objects of 0.5 m or more. Masks came from every 2nd frame. The 6 scenes are the 3 selection scenes plus the 3 confirmation-half scenes with the most large things; they were chosen before the segmentation ran, but no committed record names them before the results (notebook 13). A seventh, mixed-class scene (ac48a9b736) was added as a sensitivity check and is not in the pooled numbers; there the large things do worse (F1 0.30).
- **Large things:** recall 0.77 [0.68, 0.84], precision 0.47 [0.39, 0.54], F1 0.58.
- **Small things in the same scenes:** 0.42, 0.19 and 0.27. With masks from every 2nd frame they are unchanged (F1 0.27).
- **Visibility.** All large units are seen in more than 25 frames. Within that stratum small things reach 0.44.
- **What drives the gap.** The large things are almost all chairs, so the gap mixes size, class and room. It is not a pure size effect.
- **Failure modes.** Fusion is still the main loss, and neighbouring chairs merge.
- **Bottom line:** on these rooms the pipeline works clearly better for large, well-seen objects (notebook 13).

**Reference points.** No published number is directly comparable, since those use instance AP on meshes or reconstructed point clouds. Open-vocabulary 3D instance methods mostly report about 8–26 AP, under different protocols: 9–26 on ScanNet200, 10–21 on a 100-class ScanNet++ subset (the upper ends, 26.0 and 20.6, are both from one unreviewed preprint, OpenTrack3D), and 7.8 on ScanNet++ with its full label set (MaskClustering). The ScanNet++ authors report that their supervised baselines do poorly on small objects. With ground-truth masks, OpenMask3D's ScanNet200 AP roughly doubles (15.4 to 29.1), the same direction as our oracle gap.

### 4.12 Addendum (post hoc, 15 Dec): the precision–recall trade-off (notebook 15)

The author approved this experiment on 15 Dec, and it was declared in notebook 15 before it ran. It changes no frozen configuration, selects no new operating point and changes no number in §§1–4.11.

- **What was varied.** Only the two thresholds where §4.11 locates the recall losses, the stored-detection score `segdet.min_score` and the support filter `support.min_support`. Each was varied alone and both were loosened together: 16 SAM 3 and 15 Grounding DINO settings.
- **How it ran.** From the stored masks, on CPU, 3 seeds, τ = 0.25 m, class-aware.
- **Scenes.** The curve and its sentences were built and committed on the development set, that is the selection scenes and the diagnosis half (positions 1–20 of the large set). Then the same sweep ran once on the confirmation half (positions 21–40), which no threshold variation had touched.
- **Checks.**
  - Every frozen point reproduces the stored counts on every scene and seed.
  - An Opus verifier reproduced six non-frozen points exactly with the pipeline's own runner.
  - A second Opus verifier recomputed every number. It found two kinds of rounding error, in 16 table cells and in one value in the text, and they were fixed in notebook 15.

![Precision–recall sweep around the frozen points](figures/pr_curve.png)

- **Recall is available, at a steep label-precision cost.** On the confirmation half:
  - SAM 3 goes from recall 0.31 at label precision 0.11 (frozen) to 0.45 at 0.07 (`min_score` 0.3), and to 0.54 at 0.05 (`min_score` 0.4, `min_support` 0.5).
  - Grounding DINO goes from 0.20 at 0.20 to 0.31 at 0.14 (`min_score` 0.3), and to 0.47 at 0.05 (`min_score` 0.15).
  - Development has the same shape.
  - Tightening raises label precision to at most 0.15 (SAM 3) and 0.25 (Grounding DINO).
- **Against what is in the room, the cost can be bounded only where §4.11's adjudication covers the new FPs.**
  - At the frozen points, room precision on the confirmation half is 0.85 (SAM 3) and 0.69 (Grounding DINO).
  - At the loose points above only 8–39 % of the FPs were judged, so the bounds are wide: for example 0.25–0.96 for SAM 3 at (0.4, 0.5).
- **The best setting by the D-6 mean differs between the two scene sets.**
  - Among the swept settings, the frozen points rank 1st (SAM 3) and 2nd (Grounding DINO) on development, but 12th and 4th on confirmation.
  - These ranks count a scene with undefined F1 (no removed things, nothing inserted) as 0, the declared D-6 convention. §4.11 left such scenes out; under that convention Grounding DINO's frozen point ranks 1st on development (0.227), and the other three ranks are unchanged.
  - On confirmation, moderately loosened settings score up to 0.03 higher: SAM 3 gets 0.175 at `min_score` 0.6 against 0.145 at the frozen point.
  - These ranks are descriptive: the differences are at most 0.03 over 20 scenes, and no interval was computed. They also depend on the average. By pooled F1 the frozen points rank 5th of 16 (SAM 3) and 3rd of 15 (Grounding DINO) on confirmation, and SAM 3's best setting there is a stricter one (`min_score` 0.8: 0.188 against 0.165).
  - So the best threshold is not stable between scene sets to within a few hundredths of F1. The sweep does not show that looser settings are better.
  - The frozen points stay the headline; the curve is descriptive.
- **The recall difference between the models at the frozen points is partly a choice of operating point.**
  - Grounding DINO at `min_score` 0.3 reaches recall 0.26 at precision 0.18 on development and 0.31 at 0.14 on confirmation. Frozen SAM 3 has 0.23 at 0.16 and 0.31 at 0.11.
  - At higher recall SAM 3 is the more precise: on confirmation 0.42 at 0.11 (`min_score` 0.6), against 0.43 at 0.07 for Grounding DINO (`min_score` 0.2).
  - So the curves cross and neither model dominates. No interval was computed for these comparisons.

### 4.13 Addendum (post hoc, 15 Dec): a wider vocabulary (notebook 14)

The author approved this experiment on 15 Dec, and it was declared in notebook 14 before it ran. It changes no frozen configuration, no headline number and nothing in §§1–4.12.

- **What changed.**
  - SAM 3 was run with 32 added prompts on all frames of 12 diagnosis-half scenes (8,652 frames).
  - The prompts are the 32 classes of ScanNet++'s 84-class instance-benchmark list that are not anchors, not structure, fixtures or seats, not already covered by the 24 classes, and have a GT label of their own. This rule was fixed before any run.
  - The new detections were merged with the stored ones of the 24 base classes, and the frozen SAM 3 downstream (d6dcbbcf) ran with the 56-class vocabulary and GT class map.
  - Grounding DINO was not run: its single joint prompt would itself change with 56 classes.
- **Compared.**
  - Old (the §4.10 runs, 24 classes) against new, on the same 510 removal units (3 seeds), class-aware, τ = 0.25 m.
  - "Newly in-vocabulary" units have a GT label outside the 24 classes but inside the 56.
- **Checks.**
  - The GT graphs and removed ids are identical in both runs, and both runs re-score exactly.
  - The base part of every merged frame is bit-identical to the stored segmentation.
  - No scene failed. The first downstream run of one scene was refused by the evaluation guard: the new vocabulary hash changed the frozen file's sha1, which the guard pins. The copy now pins its own file, which differs from the frozen one only in the vocabulary hash (config hash d6dcbbcf in both). With the `REVISION` suffix that marks every run as coming from the copy, the copy differs from the repository in four places, not the two declared; the diff is stored (notebook 14).

| Units (all 12 scenes) | n | Recall old → new | Difference [95 % paired scene bootstrap] |
|---|---|---|---|
| All removed | 510 | 0.186 → 0.190 | +0.004 [−0.012, +0.018] |
| Base in-vocabulary | 364 | 0.261 → 0.242 | −0.019 [−0.052, 0.000] |
| Newly in-vocabulary | 43 | 0 → 0.209 | +0.209 [+0.044, +0.455] |
| Out of vocabulary in both | 103 | 0 → 0 | 0 |

- **No resolved recall change overall.**
  - The old run misses 415 units, 146 of them out of vocabulary. The 32 classes cover 43 of these 146 and find 9, from 7 classes; jar, the largest (13 units), is never found.
  - They also lose 8 base units and gain 1.
  - Without the four scenes excluded by §4.11's scene-exclusion rule, recall is unchanged at 0.260 (74 of 285 units both times).
- **Why base units change: tested.**
  - The base masks are identical in both runs. The cross-class mask NMS now also compares them with the new classes' masks, and 1,618 base masks are suppressed, every one by a new-class mask.
  - With the NMS restricted so that new-class masks cannot suppress base masks, the base masks equal the old run's in all 8,652 frames.
  - Base lifted detections fall by 4.3 %. Four classes with large relative falls hold 80 % of the loss: picture −28 % (mostly suppressed by painting), toilet paper −17 % (paper towel), towel −14 % (blanket) and box −9 % (tissue box, crate). Bottle also loses 136 detections (−3 %).
  - All 9 changes then go through the 0.8 support filter:
    - in 6 units it is the unit's own object (for example a box object's support ratio falls from 0.966 to 0.478);
    - in 3 units a neighbouring bottle's object fails the filter, so an unchanged bottle object is associated with the remaining GT bottle instead of being inserted.
- **Precision against the labels falls by a third,** from 0.175 to 0.117.
  - FPs rise from 447 to 732; 318 carry a new class, mostly cushion, monitor, rack and pot.
  - §4.11's adjudication does not cover these new-class FPs, so precision against the room is not known here.
  - Half of the new-class FPs (165) are 0.5 m or larger. With the size rule of §4.11 (fix 1), recall goes from 0.175 to 0.180 and precision from 0.220 to 0.170, a fall of 23 %.
- **Cost.**
  - The 32 prompts took 10.4 A40-hours, 4.31 s per frame against 2.28 s for the 24 base prompts on the same frames. Run as two passes, the 56 classes took 2.9 times the base time.
  - The second pass ran under heavier load and repeated the image encoding. One 56-prompt pass at the base time per prompt would take at most about 2.3 times the base (an estimate).
- **Reading.**
  - On these scenes a wider class list alone is not a cheap recall gain for this pipeline.
  - Near-synonym and container classes take the pixels of base classes in the cross-class NMS. The support filter, which counts only an object's own-class detections, then removes some of the weakened objects.
  - Coverage is also limited: 103 units stay out of vocabulary. Some carry raw labels that ScanNet++'s benchmark mapping keeps apart from an added class, for example "paper stapler" (4 units; stapler was added) and "file" (17, all in one bookshelf scene; file folder was added).

## 5. Failure analysis

Named categories, each with where it was measured:

1. **Few-view objects** (notebooks 07, 08):
   - Things seen in a few frames fail the fusion support filter (SAM 3) or never pass the detection threshold (Grounding DINO).
   - They are the largest group of misses (48 of SAM 3's 84 missed evaluation units; §4.2), and SAM 3's k/support filter accounts for 11 of the 23 units its downstream loses on 9071e139d9 even with oracle masks (F1 0.691; §4.3).
   - Well-seen evaluation things are also recalled about half as often as on the selection scenes.
   - On the 40 large-set scenes few-view units are a smaller share: units seen in ≤ 25 frames are 29 % of SAM 3's misses (§4.10).
   - **Per-unit causes on the large set** (post hoc, §4.11). These are mostly well-seen units: SAM 3's support-ratio misses have a median of 72 frames visible and its below-threshold misses 35.
     - SAM 3: 18 % of the misses have correct masks only below 0.7, and 22 % are lost at the support ratio.
     - Grounding DINO: 43 % have correct masks only below 0.4.
     - 82 of SAM 3's 373 fusion-stage units (22 %) and 40 of Grounding DINO's 116 had fewer than 3 frames of detections. They are in effect segmenter or threshold misses.
2. **Score depression under a joint prompt** (notebooks 05, 06, 07):
   - With one 31-phrase prompt, Grounding DINO scores well-masked towels and paper on f9f95681fd at 0.1–0.4.
   - Prompts chunked into groups of 3 classes raised box AP for some classes there (cup 0.20 → 0.51). But they lost the declared all-class A/B (chunked minus joint mean box AP@0.5: −0.007 to −0.048), so the joint prompt was kept.
   - On 0d2ee665be, correct masks of backpack, bag, book and speaker peak at 0.34–0.39, just under the frozen 0.4. The joint prompt may be the cause there too, but this was not tested for these objects.
3. **Nested and duplicate masks** (notebooks 04, 05, 08):
   - SAM 3 returns part and whole masks of one object. After NMS, nested same-class pairs on cc5237fd77 fall from 35,412 at score ≥ 0.05 to 1 at 0.7 and 0 at 0.8.
   - At the frozen thresholds, containment NMS changes nothing. A figure of 9,063 pairs quoted in notebook 04 did not reproduce and is corrected there.
   - With oracle masks, the Grounding DINO downstream's FPs are duplicates and fragments of remaining things (§4.3).
   - With its real masks, the FPs are mostly masks on no GT instance (notebook 07).
4. **Touching same-class things** (notebooks 03, 06):
   - Books lying stacked or side by side merge into one object through the 3D-overlap rule, and the merged object then fails the support ratio.
   - At the frozen SAM 3 config on cc5237fd77, books 19–23 end up in four multi-instance tracks (support ratios 0.32–0.73) that all fail the 0.8 ratio, hiding 4 removed (seed, thing) units of 3 books (`report_facts.json`, fact 5).
   - Books are also the largest missed class on the large set: 176 of its 858 units (146 in one scene, 3f15a9266d), matched 2 (SAM 3) and 3 (Grounding DINO) times (§4.10); §4.11: the book labels are mostly single books, and the large-set book misses are mostly below the score threshold or at the support ratio.
   - It also happens on 9071e139d9. Book obj_100 (visible in 4 stored frames) ends up in three book tracks merged with its neighbours; those tracks are detected in 9–22 of 18–40 expected frames and fail the ratio (0.40–0.63; fact 5). So some of the evaluation misses counted as few-view in §4.2 are also merges.
5. **Out-of-vocabulary things** (notebook 07): half of 0d2ee665be's removed units (cutting boards, pans, utensils, a toaster). Most of them are never segmented (12 of 18 units for SAM 3, 16 of 18 for Grounding DINO), by design, and in-vocabulary recall is reported next to all-things recall.
6. **Hanging things** (notebook 05): towels on a bar rest on neither a top plane nor a container, so the on/in rule cannot give them a correct anchor. They are 3 of the remaining anchor errors.
7. **Bad poses** (notebooks 01, 08; D-33):
   - On cc5237fd77, some COLMAP poses are wrong by up to about 11° and 38 cm, so masks from those frames are lifted to the wrong place.
   - Dropping those frames changes SAM 3's F1 there from 0.298 to 0.200, mostly through new FPs, and barely changes anything elsewhere.
   - Mesh-rendered depth hides such errors rather than removing them.
8. **Class confusions between flat things** (notebook 08): on 9071e139d9, SAM 3's class-agnostic F1 is 0.13 higher than its class-aware F1 (removed cups, papers and pictures with a prediction of another class in the same place). The embedding term cannot fix this, since association is class-gated (§4.6).
9. **Size asymmetry between GT and predictions** (post hoc, notebook 13, §4.11):
   - The thing definition drops GT objects with a side of 0.5 m or more, but the pipeline inserts objects of any size.
   - Inserted objects of 0.5 m or more are 17 % of SAM 3's and 30 % of Grounding DINO's large-set FPs: cardboard boxes, bins, towels, plants.
10. **Hard classes** (notebooks 04–06): boxes (0 of 4 on cc5237fd77, though matched often on the large set, §4.10) and power strips for both models; monitors and telephones for SAM 3.

**Worked examples.** Sixteen cases from the frozen runs, picked by hand to illustrate the categories above; they are not a sample. The pictures are not published, because they show ScanNet++ frames. The last six are from the extended scenes (notebook 11).

| Scene | Model | Thing | Outcome | Why |
|---|---|---|---|---|
| 9071e139d9 | SAM 3 | kettle (obj_127) | inserted | large, and visible in 255 frames |
| 0d2ee665be | SAM 3 | mouse (obj_68) | inserted | small, but in plain view on a desk |
| f9f95681fd | SAM 3 | cup (obj_38) | inserted | in plain view on a countertop |
| cc5237fd77 | Grounding DINO | book (obj_60) | inserted | inside a bookshelf; the anchor and the relation *in* are right |
| 9071e139d9 | SAM 3 | book (obj_100) | missed | visible in only 4 frames, and its masks merged with neighbouring books; the merged tracks fail the support ratio |
| 0d2ee665be | Grounding DINO | speaker (obj_31) | missed | a correct mask exists, but its best score is below the 0.4 threshold |
| f9f95681fd | SAM 3 | towel (obj_27) | inserted without an anchor | it hangs, and the on/in rule finds no support under it |
| 9071e139d9 | SAM 3 | picture (obj_25) | missed (class-aware) | a node is in the right place, but with another class |
| 0d2ee665be | SAM 3 | pan (obj_83) | missed | "pan" is not in the vocabulary, so neither model is asked for it |
| cc5237fd77 | SAM 3 | two stacked books (obj_19, obj_20) | missed | merged into one object with their neighbours, which fails the support ratio |
| 7b6477cb95 | SAM 3 | telephone (obj_47) | inserted | visible in 82 frames; matched at 9.7 cm, anchor right; Grounding DINO also finds it |
| 5eb31827b7 | both | laptop (obj_49) | inserted | visible in 113 frames; matched at 2.9 cm, anchor right |
| 3db0a1c8f3 | both | "keyboard" (obj_84) | missed | no mask above either threshold; probably a GT label error, since the frames show a flat slab without keys, perhaps a TV stand base |
| 3864514494 | SAM 3 | cup (obj_26) | missed | visible in 100 frames but detected in only 26, too few for the support ratio |
| 7b6477cb95 | SAM 3 | box (obj_61) | missed | fused with a touching box that was not removed, and matched to that box at 0.19 m; Grounding DINO finds it |
| 5eb31827b7 | SAM 3 | (cluster of 10 FPs) | false positives | a door covered with notes, inserted as paper and picture nodes; 8 of the 10 lie on no GT instance |

## 6. Limitations

- **Scope:**
  - Five main scenes, 5–23 removed things per seed and scene. Differences of one or two matches cannot be resolved, and the pooled Wilson intervals are optimistic, because the seeds share things.
  - The extended held-out scenes are the D-5 stretch scenes, partly looked at before (§4.9).
  - The large held-out set has a rule GT (§4.10). Its removed things were audited after the fact by agents (§4.11): 30 % have at least one error, but correcting them moves recall by only about 0.02. One scene holds 22 % of its units, and its unit-level intervals ignore the clustering of units in scenes (a scene bootstrap gives recall intervals about 3.5 times wider).
  - The size effect of §4.10 is not separated from frames visible or class.
  - **Precision depends on how much is removed.** Only inserted nodes are scored, so an FP counts the same whether 25 % or all of the things were removed, while the number of things that can be matched grows with the removed share. As a rough calculation, not a run (same recall and the same FPs per seed), SAM 3's large-set precision of 0.13 would be about 0.23 with 50 % removed and about 0.38 with everything removed. So precision and F1 compare models and settings on the same scenes, not across protocols.
  - Removal is simulated: the objects are still in the frames, so the benchmark tests re-detection, placement and anchoring, not real change.
  - The poses come from COLMAP, not a live SLAM system.
  - The relation rule reads the GT mesh of the anchors and the remaining things.
  - Lens distortion is ignored (pinhole model). For typical iPhone intrinsics (computed for one camera), this displaces lifted points sideways by about 0.5 cm per metre of depth (median over the image) and at most about 1 cm per metre near the edges. That is small against τ = 0.25 m. Applying the distortion did not improve lifting or F1 when it was tested on 30 December ([D-22](decisions.md)).
- **Selection:**
  - The settings rest on three scenes and 63 removed units, and SAM 3's pick changed in each of the three selection rounds (§3). In a post hoc leave-one-scene-out check, the settings chosen on two scenes score 0.219 (SAM 3) and 0.259 (Grounding DINO) on the third, against 0.304 and 0.364 for the frozen settings (§3).
  - The selection scenes have no few-view objects, and the operating points inherit that bias (§4.2).
  - The vocabulary is not independent of the held-out scenes. Its 24 classes are those present in at least 6 of the 50 nvs_sem_val scenes, and 47 of these 50 are held-out scenes. Only GT label counts were used, no images or model outputs, and the list was fixed before the evaluation scenes were segmented. On new scenes the out-of-vocabulary share could be higher than the 26–39 % seen here.
  - SAM 3's min_support sits on its grid's upper edge, and both k values were fixed by the declared tie-break over cells with a slightly higher mean.
  - Many fusion, support and cleaning parameters were never varied on real masks (D-6).
  - The frozen points are not the best of the swept threshold settings on the confirmation half, which no threshold variation had touched. In a post hoc sweep SAM 3's ranks 12th of 16 and Grounding DINO's 4th of 15 there by the D-6 mean (5th and 3rd by pooled F1), against 1st and 2nd on development; the differences are at most 0.03, without intervals (§4.12).
- **Missing or partial analyses:**
  - The oracle ceilings are reported on all frames only, although D-33 asked for pose-rule frames too.
  - Two analyses were declared in D-6 and not done: a recall–precision curve over 5 score thresholds on the evaluation scenes, and 2D mask quality on about 50 development-scene frames, including FPs per class on frames where the class is absent. The post hoc sweep of §4.12 covers the selection and large-set scenes instead, and the only 2D numbers are the box AP of the Grounding DINO prompt test (notebooks 05, 06).
  - The false-positive judging has no negative control (§4.11).
  - The embedding term (§4.6) was evaluated in one time-boxed round.
  - The wider-vocabulary test (§4.13) covers 12 scenes and SAM 3 only, and its new-class FPs were not adjudicated.
- **Label quality and precision:**
  - ScanNet++ labels small objects incompletely, and unlabelled real objects count as FPs.
  - By eye (agent-judged, all 1,811 large-set FPs), 91 % (SAM 3) and 79 % (Grounding DINO) of the FPs were judged to be real objects (§4.11). But 17 % and 30 % are predictions of 0.5 m or more (16 % and 22 % are real objects that our own thing definition excludes), and some sit on a labelled thing still in the graph.
  - Counting real objects absent from the labels as correct, precision would be 0.83 [0.78, 0.87] (SAM 3) and 0.69 [0.58, 0.79] (Grounding DINO); counting only the small ones, 0.69 and 0.52. With Sonnet as the final judge: 0.80 and 0.74, and 0.67 and 0.56. These are class-agnostic upper readings, although a spot check found the predicted class right in about 9 of 10 such FPs.
  - The 0.5 m size limit is applied to the GT but not to the predictions. The fix is reported post hoc (§4.11) and is not part of the frozen configurations.
  - About 4 wrong GT edges may remain on the evaluation scenes (§1).
- **Revised after seeing non-evaluation results** (§3): the cup/mug scoring (about +0.04 selection F1), the GT subtypes, the relation geometry and the selection-rule amendment. The prompt format was tested and not changed.
- **Untestable class pair:** bag vs backpack (1 backpack, no bag in the selection scenes).

## 7. Future work

- **Visibility-aware fusion:** a support filter that accepts objects seen in few frames, for example by lowering k when the expected visibility is low, or by a confidence-weighted support. An occlusion-aware count of expected frames (fix 2 of §4.11) lowered the declared criterion, so a different test is needed (version 2, below, is a first step).
- **Score calibration for Grounding DINO:** per-class thresholds, or chunked prompts with score normalisation, chosen by a declared A/B on more scenes.
- **Class-relaxed association:** let the embedding match an object to a nearby remaining node of another class, which targets FPs next to remaining nodes of another class (§4.6 gives the bound).
- **A hanging relation** (towel bars, hooks), and support inference beyond on/in.
- **The harder case:**
  - raw ARKit poses with an alignment that uses no COLMAP information (§4.8 tested only the COLMAP-anchored `aligned_pose`);
  - one view per object;
  - real change between two scans, e.g. 3RScan rescans.
- **More audited evaluation scenes,** chosen to include few-view and small-object regimes. Part B added five audited held-out scenes and 40 with a rule GT (their removed things audited post hoc, §4.11); what is missing is an audited set chosen for these regimes.
- **Separating size from visibility:** a first stratification on the 40-scene set leaves the size difference within well-seen units unresolved (+0.19, §4.10); a model of recall on size, frames visible and class together would need more units.
- **Well-seen misses:**
  - On the large set 71 % of the misses are units seen in > 25 frames.
  - §4.11 gives per-unit causes for all misses:
    - out of vocabulary: 42 % (SAM 3) and 38 % (Grounding DINO).
      - On 12 scenes, 32 more classes from ScanNet++'s benchmark list left recall about unchanged (§4.13). They cover 43 of the 146 out-of-vocabulary units and find 9, and overlapping classes suppress base detections in the cross-class NMS.
      - Untested next steps: merge near-synonyms into one scored class, as cup and mug already are, or pool them in fusion and the support test;
    - SAM 3 masks only below 0.7: 18 %, median best score 0.56;
    - SAM 3 tracks below the 0.8 support ratio: 22 %, with widely spread ratios;
    - Grounding DINO masks only below 0.4: 43 %, median best score 0.19.
  - On the development scenes, lowering either threshold or adding the occlusion-aware support of fix 2 lowered the D-6 criterion (fix 2 for Grounding DINO: against fix 1 alone), with one exception: Grounding DINO at `min_score` 0.35 ties the frozen point under the declared convention (0.2173 against 0.2169) and scores lower with undefined-F1 scenes left out (§4.11). On the confirmation half, moderately loosened thresholds score up to 0.03 higher (§4.12). Better-calibrated scores are still open; version 2, below, is a first change of the support test.
- **A detector without a word list, plus names** (notebook 17):
  - **Tried, post hoc.** On four of the 40 scenes the class-agnostic 3D detector CuTR ([Lazarow et al.](https://arxiv.org/abs/2412.04458)) covers 57 of the 168 small things that SAM 3 misses, 34 of them outside the 24 classes. It narrowly failed the pass mark set beforehand: 10.8 extra objects per scene and seed, against a limit of 10. Most of the extra objects look like real things without a label.
  - **Then with names.** On 20 of the 40 scenes a vision-language model (Qwen3.8-27B) named the finds that SAM 3 lacks. With settings chosen on the other 19 scenes, mean scene F1 is 0.168 against 0.177 for SAM 3 alone, and pooled F1 0.172 against 0.173. This fails the mark set beforehand (+0.01 in both), so the other 20 scenes were not used.
  - **With complete labels** (five of the 20 scenes, labelled and checked by agents only, 123 → 227 things): the precision of SAM 3 goes from 0.13 to 0.32 and its mean scene F1 from 0.130 to 0.219. The named finds show no gain (−0.008 mean, −0.004 pooled), but the setting fixed beforehand adds only 10 objects, so the test is weak.
  - **With complete labels in 15 rooms** (551 → 965 things) the named finds pass: +0.026 mean and +0.027 pooled F1, with the setting for each room chosen on the other 14.
  - **Names on 20 scenes.** At the best setting, two blind AI judges both call the name right for 65 of the 103 added objects that only count as wrong; 54 of these have no labelled partner.
- **A second version of the pipeline without a new model** (notebook 17, third and fourth follow-up, post hoc). Two rules: a clean-up of objects that are too large or lie on a present thing of another class, and a second chance for tracks with many frames that fail the 0.8 support ratio. They were found on five scenes and chosen on ten (mean scene F1 0.189 → 0.257, pooled 0.159 → 0.230).
  - **One test on the other 20 scenes** (positions 21–40, 339 → 1,120 things after labelling by AI agents, rules and code fixed beforehand): mean scene F1 0.222 → 0.298 (95 % interval of the gain +0.046 to +0.108), pooled 0.195 → 0.248, 15 scenes up, 4 down. Random rejected tracks instead of the chosen ones give +0.022 and +0.017.
  - **Limits.** The 781 added labels were made and cross-checked by AI agents. The author, not an independent annotator, checked 40 random ones: 39 are real separate small things (98 %, 95 % interval 87–100 %), and the name is right or acceptable for 38 (95 %, 83–99 %); on the original labels the gain is +0.030 and +0.013. Things that SAM 2.1 cannot outline, or that no photo shows well, are missing from the labels. These scenes had been used for this idea before: in the sweep of §4.12 a looser support limit (0.5 to 0.7 instead of 0.8) had a higher mean scene F1 on them (0.161 to 0.169 against 0.145, original labels). Almost all of the gain comes from the second chance, and other simple ways to pick well-seen tracks do nearly as well. In a complete graph version 2 inserts slightly more wrong objects than version 1 (140 against 126).
  - Recall is still 0.22. **Next:** the objects SAM 3 never finds, and an independent check of the labels.
- **Use the 0.5 m size limit on predictions** in the pipeline and re-freeze (version 2 drops only objects of 0.65 m or more). Post hoc it raises precision on every real-segmenter block. It costs some recall where fused boxes are inflated, and with oracle masks it only costs (§4.11).
- **Precision against complete labels:** an independent human check of the labels that AI agents made for 35 scenes, also of what they miss (notebook 17; so far the author has checked 40 of them), so that precision measures the pipeline and not the labels.
- **Dense same-class clusters:** with oracle masks, touching jars and knives merge in fusion on 09c1414f1b, as on 9071e139d9 (§4.11). These classes are outside the current vocabulary, so this limits the pipeline only once the vocabulary grows. Instance separation inside fusion is needed then. In the wider-vocabulary test of §4.13, jar's 13 removed units, all in 09c1414f1b, were never found; the cause was not traced.
- **Books on shelves:** the largest single class on the large set and almost never matched. §4.11 shows that the labels are mostly single books and the misses are mostly below the score threshold or at the support ratio. Better book detection on shelves is what is open.

## 8. Positioning against the literature

**Standard, cited rather than claimed** (from `docs/literature/synthesis.md` §5):
- 2D open-vocabulary masks lifted with depth and pose ([ConceptGraphs](literature/papers/2023-conceptgraphs.md), [DovSG](literature/papers/2024-dovsg.md), [OpenTrack3D](literature/papers/2025-opentrack3d.md));
- node matching by visual embedding plus geometric overlap ([DualMap](literature/papers/2025-dualmap.md): CLIP and 3D overlap; [DynamicGSG](literature/papers/2025-dynamicgsg.md): CLIP and rendered-mask IoU);
- hierarchical scene graphs ([Hydra](literature/papers/2022-hydra.md), [HOV-SG](literature/papers/2024-hov-sg.md));
- small objects attached to furniture ([HSGNav](literature/papers/2026-hsgnav.md), [OpenIN](literature/papers/2025-openin.md));
- support inference ([NYUv2](literature/papers/2012-nyuv2-support-inference.md)) and geometric support candidates ([3DSSG](literature/papers/2020-3dssg.md));
- centre-distance matching ([nuScenes](literature/papers/2019-nuscenes-center-distance-metric.md)).

**What is new here, to our knowledge** (coverage in `docs/literature/search_log.md`):
1. **A controlled, reproducible update benchmark on a public real dataset.** It scores recall, anchors and centroids per removed object, with blind evaluation scenes, frozen configs and declared analyses. Published update evaluations use:
   - lab success rates ([DynamicGSG](literature/papers/2025-dynamicgsg.md));
   - robot trials ([DovSG](literature/papers/2024-dovsg.md));
   - one simulated house ([3DSG-Updater](literature/papers/2024-3dsg-updater.md));
   - navigation success ([HSGNav](literature/papers/2026-hsgnav.md));
   - F1 of matched, new and absent objects on one simulated and three real scenes ([REACT](literature/papers/2025-react.md)). This is the closest comparison. Its ground truth is recorded from the system's own scene graph, so graph-construction errors are not counted. The real scenes use only chairs, tables and couches, cups and plates are excluded in the simulated one, and no anchor or centroid error is scored;
   - precision, recall and F1 of change detection in simulation ([Khronos](literature/papers/2024-khronos.md)).

   Real rescans (3RScan) are used for instance relocalisation, matching and change detection ([RIO](literature/papers/2019-rio-3rscan.md), [Living Scenes](literature/papers/2023-living-scenes.md), [Has Anything Changed](literature/papers/2023-has-anything-changed.md)), not for insertion into a scene graph.
2. **SAM 3 vs Grounding DINO + SAM 2.1 inside a 3D pipeline, on small objects,** with a per-stage loss decomposition.
   - The published 2D gap ([SAM 3](literature/papers/2025-sam3.md) at 54.1 cgF1 on SA-Co/Gold against 3.3 for Grounding DINO-T boxes prompting SAM 1; 37.2 vs 14.7 on LVIS) does not carry over here. We use the base checkpoint with SAM 2.1. In the SAM 3 paper base is only slightly better than tiny (box cgF1 6.0 vs 3.4 on SA-Co/Gold, against 55.7 for SAM 3; additional box-detection table in the appendix), so checkpoint size alone does not explain the difference. Grounding DINO + SAM 2.1 has the higher F1 on the selection, extended and large held-out scenes and SAM 3 on the two evaluation scenes; no F1 difference is resolved. At the frozen operating points, on the 40 large-set scenes (rule GT, post hoc), SAM 3 has the higher recall and Grounding DINO the higher precision, against labels that miss many small objects.
   - The two models lose in different stages.
3. **The object-level cost of iPhone LiDAR vs mesh-rendered depth:** about 1 cm of centroid error, and no recall difference these data can resolve. Prior ScanNet++ analysis is per pixel and per map ([Mobile-LIO](literature/papers/2026-mobile-lio-consumer-lidar.md)).
4. **On and in under a fixed anchor layer** of a room/anchor/thing graph, with an explicit hanging-object gap.
   - Flat graphs already model on and inside: [DovSG](literature/papers/2024-dovsg.md) (on / belong / inside) and [ConceptGraphs](literature/papers/2023-conceptgraphs.md) (LLM-labelled "on" / "in").

## 9. Reproduction, AI use and cost

**Reproduction.** [REPRODUCE.md](REPRODUCE.md) gives the commands: tests, report tables and figures, and the full path from the dataset to the results (image, per-scene inputs, segmentation, pipeline from a frozen file, analysis variants, analysis scripts). The full path needs ScanNet++ access, the model weights and a GPU machine. The scripts behind the post hoc sections (§4.11–4.13) are in `scripts/posthoc/`, with a [README](../scripts/posthoc/README.md) that says what each makes. Most need the unpublished run outputs. The numbers of the full FP adjudication can be recomputed from the published verdicts, and the leave-one-scene-out check of §3 from its stored table.

**Where results live:**
- derived tables in `docs/tables/`, including the FP verdicts of §4.11 without images (`n13_verdicts.json`; the label-audit verdicts are not published), the sweep of §4.12 (`n15_pr.json`), the wider-vocabulary runs of §4.13 (`n14_vocab.json`) and the leave-one-scene-out check of §3 (`n16_loso.json`);
- one entry per experiment in `docs/notebook/`, and decisions in `docs/decisions.md`;
- run folders, masks and rendered crops are not published, because they are derived from ScanNet++. The `outputs/…` paths in the notebooks refer to the GPU server.

**About this report:**
- Tables between `<!-- table:… -->` markers are generated by `scripts/make_report_tables.py` from `docs/tables/comparisons.json`. That file is written from the run directories by `scripts/analyse_comparisons.py`.
- Figures are generated by `scripts/make_figures.py` from the same file, and from `extended.json` and `b3.json` (`held_out_frames_visible.png`) and `n15_pr.json` (`pr_curve.png`).
- The numbers of §4.6 come from `docs/tables/embedding.json`, written by `scripts/analyse_embedding.py` (notebook 09).
- The part B tables of §4.8–4.10 are generated the same way from `docs/tables/poses.json`, `extended.json` and `b3.json` (`scripts/analyse_poses.py`, `analyse_extended.py`, `analyse_b3.py`; notebooks 10–12). `just report` regenerates the tables between the markers and every figure.
- Not regenerated: the table in "In short" (from the pooled rows of `poses.json`, `extended.json` and `b3.json`), the tuning tables of §3 (from `configs/frozen/` and notebooks 04–06) and its leave-one-scene-out table (from `docs/tables/n16_loso.json`), the anchor-accuracy table of §4.4 (copied from the ceiling table), the tables of §4.11 (from notebook 13), the table of §4.13 (from notebook 14 and `docs/tables/n14_vocab.json`) and the worked examples of §5.
- Numbers in the prose are quoted from these files or from the notebook entries named next to them.

**Development history.** This repository is a single-commit export. Commit hashes and `rev…` tags in the documents refer to a private development history, so the order "declared before run" cannot be checked here. The commit times below are from that history, which is available on request. They are commit times, not run start times (UTC+3, December 2026).

| What | Declared or fixed | First results committed |
|---|---|---|
| Hypotheses H-1 to H-4, original text last edited | 14 Dec 01:03 (1d27431) | see the rows below |
| Evaluation run (notebook 07) | configurations frozen 14 Dec 11:44 (e19da6f) | 14 Dec 11:59 (cc2814e) |
| Depth source, oracle ceilings (notebook 08) | 14 Dec 12:02 (5af6008) | 14 Dec 12:27 (d0f3741) |
| Embedding term (notebook 09) | 14 Dec 12:44 (e5c443a) | 14 Dec 12:54 (2297d1b) |
| ARKit poses (notebook 10) | 14 Dec 14:28 (965795b) | 14 Dec 14:51 (85c0098) |
| Extended held-out set (notebook 11) | 14 Dec 14:28 (965795b) | 14 Dec 14:58 (2a54b7e) |
| Large held-out set (notebook 12) | 14 Dec 14:34 (30494d0) | 15 Dec 02:20 (f67c0b6) |
| Precision–recall sweep (notebook 15, post hoc) | 15 Dec 14:34 (6d12c73) | development 15 Dec 15:04 (f556083), confirmation 15 Dec 15:15 (f0e5507) |
| Wider vocabulary (notebook 14, post hoc) | 15 Dec 14:34 (6d12c73) | 15 Dec 19:03 (635edb2) |
| Leave-one-scene-out check (notebook 16, post hoc) | 24 Dec 23:17 (2b68eec) | 24 Dec 23:20 (e46bdf8) |
| Class-agnostic detector probe (notebook 17, post hoc) | 25 Dec 13:25 (file, not committed) | 25 Dec |
| Names for its finds (notebook 17, post hoc) | 25 Dec 14:26 (file, not committed) | 25 Dec |
| Complete labels in five rooms (notebook 17, post hoc) | 25 Dec 16:49 (file, not committed; two label rules made precise by 17:06) | 25 Dec, labels frozen 17:12 |
| Complete labels in ten more rooms, five changes to the pipeline (notebook 17, post hoc) | 25 Dec before labelling; the five changes 18:29, after the labels were frozen at 18:08 (file, not committed) | 25 Dec |
| One test of version 2 on 20 further scenes (notebook 17, post hoc) | 29 Dec 19:37, rules and code, before labelling (file, not committed); labels frozen 20:36 | 29 Dec (scored once at 20:36, after the labels were frozen) |

**Revision history:**
- **Revisions 1 and 2** (14–15 Dec 2026): main results and parts B1–B3 (§4.8–4.10).
- **Revision 3** (15 Dec): the post hoc audit (§4.11).
- **Revisions 4 and 5** (15 Dec): the addenda §4.12 and §4.13.
- **Revision 6** (15 Dec): the human check of the FP verdicts (§4.11).
- **Revision 7** (15 Dec): corrections from a final self-check.
- **Revision 8** (24 Dec, after the talk): preparation for publication. No measured result changed. It narrows several claims, adds the tuning tables, a leave-one-scene-out check (notebook 16), a probe of a class-agnostic detector under future work (notebook 17, 25 Dec), the missing limitations and related work, and puts a short summary first. Notebook 13 lists every change of revisions 7 and 8.
- **Revision 9** (29 Dec): adds version 2 of the SAM 3 pipeline and its one test on 20 scenes under future work (notebook 17), and brings the GPU total up to date. The results of version 1 are unchanged.

**AI use.** The author chose the task, set the direction, made or approved many of the main decisions and checked samples of the results by hand. The camera-pose check, the audit of the low scores and the search that led to version 2 started from his questions and requests. Claude Code was used as a coding agent: it wrote and ran the code and the experiments and drafted the texts. Claude models also judged the image crops in the audits of the GT edges, the labels and the false positives, as marked in the text. Details: [ai_usage.md](ai_usage.md).

**Cost.**
- GPU use was about 9.4 A40-hours for the main results and parts B1–B2, mostly the one-time segmentation of all frames of 10 scenes, plus 20.8 A40-hours (measured; the pre-run estimate was 26) for the blind segmentation of the 40 large-set scenes, 1.1 A40-hours for the bigger-object side experiment of §4.11, 10.4 A40-hours for the wider-vocabulary experiment of §4.13, and about 3.5 A40-hours for notebook 17: about 45 A40-hours in total.
- All pipeline runs are CPU-only.
