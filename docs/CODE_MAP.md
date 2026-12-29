# Code map

Back to the [README](../README.md). How to run things is in [REPRODUCE.md](REPRODUCE.md).

## Pipeline steps and their modules

All modules are in `src/scene_graph_c/`. The step numbers are those of the README diagram; some docstrings use an older numbering in square brackets.

| Step | Module | What it does |
|---|---|---|
| Input | `scannetpp.py` | ScanNet++ iPhone loaders: COLMAP intrinsics and camera-to-world poses, lz4 depth frames from `depth.bin`, RGB frames from `rgb.mkv` |
| 1. Segment | `segment.py` | The two segmenters (SAM 3; Grounding DINO + SAM 2.1) and their common `.npz` output |
| 1. Segment | `segdet.py` | Stored masks to depth-resolution masks: score threshold, same-class and cross-class mask suppression, minimum mask size |
| 2. Lift | `lifting.py` | Mask + depth + intrinsics + pose to world points: intrinsics rescaling, nearest-neighbour mask resize, millimetres to metres. The coordinate conventions are at the top of the file |
| 2. Lift | `cleaning.py`, `detections.py` | Depth and mask cleaning; one 3D detection per mask and frame |
| 3. Fuse | `fusion.py` | Merges detections from many frames into objects |
| 3. Fuse | `support.py` | Support ratio of an object: frames where it was detected over frames where it should be visible. Uses poses and depth, no ground truth. Also two optional rules of version 2: bring back small objects seen often, and a largest size |
| 4. Associate | `association.py` | Matches fused objects to the objects still in the graph. Optional rule of version 2: an object that lies on a thing of another class is not inserted |
| 5. Attach | `relation.py` | Chooses the furniture and the relation, *on* or *in* |
| 6. Insert | `insertion.py` | Adds the new nodes and edges to the graph |
| All | `pipeline.py` | Runs all steps on one scene, guards the held-out scenes, writes the self-describing run folder ([format](run_outputs.md)) |
| All | `graph.py` | The shared scene-graph JSON format: validation, load, save, NetworkX conversion |

## Ground truth, scoring and checks

| Module | What it does |
|---|---|
| `classes.py` | Which labels are furniture, structure, fixtures or small things |
| `gt_graph.py` | Ground-truth scene graph from the annotated mesh, with the fixed on/in rule (D-32) |
| `gt_corrections.py` | Applies the corrections of on/in edges in `gt_corrections/<scene>.json` (D-3). They come from visual checks by AI agents |
| `benchmark.py` | Removes objects and scores what comes back (D-3) |
| `oracle.py` | Ground-truth masks used instead of a segmenter |
| `render.py` | Mesh depth and per-pixel ground-truth ids by Open3D ray casting; floor plane and up axis (D-7, D-32) |
| `visibility.py` | In how many frames, and how large, each object is visible |
| `pose_quality.py` | Quality of each camera pose against the mesh; evaluation side only (D-33) |
| `pose_flags.py` | A pose check against ARKit that needs no ground truth (D-33); not used in the frozen settings |
| `synthetic.py` | A floor-and-box scene with exact ray-cast depth, used as ground truth in tests |

## Scripts

Every Python script has a docstring with its usage. "Container" means that it runs in the Docker image.

