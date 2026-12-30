# Putting small objects back into a 3D scene graph

[Report](docs/report.md) · [Slides (PDF)](docs/slides/scene-graph-c-slides.pdf) · [Experiment notebooks](docs/notebook/) · [Reproduce](docs/REPRODUCE.md) · [Code map](docs/CODE_MAP.md)

Nikolai Borovets, December 2026 · DTL (Digital Talent Lab), Track D "Living Scene Graphs", subproject C

A robot that has to fetch a cup needs to know which table or shelf the cup is on. A 3D scene graph stores this as a tree: rooms, then furniture, then the small objects that are *on* or *in* the furniture. Small objects move often, so this part of the graph is the first to go out of date.

**Task:** find small objects in iPhone colour and depth frames with known camera poses, place them in 3D, and add each one to the graph under the right piece of furniture.

**Result:** on three sets of held-out [ScanNet++](https://scannetpp.mlsg.cit.tum.de/scannetpp/) scenes, 47 scenes in all, the pipeline finds 14–24 % of the removed objects with SAM 3 and 10–16 % with Grounding DINO + SAM 2.1. On the three scenes used for tuning it finds 49 % and 41 %. Of the objects it adds on the held-out sets, 8–18 % and 10–31 % match a removed one. With ground-truth masks the later 3D steps work well. With real masks, objects are lost mainly because their class is not on our list of 24 (about 40 % of the misses), because the detection score is below the threshold, or because the object is detected in too few of the frames where it should be visible. Much of the low precision appears to come from incomplete labels and from a size mismatch in our own test (finding 5). These are the numbers of version 1, the pipeline frozen before the held-out runs; a later version 2 of the SAM 3 pipeline is described [below](#main-findings).

## The test

![Toy scene graph: the full graph, the same graph with the cup removed, and the graph after the pipeline has put the cup back](docs/figures/task_toy_graph.svg)

We remove about 25 % of the small objects (largest side under 0.5 m) from the ground-truth graph, run the pipeline on the frames, and count what comes back. This is repeated in three rounds per scene, each with a new random choice.

- **Found:** a new node of the same class (cup and mug count as one) whose centre is within 0.25 m of the removed object, matched one-to-one.
- **Recall:** the share of removed objects that are found. Objects outside our list of 24 classes count as missed.
- **Precision:** the share of added nodes that match a removed object. Any other added node counts as an error, even if it is a real object that ScanNet++ does not label.
- **Not tested:** real change. The removed objects are still in the images, so the test measures detection, placement and attachment to furniture.

## The data

We use 50 indoor scenes of ScanNet++. The pipeline gets the iPhone recording of a room: colour frames (1920×1440), LiDAR depth (256×192) and camera poses computed with COLMAP. The laser scan of the same room, with its object annotations, gives the ground-truth graph. Three scenes were used for tuning and 47 were held out.

## The approach

```mermaid
%%{init: {"flowchart": {"rankSpacing": 28, "nodeSpacing": 24}}}%%
flowchart LR
  F["RGB-D frames,<br/>camera poses"] --> S["1. Segment"] --> L["2. Lift"] --> U["3. Fuse"] --> A["4. Associate"]
  G["Graph with<br/>objects removed"] --> A
  A -->|new| R["5. Attach"] --> O["6. Insert"]
```

1. **Segment:** find object masks in each frame by class name.
2. **Lift:** turn each mask into 3D points, using the depth image and the camera pose.
3. **Fuse:** merge the points from many frames into objects, and drop objects seen in too few of them.
4. **Associate:** check whether the object is already in the graph.
5. **Attach:** if it is new, choose the piece of furniture and *on* or *in*.
6. **Insert:** add the node and its edge to the graph.

Two segmenters are compared in step 1: SAM 3, and Grounding DINO boxes refined by SAM 2.1. The other steps use the same code, with settings chosen separately for each segmenter.

## Results (version 1)

| Scenes | Removed objects | SAM 3: recall / precision / F1 | Grounding DINO + SAM 2.1: recall / precision / F1 |
|---|---|---|---|
| 3 selection scenes (used for tuning) | 63 | 0.492 / 0.214 / 0.298 | 0.413 / 0.313 / 0.356 |
| **2 held-out scenes** (main test, run once) | 105 | 0.200 / 0.175 / 0.187 | 0.105 / 0.314 / 0.157 |
| **5 more held-out scenes** | 159 | 0.138 / 0.079 / 0.101 | 0.107 / 0.104 / 0.105 |
| **40 more held-out scenes** | 858 | 0.237 / 0.133 / 0.170 | 0.162 / 0.224 / 0.188 |

All values are pooled over the scenes in the row and the three rounds; an object removed in two rounds counts twice. Resampling the 40 scenes gives wide 95 % intervals for recall: 0.15–0.35 (SAM 3) and 0.10–0.27 (Grounding DINO). The 5 scenes were partly looked at before the runs, and the on/in relations of the 40 come from an automatic rule that was not checked beforehand ([report §4.9 and §4.10](docs/report.md)).

![F1 per scene for both models, with real masks and with ground-truth masks](docs/figures/selection_vs_heldout.png)

*F1 on the five main scenes. Filled dots: the real pipeline. Open circles: the same later steps with ground-truth masks. Left of the dashed line: scenes used for tuning. The figure averages F1 over the three rounds, so its values differ slightly from the pooled table.*

**How much was tuned?** Six settings per model, chosen on the three selection scenes from 1,440 (SAM 3) and 1,200 (Grounding DINO) combinations, in the last of three tuning rounds and by a rule fixed before the final ones. Some choices were made after seeing results on the selection scenes, all before the held-out runs: we merged cup and mug in scoring (selection F1 about +0.04), chose the on/in tolerances from 7 variants and amended the selection rule once ([report §3](docs/report.md#how-much-was-tuned)).

**Is it over-tuned?** Possibly in part; the scores on the selection scenes are optimistic. On the two held-out scenes mean F1 falls from 0.304 to 0.184 (SAM 3) and from 0.364 to 0.163 (Grounding DINO). Harder scenes may explain some of this, and we cannot separate the two causes. Two checks were made after the main results:

- **Leave one scene out.** With the settings chosen on two of the selection scenes, mean F1 on the third is 0.219 (SAM 3) and 0.259 (Grounding DINO), against 0.304 and 0.364 for the final settings, which were chosen with that scene included. Most of the difference comes from one scene, so three scenes are too few to fix the settings firmly ([notebook 16](docs/notebook/16-leave-one-scene-out.md)).
- **Re-tuning.** On 20 of the 40 scenes, the best of the 16 and 15 threshold settings we tried gains at most 0.03 F1, so re-tuning the two main thresholds would not close the gap. The chosen settings rank 12th and 4th there ([report §4.12](docs/report.md)).

## Main findings

1. **Neither model is shown to be better in F1.** At the chosen settings, SAM 3 finds more objects on the 40 scenes and Grounding DINO is right more often. With a lower score threshold, Grounding DINO reaches similar recall.
2. **With ground-truth masks the 3D steps work well.** Pooled F1 is then about 0.86 with SAM 3's settings, on the five main scenes and on four of the 40, and 0.56–0.62 with Grounding DINO's settings. This is an optimistic bound. Ground-truth masks include objects outside the 24 classes, which the real models cannot find, and never contain unlabelled objects. They also mostly pass our filter, so the test does not separate bad masks from a filter that is too strict.
3. **The two models lose objects for different reasons.** On the 40 scenes about 40 % of the misses are outside the 24 classes. Another 43 % of Grounding DINO's misses have a mask, but its score is below the threshold. For SAM 3 that is 18 %, and 22 % fail our filter, which wants an object detected in at least 80 % of the frames where it should be visible.
4. **Objects that are found usually get the right furniture.** On the 40 scenes the attachment agrees with the reference for 92 % (SAM 3) and 94 % (Grounding DINO) of the found objects, or 85 % and 88 % after an audit of the reference relations by AI agents. The reference comes from the same geometric rule and the same mesh, so this shows agreement with the rule, not that relations can be read from images.
5. **Much of the low precision appears to come from incomplete labels and from our own size mismatch.** Of the "wrong" additions on the 40 scenes, 64 % (SAM 3) and 38 % (Grounding DINO) were judged to be small real objects without a label. Another 16 % and 22 % are real objects of 0.5 m or more, which our definition of a small object excludes but the pipeline does not filter. Filtering by size raises precision from 0.133 to 0.151 and from 0.224 to 0.291. If the small unlabelled objects counted as correct, precision would be about 0.69 and 0.52. These two are upper readings: AI models judged the image crops, without control items, and whether the class name is right was ignored. The author checked 40 of the 767 items.
6. **Phone depth costs little here.** Compared with depth rendered from the laser scan, iPhone LiDAR adds about 1 cm of position error (SAM 3, two held-out scenes). We found no difference in recall, though the test is small.
7. **Two simple additions did not help.** A visual embedding in step 4 changed no score on the two main held-out scenes. Adding 32 classes on 12 scenes left SAM 3's recall about the same (0.186 to 0.190) and lowered precision from 0.175 to 0.117.

Findings 2 (the four new scenes), 3, 5, the audit in 4 and the wider class list were analysed after the main results were known. The report marks every such analysis as post hoc.

**Version 2 (SAM 3 only, an option, off by default).** All numbers above are version 1. With the option, objects seen in many frames that fail the support filter come back; objects that are too large, or lie on a present object with another name, are left out. The rules were found on five of the 40 scenes, chosen on ten others and tested once on 20 more: mean scene F1 rises from 0.222 to **0.298**, pooled F1 from 0.195 to **0.248**. These values use fuller labels and 100 removal seeds, so they cannot be compared with the main table. Limits: of the 1,120 labels in these 20 scenes, 339 come from ScanNet++ and 781 were added by AI agents that cross-checked each other. The author checked 40 random added ones: 39 are real separate small things, and the name is right or acceptable for 38. Nobody checked what the labels still miss; on the original labels the gain is +0.030 and +0.013; an earlier sweep on these 20 scenes had hinted that a looser filter helps ([notebook 17](docs/notebook/17-class-agnostic-detector.md), config `configs/frozen/analysis/sam3_v2.json`).

**Another lead we tried:** a detector that needs no class list. In a post hoc probe on four of the 40 scenes, [CuTR](https://arxiv.org/abs/2412.04458) covered 34 % of the small objects that SAM 3 misses. It narrowly failed the pass mark set beforehand, with 10.8 extra objects per scene against a limit of 10; most of these look like real objects without a label. We then named its finds with a vision-language model on 20 scenes. F1 did not rise (0.168 against 0.177 for SAM 3 alone). Two blind AI judges found the name right for 65 of the 103 added objects that count as wrong, which pointed to the incomplete labels ([notebook 17](docs/notebook/17-class-agnostic-detector.md)).

So agents labelled the small objects that had no label in five of these rooms: the precision of SAM 3 rose from 0.13 to 0.32 on the same predictions, and the named finds still showed no gain, on only 10 added objects. With 15 such rooms they do help (+0.026 mean, +0.027 pooled F1), but the simple rules of version 2 gain more without a second model.

## Compute and offline use

The pipeline runs offline, on a finished recording with COLMAP camera poses, not with a live SLAM system. Segmenting the 40 scenes took 20.8 GPU-hours on an NVIDIA A40 for both models together (15.45 for SAM 3, 5.36 for Grounding DINO + SAM 2.1), so about half a GPU-hour per scene. The later steps need only a CPU. Nothing was measured on a robot.

## Main limits

- The main test has only two scenes, and one of the 40 scenes holds 22 % of their removed objects.
- The 24 classes were chosen from label counts over all 50 scenes, so the class list is not independent of the held-out scenes.
- Precision and F1 depend on the share of objects removed (25 % here), so they compare models only within this test.
- Step 5 reads the ground-truth mesh of the furniture and of the objects still in the graph.

More in [report §6](docs/report.md#6-limitations).

## Run the tests

No dataset, model weights or GPU needed. With [uv](https://docs.astral.sh/uv/) 0.13.2 or newer, in a clone of this repository:

```bash
uv sync
uv run pytest -q
```

Expected: 553 passed, 10 skipped (the skipped tests need `open3d` or OpenCV, which are only in the Docker image). The tests cover the library, the pipeline runner, the leave-one-scene-out check and the published false-positive verdicts, but not the other scripts that compute the report's statistics.

With [just](https://just.systems) also installed, `just report` rebuilds the main tables and all report plots from the stored results, again without data. Running the full pipeline needs ScanNet++ access, model weights and a Linux GPU machine: see [docs/REPRODUCE.md](docs/REPRODUCE.md).

## Where things are

| Path | Content |
|---|---|
| [docs/report.md](docs/report.md) | The full report; start with "In short" |
| [docs/slides/scene-graph-c-slides.pdf](docs/slides/scene-graph-c-slides.pdf) | Slides of the talk, in a version without dataset images |
| [docs/notebook/](docs/notebook/) | One entry per experiment, 01 to 17 |
| [docs/decisions.md](docs/decisions.md), [docs/hypotheses.md](docs/hypotheses.md) | Design decisions; hypotheses with their outcomes |
| [src/scene_graph_c/](src/scene_graph_c/), [tests/](tests/), [scripts/](scripts/) | Library, tests, command-line scripts |
| [configs/frozen/](configs/frozen/) | The exact settings behind the results |
| [docs/CODE_MAP.md](docs/CODE_MAP.md) | Every module and script, and what codes such as `D-6` mean |

Commit hashes and `rev…` tags in the documents refer to the private development history, which is not part of this repository.

## Data and licences

- **ScanNet++ is not included.** There are no ScanNet++ scans, images, depth, meshes, poses, masks or annotation files here. The repository does hold results derived from the dataset: scene and object ids, class labels and label counts, room sizes, scores, results and audit verdicts per object, and corrections of on/in relations made in this project by AI agents (`gt_corrections/`). [NOTICE](NOTICE) lists them. Get the data from the [ScanNet++ site](https://scannetpp.mlsg.cit.tum.de/scannetpp/) under its [terms of use](https://scannetpp.mlsg.cit.tum.de/scannetpp/static/scannetpp-terms-of-use.pdf): non-commercial research and education only, no sharing with people who have not signed them.
- **Model weights are not included** and keep their own licences ([list](docs/REPRODUCE.md#32-model-weights)). This work uses SAM 3 (SAM Materials, Meta) under the SAM License.
- **One room of ARKitScenes** (Apple) is included for the 3D view on the project page, in [site/room/](site/room/). It is not under the MIT licence: non-commercial use only, under [Apple's licence](site/room/LICENSE-ARKITSCENES.txt). None of the results use it.
- **The Rerun web viewer** in [site/rerun/](site/rerun/) is under MIT or Apache-2.0.
- **The source code** is under the [MIT licence](LICENSE).

## Use of AI

The author chose the task, set the direction, made or approved many of the main decisions and checked samples of the results by hand. The camera-pose check, the audit of the low scores and the search that led to version 2 started from his questions and requests. Claude Code was used as a coding agent: it wrote and ran the code and the experiments and drafted the texts. Details: [docs/ai_usage.md](docs/ai_usage.md).

## References

To cite this repository, use [CITATION.cff](CITATION.cff). If you use ScanNet++, cite the dataset paper:

```bibtex
@inproceedings{yeshwanthliu2023scannetpp,
  title     = {ScanNet++: A High-Fidelity Dataset of 3D Indoor Scenes},
  author    = {Yeshwanth, Chandan and Liu, Yueh-Cheng and Nie{\ss}ner, Matthias and Dai, Angela},
  booktitle = {Proceedings of the International Conference on Computer Vision ({ICCV})},
  year      = {2023}
}
```

Models: [SAM 3](https://github.com/facebookresearch/sam3), [Grounding DINO](https://github.com/IDEA-Research/GroundingDINO), [SAM 2.1](https://github.com/facebookresearch/sam2), [CLIP](https://github.com/openai/CLIP); in notebook 17 also [CuTR](https://arxiv.org/abs/2412.04458) and Qwen3.8-27B. Related work is discussed in [report §8](docs/report.md#8-positioning-against-the-literature).
