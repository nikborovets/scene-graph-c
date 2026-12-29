# 14 — Wider vocabulary (post hoc experiment)

**Declared 2026-12-15, before any segmentation with the new prompts.**
- **Approval.** The author approved the experiment, on 10 to 15 scenes, through the coordinator, and the use of GPUs 0, 2 and 3 on that day.
- **Status.** Post hoc. It changes no frozen configuration and no headline number. Report revision 3 is tagged `rev3-fallback` (83c3b18).

## Question

About 40 % of the large-set misses are things outside the 24-class vocabulary (notebook 13), the largest single recall loss.
- How much of that loss does a wider vocabulary built from a dataset-level class list recover?
- What does it cost in false positives, precision against the labels and GPU time?
- The frozen downstream stays unchanged.

## Vocabulary (rule fixed before any run)

`scripts/build_vocabulary_n14.py` writes `configs/vocabulary_n14.json`.
- **Base.** The frozen vocabulary (version 2), unchanged: 24 classes, prompts, `gt_labels`, `class_merges`, anchors. Every GT thing that was in vocabulary keeps its class.
- **Candidates.** The 84 classes of ScanNet++'s own instance benchmark list (`metadata/semantic_benchmark/top100_instance.txt`), in file order. No label of any scene we test on is read.
- **Dropped candidates:**
  - anchors: 8;
  - labels the GT builder never makes a thing (structure, fixtures, seats): 18;
  - classes already covered by the base: 25;
  - `tv`, which has no free GT label.
- **Kept: 32 classes.** They are monitor, blanket, jacket, pillow, suitcase, crate, rack, printer, painting, bucket, cushion, basket, shoe rack, file folder, coat hanger, table lamp, container, slippers, cutting board, paper towel, pot, clock, pan, jar, soap dispenser, binder, bowl, tissue box, whiteboard eraser, toilet brush, stapler and marker.
- **Prompts and labels:**
  - Prompt = class name.
  - `gt_labels` = the name plus every raw label that ScanNet++'s `map_benchmark.csv` maps to it (`instance_map_to`).
  - That map holds only spelling variants and plurals, so most new classes have one GT label.
  - Finer raw labels such as "file", "pen" or "computer monitor" stay out of vocabulary. That is the dataset's own class definition and is not changed here.
- **Order.** New classes come after the base classes, so the base prompt order is unchanged.

## Scenes (fixed before either experiment runs)

| Experiment | Scenes |
|---|---|
| 14, wider vocabulary | the first 12 scenes of the diagnosis half in the fixed order of `configs/held_out_b3.json`: 09c1414f1b, 5f99900f09, f3685d06a9, 5942004064, 7bc286c1b6, c5439f4607, 578511c8a9, b0a08200c9, c50d2d1d42, f3d64c30f8, f2dc06b1d2, 3f15a9266d (8,652 frames) |
| 15, precision–recall curve | development: the 3 selection scenes and the 20 diagnosis-half scenes; confirmation, once: the 20 confirmation-half scenes |

- **Why the diagnosis half.** Experiment 14 tunes nothing, so the diagnosis half serves it as well as any scene. Its results cannot touch the confirmation half, which experiment 15 needs untouched by any threshold variation.
- **Not used:** the evaluation scenes.
- **Exclusion rule.** Four of the 12 scenes fall under the scene-exclusion rule of notebook 13 (5f99900f09, b0a08200c9, f2dc06b1d2, 3f15a9266d). Results are given with and without them.

## Segmentation

- **Model and settings.** SAM 3, the same weights and settings as notebook 12: all COLMAP frames, stored score threshold 0.05. Only the 32 new prompts are run.
- **Merge.** Each frame's new detections are merged with the stored notebook-12 detections of the 24 base classes.
  - SAM 3 encodes the image once and decodes each prompt independently (`segment.Sam3Segmenter`), so the merge equals a run with all 56 prompts.
  - The base detections stay byte-identical.
  - Merge checks: the frame sets of the two stores are equal, and the detection count of every merged frame is the sum of its parts.
- **GPUs.** 0, 2 and 3, each checked idle at its start; GPU 1 is not used.
  - `docker/run.sh` admits GPU 3 only with `SGC_GPU3_DAY` set to the current date. This is a one-day exception to D-10, approved by the author for 2026-12-15.
