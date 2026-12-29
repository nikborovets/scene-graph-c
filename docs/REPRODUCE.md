# How to reproduce the results

Back to the [README](../README.md). Codes such as D-6 are explained in the [code map](CODE_MAP.md#codes-used-in-the-documents).

| Level | Needs | What you get |
|---|---|---|
| [1. Tests and toy examples](#1-tests-and-toy-examples) | `uv` (and optionally `just`) | 553 unit tests, lint and type check, toy graph |
| [2. Report tables and figures](#2-report-tables-and-figures) | the same | The marked tables and every figure of the report, from `docs/tables/*.json` |
| [3. Full reproduction](#3-full-reproduction) | ScanNet++ access, model weights, a Linux GPU machine with Docker and an NVIDIA driver for CUDA 12.9 (an A40 was used) | Segmentation, pipeline runs, analysis |

## 1. Tests and toy examples

Requires [uv](https://docs.astral.sh/uv/) 0.13.2 or newer (set in `pyproject.toml`); 0.13.13 and 0.14.0 were tested. [just](https://just.systems) is optional.

```bash
uv sync
just check          # = ruff check, ruff format --check, uv check (ty), pytest
```

Without `just`:

```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv check --ty-version 1.5.0
uv run pytest -q
```

Result on a clean checkout: **553 passed, 10 skipped** in 5 to 8 s. Eight of the skipped tests need `open3d` (`tests/test_pose_quality.py`, `tests/test_render.py`) and two need OpenCV (`tests/test_posthoc.py`); both are in the Docker image (`just server-test`). No test needs the data, weights or a GPU. `tests/test_posthoc.py` recomputes the numbers of the full false-positive adjudication (report §4.11) from the published verdicts, and `tests/test_leave_one_scene_out.py` checks the leave-one-scene-out table against its stored F1 values. The other scripts that compute the report's statistics (`scripts/analyse_*.py`, `report_facts.py`, `make_report_tables.py`) have no unit tests.

Toy and synthetic inputs:

- `examples/toy_graph.json` is the example scene graph of the task. `tests/test_graph.py` loads and validates it. To look at it yourself:

  ```bash
  uv run python -c "from scene_graph_c.graph import load_graph, validate_graph; g = load_graph('examples/toy_graph.json'); validate_graph(g); print(len(g['nodes']), 'nodes')"
  ```

- `src/scene_graph_c/synthetic.py` is a floor-and-box scene with exact ray-cast depth. `tests/test_lifting.py` lifts its masks and compares the points with the known box: `uv run pytest -q tests/test_lifting.py`.
- Other tests build synthetic boxes, depth maps and point clouds: `test_gt_graph.py` (on/in rule and ground-truth graph), `test_fusion.py`, `test_association.py`, `test_benchmark.py` (removal sampler and scorer), `test_pipeline.py`, `test_cleaning.py`.

## 2. Report tables and figures

The tables between `<!-- table:… -->` markers (§4.1–4.10) and all figures of [report.md](report.md) are regenerated from the stored results in `docs/tables/*.json`. The summary table, the tuning and leave-one-scene-out tables of §3, the anchor table of §4.4 and the tables of §4.11 and §4.13 are copied from the notebooks and from other tables; they are not regenerated.

```bash
just report         # tables to docs/tables/tables.md, fills docs/report.md, figures to docs/figures/
```

It runs `scripts/make_report_tables.py` and `scripts/make_figures.py`. The second one needs matplotlib, which `uv run --group figures` installs. The tables come out identical; PNG files can differ in bytes between machines.

Two results can be recomputed from their stored tables:

```bash
uv run python scripts/posthoc/fp_table.py                                        # false positives of report §4.11
uv run python scripts/leave_one_scene_out.py --check docs/tables/n16_loso.json   # leave-one-scene-out check of report §3
```

The slides are built from `docs/slides/slides.html` and the stored results. This needs Google Chrome or Chromium (set `CHROME` to its path if it is not found):

```bash
uv run --with pypdf python docs/slides/build_slides.py
```

## 3. Full reproduction

### 3.1 ScanNet++ data

ScanNet++ is not included, and its terms allow sharing the data only with people who have signed them. This repository contains no ScanNet++ scans, images, depth, meshes, poses, masks or annotation files, and no weights. Derived results are listed in the [README](../README.md#data-and-licences).

1. Apply for access on the [ScanNet++ site](https://scannetpp.mlsg.cit.tum.de/scannetpp/) and accept the [terms of use](https://scannetpp.mlsg.cit.tum.de/scannetpp/static/scannetpp-terms-of-use.pdf). You receive a download token.
2. Keep the token in an environment file **outside the repository** and never commit it (`.gitignore` also blocks `.env*`). Export it as `SCANNETPP_TOKEN` when downloading. The scripts read it from the environment only and never print it.
3. The split is `nvs_sem_val`, 50 scenes. The `required` asset group is about 42 GB to download and 52 GB on disk; sizes are in [data_budget.md](data_budget.md). Scene ids are fixed in code and configs:
   - selection: `cc5237fd77`, `acd95847c5`, `f9f95681fd`;
   - evaluation (held out): `0d2ee665be`, `9071e139d9` (`EVALUATION_SCENES` in `src/scene_graph_c/pipeline.py`);
   - extended held-out set, 5 scenes: `EXTENDED_EVALUATION_SCENES` in the same file;
   - large held-out set, the 40 other scenes: `configs/held_out_b3.json`.
4. Assets used (group `required` of `scripts/scannetpp_download.py`): iPhone `rgb.mkv`, `depth.zip` (depth), `colmap.zip` (COLMAP poses and intrinsics), `pose_intrinsic_imu.zip` (ARKit poses); laser-scan mesh `scans/mesh_aligned_0.05.zip` with `segments.zip` and `segments_anno.zip` (annotations). The groups `useful` and `pointcloud` are not needed.

```bash
export SGC_DATA=$HOME/scannetpp     # outside this repository
export SCANNETPP_TOKEN=...          # from your env file; keep it out of the shell history and logs
mkdir -p "$SGC_DATA"
printf '%s\n' cc5237fd77 acd95847c5 f9f95681fd 0d2ee665be 9071e139d9 > "$SGC_DATA/main5.txt"
python3 scripts/scannetpp_download.py --root "$SGC_DATA" --scenes-file main5.txt --groups required
python3 scripts/scannetpp_verify.py --root "$SGC_DATA" --scenes-file main5.txt --groups required
```

Run this on the GPU machine, or on a machine that shares the folder with it. Downloads are resumable. `--scenes-file` has one scene id per line and is relative to `--root` unless absolute. For the other two sets:

```bash
printf '%s\n' 7b6477cb95 3864514494 5eb31827b7 3db0a1c8f3 27dd4da69e > "$SGC_DATA/extended5.txt"
python3 -c "import json; print('\n'.join(json.load(open('configs/held_out_b3.json'))['order']))" > "$SGC_DATA/large40.txt"
```

### 3.2 Model weights

Weights are not included; each model has its own licence. The code loads them from local folders under `/weights` (inside the container) with `local_files_only=True`; nothing is fetched at run time.

| Model | Folder under `$SGC_WEIGHTS` | Official source | Licence |
|---|---|---|---|
| SAM 3 (`transformers` `Sam3Model`) | `sam3/` | Hugging Face `facebook/sam3` (gated: request access and accept its licence) | SAM License |
| Grounding DINO (Hugging Face port, `AutoModelForZeroShotObjectDetection`) | `grounding-dino-base/` | Hugging Face `IDEA-Research/grounding-dino-base` | Apache-2.0 |
| SAM 2.1 hiera-large (native `sam2` package; config `configs/sam2.1/sam2.1_hiera_l.yaml`) | `sam2.1/sam2.1_hiera_large.pt` | [Meta SAM 2.1 release](https://github.com/facebookresearch/sam2), checkpoint `sam2.1_hiera_large.pt` | Apache-2.0 |
| CLIP ViT-L/14 (only for the embedding experiment, notebook 09) | `clip-vit-large-patch14/` | Hugging Face `openai/clip-vit-large-patch14` | MIT (OpenAI repository) |

Fetch with `hf download <repo> --local-dir $SGC_WEIGHTS/<folder> --include "*.safetensors" "*.json" "*.txt"` (SAM 3 also needs its tokenizer and processor files), or use `scripts/hf_fetch.py` (checks SHA-256) where `huggingface_hub` is not available. The folder names are in the code (`src/scene_graph_c/segment.py`, `docker/smoke_test.py`, `scripts/embed_*.py`); the Hugging Face ids are recorded in [data_budget.md](data_budget.md), which states that the files used were byte-identical to the official ones. `just server-smoke` checks that all four load.

### 3.3 Paths and settings

The scripts and the `justfile` read these variables from the environment. The defaults are placeholders.

| Variable | Meaning | Where it is read |
|---|---|---|
| `SGC_DATA` | ScanNet++ download root; scenes are in `$SGC_DATA/data/<scene>` (mounted read-only as `/data`) | `docker/run.sh` (default `~/scannetpp`) |
| `SGC_WEIGHTS` | Folder with the four weight folders above (mounted as `/weights`) | `docker/run.sh` (default `~/model_weights`) |
| `SGC_OUTPUTS` | Outputs: segmentation, ground-truth graphs, runs (mounted as `/outputs`) | `docker/run.sh` and `scripts/*.sh` (default `~/scene-graph-c-outputs`; `OUTPUTS` also works in `docker/run.sh`) |
| `SGC_IMAGE` | Docker image name | `docker/run.sh` (also `IMAGE`) and `justfile` (default `scene-graph-c:dev`) |
| `SGC_SERVER` | SSH host of the GPU machine, used only by the `just server-*` recipes | `justfile` (**must be set**; without it the recipes stop with a message) |
| `SGC_SERVER_REPO` | Folder of the synced repository copy on that host; it must be a folder of its own | `justfile` (default `scene-graph-c`, relative to the login folder) |
| `SGC_BUILD_PROXY` | Optional HTTP proxy passed to `docker build` | `justfile` (empty: none) |

The steps below call a shell function `run` that runs a command in the image. Define it in one of two ways.

On the GPU machine itself, from a checkout:

```bash
run() { docker/run.sh 0 "$@"; }
```

From another machine (the code is synced over SSH first):

```bash
run() { just server-run 0 "$@"; }
```

- `0` is the GPU number.
- `just server-sync` copies the working tree to `$SGC_SERVER_REPO` with rsync and writes a `REVISION` file that the run manifests record. It runs before every `just server-run` and deletes files on the host that are not in the checkout, so keep data, weights and outputs outside `$SGC_SERVER_REPO`.
- `just server-run` passes `SGC_DATA`, `SGC_WEIGHTS`, `SGC_OUTPUTS` and `SGC_IMAGE` to the GPU machine when they are set on yours. They are absolute paths, and an image name, on the GPU machine.
- `just` also accepts the values on the command line: `just server=gpu-host server_repo=/home/me/scene-graph-c image=scene-graph-c:dev server-image`.
- `docker/run.sh` contains the GPU-sharing rule of the machine we used: GPU `0` always; `1`, `2` or `0,2` only if the card is idle; GPU 3 only with a dated exception (`SGC_GPU3_DAY`). Adapt the `case "$gpus"` block to your machine.
- The container runs with `--network none`.

### 3.4 Docker image

```bash
docker build -t scene-graph-c:dev docker/
```

`just server-image` builds the same image on the remote host. If `SGC_BUILD_PROXY` is set, it is passed as the `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy` and `https_proxy` build arguments. By hand: `docker build --network host --build-arg HTTPS_PROXY=http://host:port ... -t scene-graph-c:dev docker/`.

The image pins Python 3.12, uv 0.13.13, torch 2.13 (CUDA 12.9 wheels), transformers 5.27.1 and SAM 2 at commit `2b90b9f5ce...` (build argument `SAM2_COMMIT`). It is about 10 GB.

### 3.5 Main results, step by step

Only step 3 and the smoke test of step 1 need the GPU; all other steps run on the CPU. The commands assume `bash` and the `run` function from 3.3.

```bash
SEL="cc5237fd77 acd95847c5 f9f95681fd"      # selection scenes
EVA="0d2ee665be 9071e139d9"                 # evaluation scenes
```

**Step 1. Image and smoke test** (GPU, imports, weights, one depth frame): build the image, then `run python docker/smoke_test.py` (or `just server-smoke`).

**Step 2. Inputs per scene** (minutes per scene; mesh ray casting):

```bash
run python scripts/build_gt_graph.py $SEL $EVA
run python scripts/visibility_stats.py compute --scenes $SEL $EVA --save-ids
run python scripts/pose_quality.py compute --scenes $SEL $EVA
```

**Step 3. Segmentation** (GPU). Masks are stored for every COLMAP frame and both models. Runs are resumable and take up to about 0.9 GPU-hours per scene and model (7.25 GPU-hours for 10 scenes and both models). The two models name their score thresholds differently, and both must be 0.05: `--score-threshold` is ignored for Grounding DINO, whose default is 0.1. `--overlays 0` writes no preview images, which kept the evaluation scenes blind.

```bash
for s in $SEL $EVA; do
  run python scripts/run_segmentation.py --config sam3 --scene $s --all-frames --resume --overlays 0 --score-threshold 0.05
  run python scripts/run_segmentation.py --config gdino_sam2 --scene $s --all-frames --resume --overlays 0 --box-threshold 0.05 --text-threshold 0.05
done
```

`scripts/seg_pool.sh` does the same as a detached pool over several GPUs.

**Step 4. Pipeline with the frozen settings** (minutes per scene). No other config flag is accepted next to `--frozen-config`. Held-out scenes also need `--evaluation-run`.

```bash
for m in sam3 gdino_sam2; do
  for s in $SEL; do run python scripts/run_pipeline.py --scene $s --frozen-config configs/frozen/$m.json; done
  for s in $EVA; do run python scripts/run_pipeline.py --scene $s --frozen-config configs/frozen/$m.json --evaluation-run; done
done
```

Each run writes `outputs/runs/<scene>_<segmenter>_<depth>_<config hash>/` with a manifest (code revision, full config and its hash, vocabulary sha1, the frozen file's sha1, input paths and sizes), a summary and one folder per removal seed. The format is described in [run_outputs.md](run_outputs.md).

The two files in `configs/frozen/` end with a `note` that says "candidate, not frozen". It is left over from the selection stage. Their `frozen` field is the valid one. The note was not edited because the run manifests and the evaluation guard record the sha1 of these files.

**Step 5. Analysis variants** (notebook 08: depth source, frame filter, ground-truth masks). They run the same way from `configs/frozen/analysis/`, into a separate output root that links the shared inputs:

```bash
O=${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}       # on the GPU machine
mkdir -p $O/a8/o
for d in gt_graphs pose_quality seg visibility; do ln -sfn ../../$d $O/a8/o/$d; done
```

```bash
for v in sam3_mesh sam3_poserule sam3_mesh_poserule gdino_sam2_mesh gdino_sam2_poserule gdino_sam2_mesh_poserule oracle_sam3dn oracle_gdinodn; do
  for s in $SEL; do run python scripts/run_pipeline.py --outputs /outputs/a8/o --scene $s --frozen-config configs/frozen/analysis/$v.json; done
  for s in $EVA; do run python scripts/run_pipeline.py --outputs /outputs/a8/o --scene $s --frozen-config configs/frozen/analysis/$v.json --evaluation-run; done
done
```

**Step 6. Statistics, then tables and figures.** The JSON files go to `docs/tables/`; the report is then rebuilt as in section 2.

```bash
run python scripts/analyse_comparisons.py --runs /outputs/runs /outputs/a8/o/runs --out /outputs/a8/comparisons.json
run python scripts/report_facts.py --out /outputs/report_facts.json
cp $O/a8/comparisons.json $O/report_facts.json docs/tables/      # copy from the GPU machine if it is another one
just report
```

### 3.6 Further experiments

The declared runs and statistics of each experiment are in its notebook. Every output root (`a9` to `a12`) needs links to the shared inputs, as in step 5 but one level up (`ln -sfn ../$d $O/a9/$d`) and also `emb` and `emb_nodes` for `a9`.

**Visual embedding (notebook 09).** `scripts/embed_crops.py --config <model> --scene <scene> --resume` and `scripts/embed_nodes.py --scene <scene>` compute the CLIP embeddings (GPU). Then, for both models:

```bash
run python scripts/run_pipeline.py --outputs /outputs/a9 --scene cc5237fd77 --grid-base configs/frozen/sam3.json --grid '{"embedding.weight": [0, 1], "embedding.min_cos": [-1, 0.6, 0.7, 0.8, 0.85, 0.9]}' --grid-name e1_sam3     # each selection scene
run python scripts/run_pipeline.py --outputs /outputs/a9 --scene 9071e139d9 --frozen-config configs/frozen/analysis/sam3_emb.json --evaluation-run     # each evaluation scene
run python scripts/analyse_embedding.py --grids /outputs/a9/runs --runs /outputs/runs /outputs/a8/o/runs /outputs/a9/runs --e2-hash sam3 3297d592 --e2-hash gdino_sam2 f97007e4 --out /outputs/a9/embedding.json
```

**ARKit poses (notebook 10).** Run `configs/frozen/analysis/{sam3,gdino_sam2}_arkit.json` on the five scenes with `--outputs /outputs/a10`, then:

```bash
run python scripts/pose_flags.py compute --scenes $SEL $EVA
run python scripts/pose_quality.py compute --scenes $SEL $EVA --pose-source arkit_aligned
run python scripts/analyse_poses.py --runs /outputs/runs /outputs/a8/o/runs --arkit-runs /outputs/a10/runs --out /outputs/a10/poses.json
```

`pose_flags` is needed only here: all frozen settings use every frame. The count of 47 frames with a verified wrong pose on `cc5237fd77` also needs `scripts/pose_quality.py refit --scene cc5237fd77`.

**Extended held-out set (notebook 11).** Steps 2 to 4 on the five scenes, with `--outputs /outputs/a11 --evaluation-run`, then:

```bash
run python scripts/analyse_extended.py --runs /outputs/runs /outputs/a11/runs --out /outputs/a11/extended.json
```

**Large held-out set (notebook 12).** `scripts/b3_queue.sh` runs the CPU steps for the 40 scenes in the fixed order. It waits for the "done" markers that `scripts/seg_pool.sh` writes, so segment with that script. Then:

```bash
run python scripts/analyse_b3.py --runs /outputs/a12/runs --state /outputs/a12/state --cutoff "2026-12-15 09:00" --out /outputs/a12/b3.json
```

`--cutoff` is the declared cut-off of the original run (Moscow time): scenes that finished later are not counted. For a new run, give a time after your queue has finished.

**Post hoc analyses (notebooks 13 to 15; report §4.11 to §4.13).** The scripts are in `scripts/posthoc/`; its [README](../scripts/posthoc/README.md) lists them in order, with their inputs. They are kept as a record of what was run, not as a tested, step-by-step path. Their results are in `docs/tables/`: the false-positive verdicts without images (`n13_verdicts.json`), the sweep (`n15_pr.json`) and the wider vocabulary (`n14_vocab.json`). The label-audit verdicts, run folders, masks and rendered crops are not published. The vocabulary builder and the segmentation pool of notebook 14 are included (`scripts/build_vocabulary_n14.py`, `scripts/n14_seg_pool.sh`).

**Leave-one-scene-out check (notebook 16; report §3).** `scripts/leave_one_scene_out.py --outputs <outputs root> --out <file>` reads the grid files of the last tuning round, which are not published. `--check` repeats the result from the stored table (section 2).

**Version 2 of the SAM 3 pipeline (notebook 17).** Run `configs/frozen/analysis/sam3_v2.json` like the variants of step 5, with an output root of its own (held-out scenes need `--evaluation-run`). This gives the output of version 2, scored on the original ScanNet++ labels with removal seeds 0–2. The change from 0.222 to 0.298 cannot be recomputed from this repository: it needs the labels made by AI agents and seeds 0–99, and those labels, the scripts of notebook 17 and its results per scene are not included.

### 3.7 Queue scripts and original paths

`scripts/b3_queue.sh`, `emb_queue.sh`, `seg_pool.sh` and `seg_queue.sh` take their output folder from `$SGC_OUTPUTS` (default `~/scene-graph-c-outputs`). `n14_seg_pool.sh` does too. They run on the GPU machine, usually in `tmux`; the usage line is at the top of each file. The notebooks, [data_budget.md](data_budget.md) and [decisions.md](decisions.md) describe the original environment, with server names, user names and folders replaced by placeholders.