| Script (`scripts/`) | What it does |
|---|---|
| `scannetpp_download.py`, `scannetpp_verify.py` | Resumable ScanNet++ download that never logs the token, and its completeness check (D-28) |
| `scannetpp_sizes.py` | Measures download and unpacked sizes with HEAD and Range requests; never prints the token |
| `hf_fetch.py` | Fetches model files from Hugging Face with a SHA-256 check, for machines without `huggingface_hub` (D-29) |
| `inspect_scene.py`, `check_projection.py` | Data check of one scene; mesh-to-frame projection check (V3, V8). Container |
| `scene_stats.py` | Counts of furniture and small objects per scene, for choosing scenes and classes (D-2, D-5) |
| `build_gt_graph.py`, `visibility_stats.py`, `pose_quality.py`, `pose_flags.py`, `depth_lag.py` | Ground-truth graphs, visibility, pose quality, pose flags, test for a depth delay. Container |
| `run_segmentation.py` | Runs one segmenter on the frames of a scene; writes masks and a manifest. Container, GPU |
| `seg_pool.sh`, `seg_queue.sh` | Detached, resumable segmentation over several GPUs, or as a queue on one |
| `embed_crops.py`, `embed_nodes.py`, `emb_queue.sh` | CLIP embeddings of detections and of graph objects (notebook 09), and their queue. Container, GPU |
| `run_pipeline.py` | One pipeline run, or a grid of settings; prints the summary table. With `--frozen-config`, the settings come from that file only. Container |
| `select_cells.py` | The declared selection rule (D-6) over the grid files of the three selection scenes |
| `make_analysis_variant.py` | Writes a declared variant of a frozen setting |
| `b3_queue.sh` | CPU stage of the 40-scene set: ground-truth graph and both runs per scene, with a status file |
| `analyse_comparisons.py` | Statistics of notebook 08: depth source, ground-truth masks, breakdowns |
| `analyse_embedding.py`, `analyse_poses.py`, `analyse_extended.py`, `analyse_b3.py` | Statistics of notebooks 09, 10, 11 and 12 |
| `report_facts.py` | Report numbers that no other script writes: best detection scores, losses with ground-truth masks, support ratios |
| `make_report_tables.py`, `make_figures.py` | Tables and figures of the report from `docs/tables/*.json`; no data needed |
| `build_vocabulary_n14.py`, `n14_seg_pool.sh` | Wider list of 24 + 32 classes and its segmentation pool (notebook 14, post hoc) |
| `leave_one_scene_out.py` | Leave-one-scene-out check of the settings (notebook 16, post hoc); `--check` repeats it from the stored table |
| `posthoc/` (notebook 13) | Scripts of the label audit, the causes of misses and the false-positive verdicts (report §4.11) |
| `posthoc/` (notebook 14) | Scripts that merge, score and summarise the wider class list (report §4.13) |
| `posthoc/` (notebook 15) | Scripts of the threshold sweep (report §4.12) |

The `posthoc/` scripts are a record of what was run; [their README](../scripts/posthoc/README.md) lists them. Most need the unpublished run outputs. `tests/test_posthoc.py` covers the two that need only published files.

## Configuration, data files and tests

| Path | Content |
|---|---|
| `configs/vocabulary.json` | The frozen 24 classes and the map from ScanNet++ labels to them (D-2) |
| `configs/vocabulary_n14*.json` | The wider class list of notebook 14; not a frozen configuration |
| `configs/benchmark.json` | Benchmark settings: share removed, seeds, distance thresholds, size groups |
| `configs/frozen/sam3.json`, `gdino_sam2.json` | The two frozen settings behind the main results |
| `configs/frozen/analysis/` | Declared variants: mesh depth, pose filter, ground-truth masks, embedding, ARKit poses, and version 2 of the SAM 3 pipeline (`sam3_v2.json`, `object_rules`, notebook 17). The guard in `pipeline.py` checks them (D-6) |
| `configs/held_out_b3.json` | The 40 scenes of the large held-out set and their order |
| `gt_corrections/` | Corrections of on/in edges for nine scenes |
| `examples/toy_graph.json` | The example graph of the task |
| `tests/` | Unit and property tests; no data needed |
| `docker/` | GPU image (Dockerfile, locked packages), `run.sh` to run a command in it, `smoke_test.py` (D-31) |
| `justfile` | Short commands: `just check`, `just report`, `just server-*` |
| `site/` | One-page project website. `site/build.sh` puts it, with its plots from `docs/figures/`, into `build/site` |
| `.github/workflows/` | `tests.yml`: lint, format check and tests on every push. `pages.yml`: publishes the website, started by hand only |

## Documents