- **Detached.** The run is in a `tmux` session on the GPU server. GPU seconds come from the segmentation manifests.
- **Grounding DINO is not run.** Its frozen configuration uses one joint prompt. 56 classes would change that prompt's length and dilute its scores, and a chunked variant would be a different method. If time allows, it is declared separately.

## Downstream and scoring

- **Pipeline.** The frozen SAM 3 configuration (d6dcbbcf) is unchanged, with `configs/vocabulary_n14.json` in place of the frozen vocabulary. The vocabulary sets the class list, the cross-class NMS over all classes, and the GT class map.
  - It runs from a copy of the repo on the server (`outputs/n14/repo`).
  - The only differences from the repository are the vocabulary file and the vocabulary hash in the frozen file; the diff is stored.
- **Units.** The same removal units as notebook 12 for these scenes (3 seeds × removed things). Removal does not depend on the vocabulary; this is checked by comparing the removed ids per seed.
- **Old against new, same scenes and units** (τ = 0.25 m, class-aware):
  1. **Recall over all removed units**, the main measure, with a paired scene bootstrap of the difference.
  2. **Recall on the formerly out-of-vocabulary units** that the n14 map puts in vocabulary ("newly in vocabulary").
  3. **Recall on the base in-vocabulary units.** Do the added classes hurt them, for example through cross-class NMS?
  4. **Precision against the labels**, the FP count, and the FPs labelled with a new class.
  5. **GPU seconds** of the new prompts, per frame and in total.
  6. **Secondary, post hoc:** 1–4 with the prediction-side size rule of notebook 13 (fix 1).
- **No tuning.** No threshold, prompt or class is changed after any result is seen. A failed scene is reported as failed.

## Deviations found while running (15 Dec, before any result was looked at beyond one scene's smoke test)

- **Copy of the repo: four differences, not two.** Besides the vocabulary file and the vocabulary hash in `configs/frozen/sam3.json`, the copy differs in:
  - `REVISION`, which carries the suffix `+n14-vocabulary` so every run records that it came from the copy;
  - the sha1 pin of `configs/frozen/sam3.json` in `OPERATING_POINTS` (`src/scene_graph_c/pipeline.py`).
- **Why the pin changed.** The evaluation guard pins the frozen file's sha1, and changing the vocabulary hash inside the file changes that sha1. The first downstream run (f3d64c30f8) was refused for this reason. The copy now pins its own file, which differs from the frozen one only in `vocabulary_sha1` (checked field by field). The guard's clearance gives the same config hash, d6dcbbcf, in the copy as in the repository.
- **Stored diff.** All four diffs are in `outputs/n14/repo_variant.diff`. Nothing in the repository was changed.
  - The diff (`diff -ru`, excluding `__pycache__/` and a dashboard folder that is not part of this repository) is against the server checkout at 73a54c0 with uncommitted changes (REVISION `73a54c07fa69-dirty-6f165a8c109a`).
  - The old notebook-12 runs are at 5827ee4. Between the two commits `src/` changes only by a pose-source check and comments, nothing that acts on COLMAP runs.
  - A verifier confirmed that the server's `src/` equals the repository, and that the copy differs in these four files only.
- **Provenance in the run manifests.** The n14 run manifests record `segmentation.revision = null`, because `merge.py` writes none. The provenance of the merged segmentation is in their `merged_from` block.
- **Report changes beyond the addendum.** Besides §4.13, the report's In-short, §6, §7 and §9 carry one-line pointers to it, as revision 4 did for notebook 15. §4.13 lists them.
- **The merge against one 56-prompt run.** The declaration says the merge equals a run with all 56 prompts. That holds up to storage order and object numbering:
  - a joint run sorts a frame's detections by score across prompts, while the merge stores base first, then new;
  - both NMS steps order by score, and fusion is per class, so no reported number depends on this;
  - the new prompts did pay a second image encoding, which a joint run would not (see Cost).

## Results (15 Dec, from 18:24)

All 12 scenes ran:
- segmentation 14:42–18:23;
- the last frozen downstream run finished at 18:24;
- scoring finished at 18:25.

No scene failed. The first downstream run of f3d64c30f8 was refused by the evaluation guard before it started, and re-ran after the fix recorded under Deviations.

