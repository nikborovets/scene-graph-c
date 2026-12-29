# 17 — A detector without a word list: does it see what SAM 3 misses? (post hoc probe)

**The rules were written on 2026-12-25 before any output of the detector was seen.** They were kept in a file, not committed first, so the history does not prove the order. The author approved the probe.

- **Status.** Post hoc and exploratory. It changes no frozen configuration and no reported result. The probe itself changed nothing in the pipeline. The [third](#third-follow-up-fifteen-rooms-and-changes-to-the-pipeline-itself-post-hoc-2026-12-25) and [fourth](#fourth-follow-up-one-test-of-the-second-version-on-20-further-scenes-post-hoc-2026-12-29) follow-ups led to version 2 of the SAM 3 pipeline, an option that is off by default.
- **Compute.** 3,844 frames on one A40, about 16 minutes for the four scenes side by side; the rest on CPU.
- **Code.** The scripts of the probe and of the follow-ups, and the labels made for them, are not part of this repository. The rules of version 2 are part of it (`object_rules` in the pipeline). The numbers of the fourth follow-up cannot be recomputed from this repository, because they need those labels and removal seeds 0–99.

## Question

About 40 % of the misses on the 40 scenes are things outside the 24-class list (notebook 13), and a longer list did not help (notebook 14). Both segmenters look for named things. Does a detector that needs no names see the small things that SAM 3 misses?

## Setup

- **Detector.** CuTR from [Cubify Anything](https://arxiv.org/abs/2412.04458) (Apple, code commit 00e9cb1, released RGB-D weights, research use only). From one RGB-D frame it gives class-agnostic 3D boxes with a score.
- **Scenes.** 09c1414f1b, 5942004064, 578511c8a9 and c50d2d1d42, from the diagnosis half of the 40-scene set, because runs with ground-truth masks exist for them. All 246 labelled small things count, not only the removed 25 %.
- **Input.** Every frame of the frozen SAM 3 run; RGB at 1024×768, iPhone depth, COLMAP poses.
- **From boxes to objects.** Boxes with score ≥ s are joined over frames when their centres are close (0.05 m or half the smaller longest side) and their longest sides differ by at most a factor of 2. Kept: at least 3 frames, longest side under 0.5 m. s runs from 0.10 to 0.90 in steps of 0.05.
- **Match.** Centre within 0.25 m, longest side within a factor of 2, one-to-one. The detector gives no names, so none are judged.
- **Missed by SAM 3.** A labelled thing without a same-class object of the frozen run within 0.25 m: 168 of the 246.
- **Extra objects.** Per scene and seed: detector objects that match no thing still in the graph, no SAM 3 object and no removed thing that SAM 3 missed.
- **Controls.** Boxes placed with the pose of another frame; finished objects moved by 0.5–1.0 m. The larger one counts.

**Pass mark, all three at one value of s:** (1) at least 30 % of the missed things are covered; (2) at least twice the control; (3) at most 10 extra objects per scene and seed.

## Result

| s | Missed things covered (of 168) | Control | Extra objects per scene and seed |
|---|---|---|---|
| 0.50 | 114 (68 %) | 20.5 | 85.5 |
| 0.60 | 97 (58 %) | 14.2 | 51.5 |
| 0.70 | 76 (45 %) | 10.0 | 22.7 |
| **0.75** | **57 (34 %)** | **6.9** | **10.8** |
| 0.80 | 40 (24 %) | 4.6 | 5.5 |

- **At s = 0.75** it covers 23 of the 77 missed things inside the 24 classes and 34 of the 91 outside. By scene, in the order above: 28 of 85, 17 of 50, 4 of 20, 8 of 13.
- **What the extra objects are.** With one matching against all labelled things at once there are 42 of them at s = 0.75. Two Opus agents saw their crops mixed with 22 objects that do match a label, without knowing which were which. Both called 37 of the 42 a separate thing, 4 a part of the room and 1 a group. At least two of the 37 are second copies of another one. The two judges are the same model, so they are not independent.
- **Room for F1.** SAM 3 alone has F1 0.241 on these scenes (57 TP, 231 FP, 129 FN). With the detector at s = 0.75 and a perfect name for every find it would be 0.247 to 0.335, depending on which thing a find is given to when several are near.

## Verdict

**Not passed, by a narrow margin.** At s = 0.75 only the limit on extra objects is missed (10.8 against 10). An independent recount by an Opus agent with its own code gives the same numbers there.

How much the verdict depends on details, all seen afterwards:

- It would pass at s = 0.76, or at 0.75 if extra objects were counted without one-to-one matching.
- It would miss mark 1 as well if a find could not count for a missed thing while it fits a labelled neighbour better (50 of 168, 29.8 %).
- Harder controls (moved by only 0.3–0.5 m, or placed beside random things) reach about 20 things, and the coverage is still 2.9 times that.

**Limits.** Four scenes, looked at before in notebook 13; s was varied on the same scenes; no names; most extra objects are real things without a label, so mark 3 partly measures the labels.

## Decision

Nothing is added to the pipeline. The detector does see things that the text prompts miss, so the open question is naming.

**Next step:** name the finds and test F1. It was run the same day, see below.

## Follow-up: names from a vision-language model (post hoc, 2026-12-25)

**The rules were again written to a file before any name was asked for,** and the author approved the run.

**Setup.**
- **Scenes.** Positions 1–20 of `configs/held_out_b3.json`, with the four above among them. Positions 21–40 were kept for one final test.
- **Finds.** Detector objects that match no SAM 3 object of any class.
- **Names.** Qwen3.8-27B (FP8, open weights, run locally) sees up to three crops per find. It answers with one of the 23 scored classes, "something else" or "cannot tell". Its probability for the class is the name confidence.
- **Score.** The frozen association, insertion and scorer; same removals. Without finds the code returns the stored counts of all 60 runs.
- **Settings.** Score limit, minimum frames and name confidence: 96 combinations. For each scene the one with the best mean scene F1 on the other 19 is used.
- **Pass mark for going on to the final test:** at least +0.01 in both mean scene F1 and pooled F1.

**Result: not passed, so the final 20 scenes were not used.**

| 20 scenes | Mean scene F1 | Pooled F1 | TP / FP / FN |
|---|---|---|---|
| SAM 3 alone | 0.177 | 0.173 | 123 / 696 / 477 |
| Plus named finds, settings from the other 19 scenes | 0.168 (−0.009) | 0.172 (−0.002) | 150 / 996 / 450 |
| Plus named finds, best setting on all 20 (optimistic) | 0.188 (+0.012) | 0.180 (+0.006) | 160 / 1020 / 440 |

The 95 % interval of the mean gain in the second row is −0.025 to +0.009. No gain is shown, and a loss is not shown either.

**What it shows.**
- **Naming is not the main problem.** At score limit 0.60, 65 of the 104 finds on labelled things of the 23 classes get the right class. Only 6 of 200 empty boxes at random spots get a class at all. Shuffled names give a mean F1 of 0.141.
- **The labels are part of it.** At the best setting 103 finds only ever count as wrong. Two blind AI judges, Opus and Sonnet, both call the name right for 65 of them, and 54 of these have no labelled partner. The finds were mixed with 26 that the scorer counts as right (both judges agreed on 21) and 30 with a swapped name (agreed on none).
- **Second copies cost too.** About 30 % of the insertions have an object of the same class within 0.25 m.
- **Ceiling.** With the true label for every find that has one, of any class, mean F1 would be 0.266.

An independent recount by an Opus agent with its own code gives the same numbers. No other way of choosing the settings that it tried passes.

**Decision.** Stop, as declared. Nothing is added to the pipeline. On the present labels this comparison cannot tell a real but unlabelled find from a wrong one, so the next useful step is a few scenes with complete labels for small objects.

## Second follow-up: complete labels in five rooms (post hoc, 2026-12-25)

**Question.** Does the picture change when every small object in a room is labelled?

**Labels.**
- **Rooms.** Five of the 20 scenes above, chosen by a rule on the number of labelled objects, not by scores. The probe scenes and scenes without a labelled object were left out. The final 20 scenes stay unused.
- **Labelling.** Two separate groups of Sonnet agents outlined every small object without a label in 209 photos. SAM 2.1 drew the outlines, and the mesh merged them in 3D. One more agent pass looked for what was missing. Two Sonnet judges checked each of the 162 candidates, and Opus settled the open cases. No agent saw a method's output, and no human checked these labels.
- **Outcome.** 123 labelled things became 227. The two groups found 92 and 86 of the 104 new ones, 81 of them in common. Both groups are the same model, so this shows agreement, not completeness.
- **Order.** The labels were frozen before any method was scored on them. Two label rules were made precise while labelling was under way.

**Settings.** Score at least 0.80, at least 3 frames, name confidence at least 0.80: the best setting on the other 15 scenes with the old labels. Pass mark: at least +0.01 in both F1 numbers and at least 4 of 5 rooms up.

**Result: no gain shown.**

| Five rooms, class-aware F1 at 0.25 m, 100 removal seeds | Mean scene F1 | Pooled F1 | Precision | Recall |
|---|---|---|---|---|
| Old labels, SAM 3 | 0.130 | 0.163 | 0.133 | 0.209 |
| Old labels, plus named finds | 0.127 | 0.156 | 0.121 | 0.220 |
| Full labels, SAM 3 | 0.219 | 0.230 | 0.321 | 0.179 |
| Full labels, plus named finds | 0.211 | 0.226 | 0.282 | 0.189 |

**What it shows.**
- **Incomplete labels hide much of the precision.** On the same rooms and the same predictions the precision of SAM 3 goes from 0.13 to 0.32.
- **The test of the detector is weak.** The strict setting adds only 10 objects in five rooms and none in one of them, so that room could not go up. The names of two finds decide the sign of the gain: they were called "paper" and lie on things labelled "paper towel".
- **A hint, not a result.** On the full labels 24 of the 96 settings gain at least 0.01 in both numbers, on the old labels 3. But a setting chosen on four rooms and tested on the fifth gives −0.003 and +0.013.

An Opus agent recounted the numbers with its own code and got the same ones.

**Next step:** more rooms with complete labels, so that a setting can be chosen on some and tested on others. It was done the same day, see below.

## Third follow-up: fifteen rooms, and changes to the pipeline itself (post hoc, 2026-12-25)

**Two questions.** Do the named finds help when settings can be chosen on complete labels? And can the present pipeline be improved without a new model?

**Order.** The rules were written before labelling. The labels of ten more rooms were frozen at 18:08, the five changes below were written down with fixed settings at 18:29, and only then was anything scored on these rooms with the new labels. With the original labels they had been scored before, in the first follow-up.

**Labels.** The ten rooms that were left of the 20 scenes, labelled like the first five by agents only: 428 things became 738. Of the 310 new ones two separate groups both found 278. Pairs of the same class closer than 25 cm (138) were looked at once more; nothing was labelled twice. No human checked these labels. The final 20 scenes stay unused.

**A. Named finds on 15 rooms: passed.** For each room the setting is chosen on the other 14. Mean scene F1 goes from 0.199 to 0.225 (+0.026, 95 % interval +0.003 to +0.049) and pooled F1 from 0.177 to 0.204 (+0.027); 11 rooms go up, 3 down. The same procedure with the old labels gives +0.005 and +0.014 and does not pass, so the incomplete labels hid the gain.

**B. Changes to the pipeline: all five passed.** Opus agents looked for the causes of errors on the first five rooms, other agents attacked their proposals, and five were kept. Settings come from the first five rooms; the table shows the ten new rooms. Pass mark: at least +0.01 in both F1 numbers, more rooms up than down, at least 6 of 10 rooms changed.

| Ten new rooms, full labels, 100 removal seeds | Mean scene F1 | Pooled F1 | Precision | Recall | Rooms up / down |
|---|---|---|---|---|---|
| SAM 3, frozen pipeline | 0.189 | 0.159 | 0.253 | 0.116 | |
| 1. Clean-up | 0.207 (+0.018) | 0.173 (+0.014) | 0.344 | 0.116 | 9 / 0 |
| 2. Clean-up, CuTR rescue | 0.248 (+0.059) | 0.230 (+0.071) | 0.308 | 0.183 | 9 / 1 |
| 3. As 2, plus named finds | 0.246 (+0.057) | 0.230 (+0.071) | 0.284 | 0.193 | 9 / 1 |
| 4. Clean-up, closest views | 0.259 (+0.070) | 0.230 (+0.071) | 0.325 | 0.178 | 9 / 0 |
| 5. Clean-up, frames × support | 0.257 (+0.068) | 0.230 (+0.071) | 0.340 | 0.173 | 10 / 0 |

- **Clean-up:** drop objects of 0.65 m or more, which the graph leaves out by definition, and do not insert an object whose centre lies within 5 cm of a present thing of another class.
- **CuTR rescue:** a track that the support filter rejected comes back if the class-agnostic detector sees an object in the same place.
- **Closest views:** a track is also accepted if it is detected in 80 % of its 20 closest frames.
- **Frames × support:** a rejected track comes back if the number of its frames times its support ratio is at least 10, unless an accepted object of its class is in the same place.

**What it shows.**
- **The support filter is too strict for small things.** It asks for a detection in 80 % of the frames where the object should be visible. On the first five rooms SAM 3 detects small things in 82 % of the frames from closer than 0.75 m, but only in 31–39 % from beyond 2 m.
- **No second model is needed for this step.** Change 5 does as well as the rescue with CuTR, and named finds on top of the rescue add nothing.
- **The gain does not come only from the new labels.** With the old labels changes 1, 4 and 5 pass too (change 5: +0.014 and +0.029).

**Limits.** Ten rooms, labelled by agents only. The rules were found on five rooms after several hundred settings; five changes were tested at once. The limits of changes 4 and 5 count frames, so they depend on the frame step of the video. Changes 2 to 5 differ by less than these rooms can resolve. They share the clean-up and mostly the same rejected tracks, so they are one finding, not five. The clean-up uses the names in the given graph, which are perfect here; in a real graph it will help less.

**Checks.** Two Opus agents recounted both comparisons with their own code. Comparison A and changes 1, 4 and 5 are identical; changes 2 and 3 differ by up to 0.003, because the written rule leaves one detail open. The project's own insertion and scoring code gives the same counts for changes 1, 4 and 5. One control matters: the clean-up plus the same number of **random** rejected tracks gains +0.027 and +0.034 on average (best of 20 draws +0.047 and +0.050). So part of the gain of change 5 comes from adding objects at all, and about +0.04 from choosing the right ones.

**Decision.** The frozen pipeline and its results stay as they are. By the rule set beforehand, change 5 is the candidate for a second version: the simplest one within 0.01 of the best. It needs one test on the 20 scenes kept for it, and those need complete labels first. These scenes are new to the follow-ups of this notebook, but not to the project: the frozen pipeline was scored and its errors were analysed on them (notebooks 12, 13 and 15).

The test was run on 29 December, see below.

## Fourth follow-up: one test of the second version on 20 further scenes (post hoc, 2026-12-29)

**Question.** Does change 5 (clean-up, frames × support) beat the frozen pipeline on scenes that were not used to find or choose its settings?

**Order.** The rules, the pass mark and the code were fixed at 19:37, before any of these scenes was opened for labelling. The labels were frozen at 20:36, and the score was computed once, right after.

**Scenes.** Positions 21–40 of `configs/held_out_b3.json`, all 20. One of them, d755b3d9d8, was flagged before the score: the phone lost its track there, and its depth is about 11 cm off the mesh. It stays in the result.

**Labels.** Same steps as before: two separate groups of agents, a last search, two judges, an Opus agent for open cases. 339 things became 1,120. Of the 781 new ones both groups found 708. 431 close pairs of the same class were looked at once more; nothing was labelled twice. No human had checked these labels when the test was run; a sample was checked the same evening, see below.

**Pass mark.** At least +0.01 in both F1 numbers, more scenes up than down, at least half of the scenes changed, and the 95 % interval of the mean gain above 0.

**Result: passed.**

| 20 scenes, full labels, 100 removal seeds | Mean scene F1 | Pooled F1 | Precision | Recall | Scenes up / down | 95 % interval of the mean gain |
|---|---|---|---|---|---|---|
| Version 1 (frozen) | 0.222 | 0.195 | 0.259 | 0.156 | | |
| **Version 2: clean-up, frames × support** | **0.298 (+0.076)** | **0.248 (+0.053)** | 0.291 | 0.216 | 15 / 4 | +0.046 to +0.108 |
| *For information:* clean-up only | 0.226 (+0.005) | 0.201 (+0.007) | 0.296 | 0.153 | 10 / 2 | −0.009 to +0.016 |
| *For information:* clean-up, closest views | 0.268 (+0.046) | 0.230 (+0.035) | 0.270 | 0.200 | 14 / 4 | +0.023 to +0.073 |
| *For information:* version 2 without the same-place rule | 0.294 (+0.072) | 0.242 (+0.047) | 0.265 | 0.223 | 16 / 3 | +0.042 to +0.104 |

- **The choice of tracks matters.** The clean-up plus the same number of random rejected tracks gains +0.022 and +0.017 on average. None of 200 draws reaches version 2.
- **The added objects are real about as often as the old ones.** Of the 144 tracks brought back 58 % lie on a thing of the same class within 25 cm; for version 1 it is 61 %. Their weak point is the name: 22 % lie on a thing with another name, against 13 %.
- **The gain is broad.** Without the five best scenes it is still +0.044 and +0.039. Without d755b3d9d8 mean scene F1 goes from 0.225 to 0.305.

**Limits.**
- **These scenes were not untouched for the idea.** Notebook 15 ran 16 SAM 3 settings on them with the original labels, and a looser support limit (0.5 to 0.7 instead of 0.8) had a higher mean scene F1 there (0.161 to 0.169 against 0.145). The agents that proposed the changes had read this. The form of the rule and its numbers come from the first five labelled rooms.
- **The clean-up did not repeat its earlier gain.** Alone it would fail the mark here. Almost all of the gain comes from the tracks brought back.
- **The formula is not special.** Picking the same number of tracks by most frames gives +0.065 and +0.050, a plain support limit of 0.5 with the clean-up +0.068 and +0.042.
- **More wrong objects when nothing is missing.** Version 2 inserts 140 wrong objects into the 20 complete graphs, version 1 inserts 126.
- **Agent-made labels.** 339 of the 1,120 labels come from ScanNet++; the other 781 were added by agents, and a human has checked only 40 of them. Things that SAM 2.1 cannot outline, or that no photo shows well, are missing for both versions, so "full labels" means as full as the agents could make them. On the original labels (18 scenes with at least two things) the gain is +0.030 and +0.013, with an interval from +0.002 to +0.060.
- Recall is 0.22, so about four of five removed things are still not put back. The limit of 10 counts frames and depends on the frame step of the video.

**Checks.** An Opus agent recounted every row with its own code and got the same numbers. The project's own association, insertion and scoring give the same counts in 1,600 runs. A second Opus agent tried to break the result; it found nothing that invalidates it, and the first four limits are its findings.

**The author's check of 40 added labels** (29 December, after the test; the labels and scores stay as they are). A simple random sample of the 781. The sample, the questions and the way to count were fixed before any card was made. For each card he first wrote what he saw, then judged the thing and the outline, and only then saw the label's name.

| | Count | Share | 95 % interval |
|---|---|---|---|
| A real, separate small thing | 39 of 40 | 98 % | 87–100 % |
| Name right | 34 of 40 | 85 % | 71–93 % |
| Name right or acceptable | 38 of 40 | 95 % | 83–99 % |
| Real thing, and name right or acceptable | 37 of 40 | 92 % | 80–97 % |

- The outline covers the whole thing on 39 cards and a part of it on one. The two wrong names are a "box" and a "tool holder".
- **Limits.** One person, the author, who knew that agents had made the labels. On 7 cards he could not name the thing before he saw the label, so on those the name check is weak. The check says nothing about things that have no label.

**Decision.** Change 5 becomes version 2 of the pipeline, as an option (`configs/frozen/analysis/sam3_v2.json`). Version 1, its config and all results in the report stay as they are.