| Path | Content |
|---|---|
| [report.md](report.md) | The report |
| [notebook/](notebook/) | One entry per experiment, listed below |
| [decisions.md](decisions.md) | Numbered decisions with their status, and a log of verified facts |
| [hypotheses.md](hypotheses.md) | Hypotheses written before the runs, with their outcomes |
| [tables/](tables/) | Stored results (JSON) behind the tables and figures. `n13_verdicts.json` (false-positive verdicts) belongs to report §4.11, `n14_vocab.json` to §4.13, `n15_pr.json` to §4.12, `n16_loso.json` to §3 |
| [figures/](figures/) | Plots of the report, and the drawing on the front page |
| [slides/](slides/) | Slides of the talk, in a version without dataset images |
| [run_outputs.md](run_outputs.md) | Format of a run folder |
| [data_budget.md](data_budget.md), [measurements/](measurements/) | How much data and disk the project needs, and the raw measurements |
| [literature/](literature/) | Paper cards, synthesis and search log |
| [ai_usage.md](ai_usage.md) | Where AI assistants were used, and what the runs cost |

| Notebook | Topic |
|---|---|
| [01](notebook/01-pose-quality.md) | Quality of the COLMAP camera poses |
| [02](notebook/02-oracle-masks-v1.md), [03](notebook/03-oracle-masks-v2-fusion.md) | First runs with ground-truth masks; second version of fusion |
| [04](notebook/04-fusion-v3-real-segmenters.md), [05](notebook/05-v4-regrid-anchors-gdino-diagnosis.md) | Third version of fusion, first runs with real segmenters, diagnosis |
| [06](notebook/06-v5-final-operating-points.md) | Final settings, chosen and frozen |
| [07](notebook/07-evaluation-run.md) | The single run on the two evaluation scenes |
| [08](notebook/08-required-comparisons.md) | Depth source, ground-truth masks, breakdowns |
| [09](notebook/09-embedding-association.md) | Visual embedding in association |
| [10](notebook/10-arkit-poses.md) | ARKit poses instead of COLMAP |
| [11](notebook/11-extended-held-out.md), [12](notebook/12-large-held-out.md) | Five and forty more held-out scenes |
| [13](notebook/13-why-scores-are-low.md) | Why the scores are low: label audit and causes of misses (post hoc) |
| [14](notebook/14-wider-vocabulary.md), [15](notebook/15-precision-recall-curve.md) | Wider class list; precision against recall (both post hoc) |
| [16](notebook/16-leave-one-scene-out.md) | Leave-one-scene-out check of the settings (post hoc) |
| [17](notebook/17-class-agnostic-detector.md) | A class-agnostic detector on what SAM 3 misses, then with names from a vision-language model; fuller labels in 35 scenes; version 2 of the SAM 3 pipeline and its test (post hoc) |

## Codes used in the documents

| Code | Meaning |
|---|---|
| `D-1`, `D-2`, … | Numbered decisions in [decisions.md](decisions.md). Often cited: D-2 classes, D-3 benchmark, D-5 choice of scenes, D-6 segmenters and selection rule, D-9 fusion and association, D-31 Docker, D-32 on/in rule, D-33 pose quality |
| `V1`, `V2`, … | Facts checked on the data or in documentation, in the verification log of the same file. `[V]` is verified, `[TBV]` is still to be verified |
| `R-1`, `R-2`, … | Recommendations of the literature review of 13 December, taken up in the decisions |
| `H-1` to `H-4` | Hypotheses in [hypotheses.md](hypotheses.md) |
| Selection scenes, development scenes | The three scenes used for tuning. In early entries "the development scene" is `cc5237fd77` alone, and the other two are the "rule-check scenes". In report §4.12, "development" also includes 20 of the 40 large-set scenes |
| Diagnosis half, confirmation half | The first and last 20 of the 40 large-set scenes (notebooks 13 and 15) |
| B1, B2, B3 | Extra experiments after the main results: ARKit poses, 5 more scenes, 40 more scenes |
| v1 to v5 | Development rounds before the settings were frozen. Fusion has its own versions, v1 to v3 |
| G, G′ | The ground-truth graph, and the same graph after the removal |
| Thing, anchor | A small object; a piece of furniture it can be on or in |
| Unit | One removed object in one of the three random removals |
| Oracle | A run with ground-truth masks instead of a segmenter |
| τ (tau) | The distance within which a new node counts as found: 0.25 m unless stated |
| GDINO | Grounding DINO |
| Executor, coordinator, researcher, tutor, visualizer | Claude Code sessions with different roles ([ai_usage.md](ai_usage.md)); "the author" is the owner of this project |

Commit hashes and `rev…` tags refer to the private development history, which is not part of this repository.