- **Checks, every scene and seed.**
  - The GT graph is the same in both runs, and so are the removed ids.
  - Each run, re-scored by `outputs/n14/n14_score.py` with its own GT class map, reproduces its stored `score.json` exactly.
  - The merge asserts the same frames as the stored notebook-12 segmentation and the prompts in `vocabulary_n14.json` order (`outputs/n14/merge.py`); each merge log line exists only because the asserts passed.
  - A verifier found the base part of every merged frame bit-identical to the notebook-12 segmentation, and the new part to the new-prompt run (8,652 of 8,652 frames).
- **Units.** 510 (seed, removed thing) pairs:
  - 364 base in-vocabulary;
  - 43 newly in-vocabulary (35 things);
  - 103 out of vocabulary under both maps.

**Main table** (all 12 scenes; old → new; 95 % paired scene-bootstrap interval of the recall difference, 200,000 resamples):

| Units | n | Recall old | Recall new | Difference [95 % interval] |
|---|---|---|---|---|
| All removed | 510 | 0.186 (95) | 0.190 (97) | +0.004 [−0.012, +0.018] |
| Base in-vocabulary | 364 | 0.261 (95) | 0.242 (88) | −0.019 [−0.052, 0.000] |
| Newly in-vocabulary | 43 | 0 | 0.209 (9) | +0.209 [+0.044, +0.455] |
| Out of vocabulary in both | 103 | 0 | 0 | 0 |

- **Bootstrap.** The first aggregate used 2,000 resamples. For the newly in-vocabulary row it gave [+0.048, +0.471]. The upper end sat at the top of its own Monte-Carlo band (+0.439 to +0.471 over 300 independent 2,000-resample runs); the lower end lay inside its band. The row has 43 units, 17 of them in one scene. All intervals here use 200,000 resamples; the 2,000-resample aggregate is kept as `outputs/n14/result_12_b2000.json`.
- **Precision against the labels.** It falls by a third, from 0.175 to 0.117.
  - FPs rise from 447 to 732. Of the 732, 318 carry a new class; base-class FPs fall from 447 to 414.
  - The new-class FPs are mostly cushion (96), monitor (69), rack (36) and pot (30). 165 of the 318 have a box side of at least 0.5 m, among them most monitors (54) and racks (33).
  - §4.11's adjudication covers the old run's FPs on these scenes, but not the 318 new-class FPs. So the new run's precision against what is in the room is not known.
- **Newly in-vocabulary units found.** 9 units (8 things) of 7 classes: crate 2, monitor 2, paper towel, pot, basket, clock and bucket 1 each.
  - The largest newly in-vocabulary class, jar, has 13 units, all in 09c1414f1b, and none is found. The cause was not traced.
- **Answer to the question in its own terms.**
  - The old run misses 415 units, 146 (35 %) of them out of vocabulary.
  - The 32 classes cover 43 of those 146 (29 %) and recover 9 (6 %).
- **Base in-vocabulary units.** 8 units are lost and 1 is gained. `outputs/n14/diag.py` (written after the results; descriptive) traces each one, and a verifier tested the cause directly (`outputs/n14/verify_b/mech.py`).
  - **Cause, tested.** The base raw masks are identical in both runs. The cross-class mask NMS now also compares them with the new classes' masks, and 1,618 base masks are suppressed, every one by a new-class mask.
  - With the cross-class NMS restricted so that new-class masks cannot suppress base masks, the base masks equal the old run's in all 8,652 frames.
  - Base classes that lose no mask in a scene have identical lifted detections, and fusion is per class, so they fuse into the same objects by construction (not compared object by object).
  - Base lifted detections fall from 36,040 to 34,493 (−4.3 %). Four classes with large relative falls hold 80 % of the loss (1,239 of 1,547): picture −28 %, toilet paper −17 %, towel −14 % and box −9 %; bag also falls 9 %, and bottle loses 136 detections (−3 %).
  - The suppressing classes are near-synonyms or containers: picture ← painting (495 masks), box ← tissue box (321) and crate (217), towel ← blanket (128), toilet paper ← paper towel (86), bag ← suitcase (68).
  - **All 9 changed units go through the support filter** (min_support 0.8; the ratio is detected over expected frames).
  - **6 units (5 lost, 1 gained): the unit's own object crosses the filter.** The same fused object exists in both runs within 5 cm.
    - Support ratios of the four lost objects: 0.941 → 0.788 and 0.928 → 0.475 (pictures, 5942004064), 0.966 → 0.478 (a box, c50d2d1d42) and 0.869 → 0.760 (a box, f3d64c30f8, two seeds).
    - The gained unit's computer-tower object (578511c8a9) loses one detection to monitor masks, yet passes: its expected frames fall from 22 to 16, so its ratio rises from 14/22 = 0.64 to 13/16 = 0.81.
  - **3 units (one bottle pair in 09c1414f1b, three seeds): the other bottle object fails the filter.** One bottle object loses 7 of 66 detections to soap-dispenser masks, and its ratio falls from 0.835 to 0.738. The unchanged bottle object (76 detections) is then associated with the unremoved GT bottle instead of being inserted.
    - In seeds 0 and 2 the removed bottle is obj_287. In seed 1 it is obj_286, and the old run's TP was the 76-detection object, inserted 0.20 m from it.
- **Without the 4 excluded scenes** (8 scenes, 285 units):
  - recall 0.260 → 0.260 (74 → 74 units; interval [−0.018, +0.025]);
  - base in-vocabulary 0.440 → 0.399 (all 8 losses are in these scenes);
  - newly in-vocabulary 0 → 0.179 (7 of 39);
  - precision 0.198 → 0.127.
- **With fix 1** (post hoc size rule, all 12 scenes):
  - recall 0.175 → 0.180 (interval [−0.012, +0.024]);
  - base 0.245 → 0.231, with 6 lost and 1 gained;
  - newly in-vocabulary 0.186;
  - precision 0.220 → 0.170, a fall of about a fifth instead of a third. FPs go from 316 to 448, 153 of them with a new class.
- **Cost.** The 32 new prompts took 37,303 GPU-seconds (10.4 A40-hours) for 8,652 frames, 4.31 s per frame. The 24 base prompts took 2.28 s per frame on the same frames in notebook 12 (sum of their manifests' `gpu_seconds_total`, 19,724.5 s).
  - Run as two passes, the 56 classes took 2.9 times the base time.
  - The new prompts took 1.4 times as long per prompt as the base prompts (0.135 against 0.095 s), and paid a second image encoding. They also ran on three cards at once, one container with 10 CPUs each, next to notebook 15's CPU sweep.
  - At the base time per prompt, one 56-prompt pass would take at most about 2.3 times the base (an estimate).
- **Out of vocabulary under both maps** (103 units). The largest groups are file (17, all in the bookshelf scene 3f15a9266d), knife (6), alligator clips (4) and paper stapler (4).
  - Some carry raw labels that ScanNet++'s benchmark mapping keeps apart from an added class: "paper stapler" (stapler added), "file" (file folder added) and "flip flop" (slippers added).
  - The declared rule keeps such finer labels out as the dataset's own class definition. Whether the new prompts would find these things is not known.

**Answer.**
- On these 12 scenes the wider vocabulary leaves overall recall about unchanged: +0.004 [−0.012, +0.018]. No gain above about 0.02 is supported.
- It finds 9 of the 43 newly in-vocabulary units, but loses 8 base units and gains 1. All 9 changes come from new-class masks that suppress base masks in the cross-class NMS, after which objects cross the support filter.
- It covers only 43 of the 146 formerly out-of-vocabulary units.
- Label precision falls by a third (0.175 → 0.117), and segmentation takes up to 2.9 times as long: 2.9 as two passes, at most about 2.3 as one 56-prompt pass (an estimate).
- A wider class list alone is not a cheap recall gain for this pipeline:
  - Near-synonym and container classes compete with base classes for the same pixels.
  - The support filter counts only an object's own-class detections, so it removes some of the weakened objects.

Files:
- `docs/tables/n14_vocab.json` (all numbers, unrounded except the bootstrap intervals). `outputs/n14/build_table.py` writes it from `outputs/n14/result_12.json` (written by `outputs/n14/n14_agg.py`, `N14_B=200000`), the score and diag files and the verifier's mechanism files.
- On the server: `outputs/n14/score/`, `outputs/n14/diag/`, `outputs/n14/verify_b/` (`mech.py`, `mech_<scene>.json`), `outputs/n14/n14_score.py`, `outputs/n14/diag.py` and `outputs/n14/merge.py`.

## Cut-off

Results analysed and verified by 08:00 on 2026-12-16 go into the report as an addendum section. Anything later is described as running or future work. Revision 3 is not changed otherwise.
