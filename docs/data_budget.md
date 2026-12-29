# ScanNet++ download and disk budget

Written 2026-12-13, before any bulk download. Answers: how much ScanNet++ data Subproject C needs, how that scales from 3 scenes to the whole split, how much disk the pipeline needs on top, and whether it fits on the GPU server. The decision it supports is D-28 in `decisions.md`.

In this page `$SGC_DATA` is the dataset folder on the server and `$SGC_WEIGHTS` the model-weights folder. The server is shared, so details of it that do not concern this project are left out.

All sizes are decimal (1 GB = 10⁹ B). `df -h` and `du -h` print binary units, so their numbers are about 7 % smaller for the same bytes.

Every figure carries one of these tags:
- **[M]** measured on the real ScanNet++ files;
- **[D]** stated in official documentation or code;
- **[E]** estimated, with the basis given.

## How it was measured

- **Download sizes [M].** An HTTP HEAD request on every asset URL of all 50 `nvs_sem_val` scenes gives the `Content-Length`. The same was done for the required assets of 20 `nvs_sem_train` scenes (every 43rd line of the split file). URLs and remote paths follow the official download script, which fetches the assets it unzips as `<path>.zip`.
- **Unpacked sizes [M].** For every zipped asset of the 50 val scenes, two HTTP Range requests read the zip's central directory. It lists each member's unpacked size, so the archives were not downloaded.
- **Per-frame sizes [M], scene `7b6477cb95` only.**
  - RGB: 118 frames were decoded from three slices of `rgb.mkv` (start, 60 s and 102 s) and saved as JPEG with the toolkit's ffmpeg setting `-q:v 1`. Only those slices and the MP4 index were fetched, about 20 MB.
  - Depth: 60 frames were decoded from the first 5 MB of `depth.zip` and saved as 16-bit PNG, as the toolkit does.
  - Frame count: from one full `pose_intrinsic_imu.json` (2.6 MB download).
- **Frame counts of the other scenes [E].** Estimated as the unpacked size of `pose_intrinsic_imu.json` divided by 2,388 B per frame. That ratio was calibrated on `7b6477cb95`: 17.2 MB for 7,207 frames.
- **Model weights [M].** Hugging Face tree API and HEAD requests on the release files (a research subagent, re-checked by a second one).
- **Tools and raw data.** The script is `scripts/scannetpp_sizes.py`; per-scene numbers are in `measurements/scannetpp_sizes_nvs_sem_val.csv`.

In total about 2,300 HEAD/Range requests were sent and about 25 MB downloaded (split lists, one scene's pose files, slices of one video and one depth archive). Nothing was written to the server.

## 1. Per-scene size by asset

The 50 `nvs_sem_val` scenes, all [M]. "Unpacked" is the size on disk after the zip is extracted. Values are given as mean (median, max).

| Asset (file on disk) | Download, MB: mean (median, max) | Unpacked, MB: mean (max) | Needed? |
|---|---|---|---|
| `iphone/rgb.mkv`: RGB video, H.264 1920×1440, 60 fps | 363 (328, 1,012) | same, not zipped | **required** |
| `iphone/depth.bin`: LiDAR depth, 256×192, all frames | 422 (410, 1,224) | 551 (1,601) | **required** |
| `iphone/pose_intrinsic_imu.json`: ARKit poses, K, timestamps | 3.1 (2.9, 9.1) | 21 (62) | **required** |
| `iphone/colmap/`: GT poses, about every 10th frame | 4.9 (3.8, 16) | 11 (35) | **required** |
| `scans/mesh_aligned_0.05.ply`: mesh, used to render depth | 33 (26, 105) | 63 (199) | **required** |
| `scans/segments.json`: mesh over-segmentation | 3.3 (2.6, 10.5) | 13 (42) | **required** |
| `scans/segments_anno.json`: instance labels on segments | 3.3 (2.7, 10.3) | 12 (38) | **required** |
| `scans/mesh_aligned_0.05_semantic.ply`: labelled mesh | 30 (24, 95) | 69 (218) | useful (visual GT check) |
| `iphone/rgb_mask.mkv`: anonymisation mask video | 0.5 (0.02, 11) | 1.3 (12) | useful (ignore blurred pixels) |
| `iphone/exif.json`, `iphone/nerfstudio/transforms.json` | 0.4 | 7.7 | optional, tiny |
| **Required + useful, per scene** | **865 (817, 2,376)** | **1,111 (2,990)** | |
| `scans/pc_aligned.ply`: 1 mm laser point cloud | 615 (486, 1,725) | | not needed |
| DSLR resized images | 215 (129, 1,206) | | not needed |
| DSLR original images (33 MP) | 6,418 (3,648, 31,700) | | not needed |
| Panocam depth | 125 (108, 383) | | not needed |

Notes:
- Mesh-rendered depth needs no extra download. The toolkit's `common/render.py` renders it from the mesh plus `iphone/colmap/` [D].
- The 20 sampled train scenes average 0.98 GB per scene for required + useful (median 0.81), against 0.87 for val [M]. The val averages are therefore a fair basis for scaling.
- Frame counts [E]: mean 8,700 ARKit frames per scene (median 8,300, min 3,400, max 26,000). The 60 fps × 120.1 s = 7,207 frames of `7b6477cb95` are [M]. The changelog figure of 10 M iPhone frames in v2 (about 9,900 per scene) is [D].
- COLMAP keeps about 4 % of the frames: 284 of 7,207 in `7b6477cb95`, all with frame numbers that are multiples of 10 [M].

## 2. Download totals for three scopes

| Scope | Scenes | Download | On disk after unzip | Basis |
|---|---|---|---|---|
| Planned (D-5) | 3 from `nvs_sem_val` | **≈ 2.5 GB** (up to 7 GB if the 3 largest) | 3.3 GB (up to 7.3) | [M]: 3 × median; largest 3 |
| Wider | 10 from `nvs_sem_val` | **≈ 8.7 GB** | 11 GB (up to 19) | [M]: 10 × mean; largest 10 |
| Whole split | all 50 of `nvs_sem_val` | **43.2 GB** | **55.5 GB** | [M]: sum over the 50 scenes |
| For scale only | train + val, 906 scenes | ≈ 0.9 TB | ≈ 1.1 TB | [E]: val sum + 856 × train-sample mean |
| For scale only | default asset set, all 1,006 scenes | ≈ 1.5 TB | | [D]: download script warning and docs |

Two extra quantities:
- **Required assets only** (no semantic mesh or mask video), whole val split: 41.7 GB download, 51.6 GB on disk [M].
- **Annotations alone** (`segments.json` + `segments_anno.json`) for all 50 val scenes: 0.33 GB download [M]. This is enough to choose scenes by label statistics.

The official script deletes each zip after extracting it, so the extra space needed during a download is at most one archive, about 1.2 GB.

## 3. Disk needed beyond the download

### Per scene

These are estimates [E] built from measured per-frame sizes [M]:
- RGB JPEG at the toolkit setting: mean 193 KB per frame (85–250 KB, 118 frames). A frame of plain wall is small; a cluttered desk is large.
- iPhone depth as 16-bit PNG: 27 KB per frame (60 frames).
- Full-resolution rendered depth as 16-bit PNG: about 0.57 MB per frame. This is a proxy: iPhone depth upsampled bilinearly to 1920×1440. Real renders have sharper edges, so the true size may be up to about 2× larger.

| Item | Lean pipeline (≈ 300 frames per scene, D-8) | With every frame extracted |
|---|---|---|
| RGB JPEG frames | 0.06 GB | 1.7 GB (0.8–2.2; about 5 GB for a 26k-frame scene) |
| iPhone depth PNG | 0.24 GB: the toolkit decodes all frames (own decoder for the subset: 0.01 GB) | 0.24 GB |
| Rendered depth (toolkit, COLMAP frames, 1920×1440) + its `render_rgb` | 0.2 + 0.07 GB; at 256×192 only 0.01 GB | same |
| Masks, 2 segmentation configurations, compressed or RLE | ≤ 0.1 GB | ≤ 0.3 GB |
| CLIP crop embeddings (768-d fp16) | ≈ 0.03 GB | ≈ 0.1 GB |
| Lifted point sets, graphs, Rerun recordings, overlays | 0.1–0.3 GB | 0.3 GB |
| **Per scene** | **≈ 0.8 GB** | **≈ 2.5 GB** (up to ≈ 6 GB) |

### Fixed costs, independent of the number of scenes

**All weights live in `$SGC_WEIGHTS`** (the author, 2026-12-13). Existing weights are reused, and new ones go there too (D-29). Inventory of the models in the plan, checked read-only on 2026-12-13; sizes are [M].

| Model (D-6, D-9) | On the server before this project | Still to download |
|---|---|---|
| SAM 3 | Yes, complete, byte-identical to `facebook/sam3` | nothing |
| SAM 2.1 hiera-large | Yes, native format only (898,083,611 B, byte-identical to the release). Works with the `sam2` package | nothing, if the `sam2` package is used; 0.90 GB of safetensors + config for the `transformers` port |
| Grounding DINO | Original checkpoint only, which needs the original repository (compiled ops) | HF port, which D-6 names: `grounding-dino-base` 0.93 GB or `grounding-dino-tiny` 0.69 GB (safetensors + configs) |
| CLIP (crop embedding) | No | `clip-vit-large-patch14` 1.71 GB, or `clip-vit-base-patch16` 0.60 GB (safetensors) |
| **Total still to download** | | **≈ 2.6 GB** (≈ 1.5 GB with CLIP B/16 and GDINO tiny), down from ≈ 7 GB |

**Status 2026-12-13 (D-29):** nothing is left to download. Grounding DINO base (`$SGC_WEIGHTS/grounding-dino-base/`) and CLIP ViT-L/14 (`$SGC_WEIGHTS/clip-vit-large-patch14/`) are downloaded with SHA-256 checked. SAM 2.1 is moved to `$SGC_WEIGHTS/sam2.1/`.

How to fetch new weights:

```bash
hf download IDEA-Research/grounding-dino-base --local-dir "$SGC_WEIGHTS/grounding-dino-base" --include "*.safetensors" "*.json" "*.txt"
```

- Use one folder per model, as for `sam3/`.
- Set `HF_HOME=$SGC_WEIGHTS/.hf_home`, so that any `from_pretrained` cache also lands there.
- Never use a plain `snapshot_download`: several of these repositories carry duplicate `.bin`, safetensors, flax and TF copies, about 26 GB in total.

| Other fixed item | Size | Tag |
|---|---|---|
| Docker image on the server (D-31), standalone: torch 2.13 + CUDA 12.9 wheels, transformers, open3d, rerun-sdk, sam2 (built 2026-12-13) | **10.2 GB** | [M] |
| **Fixed budget with headroom: new weights (done, 2.6 GB) + image** | **≈ 15 GB** (about 11 GB of it the image) | [E] |

### Totals

All rows are [E], built from the [M] rows above.

| Scope | Raw data on disk | Derived: lean / every frame | Fixed | **Total: lean / every frame** |
|---|---|---|---|---|
| 3 scenes | 3.3 GB (up to 7.3) | 2.4 / 7.5 GB | 15 GB | **≈ 21 / 26 GB** (worst case about 35) |
| 10 scenes | 11 GB (up to 19) | 8 / 25 GB | 15 GB | **≈ 34 / 51 GB** (worst case about 60) |
| All 50 val scenes (approved, D-28; +≈ 35 GB for the laser point clouds) | 56 GB | 40 / 125 GB | 15 GB | **≈ 110 / 195 GB** |
| Train + val (906), for scale | 1.1 TB | 0.7 / 2.3 TB | 15 GB | ≈ 1.9 / 3.4 TB |

## 4. Free disk and existing data on the server

The dataset volume had about 790 GiB free on 2026-12-13, enough for the ≈ 90 GB. A read-only check found no ScanNet++ scene data already on the server, so everything had to be downloaded.

## 5. Decision (2026-12-13)

The author approved more than this page recommended (D-28):
- **Scenes:** all 50 `nvs_sem_val` scenes, not 3 + 2.
- **Assets:** the required + useful assets **plus the laser point clouds** (`pc_aligned.ply`).
- **Size:** about 74 GB to download (43.2 + 30.8 GB, measured) and about 90 GB on disk.
- **Result (2026-12-13 23:24 MSK):** all 50 scenes complete, 0 failures; `scannetpp_verify.py` checked every file against the measured sizes: **91.1 GB on disk** [M]. The token appears in no log file.
- **Location:** `$SGC_DATA`.
- **Weights:** Grounding DINO base and CLIP ViT-L/14 were downloaded into `$SGC_WEIGHTS`, and SAM 2.1 was moved there (D-29).

The recommendation below is kept as written.

## 5a. Recommendation as proposed before the decision

1. **Stage A, 0.33 GB.** Download `segments.json` + `segments_anno.json` for all 50 val scenes. Choose the three scenes (D-5) from instance counts of anchors and small objects. `metadata/scene_types.json` already narrows the candidates: 10 offices, 4 kitchens, 6 apartments, 3 living rooms, 3 bedrooms among the val scenes.
2. **Stage B, about 4–6 GB.** Download the required + useful assets for the 3 chosen scenes plus 2 stretch scenes.
3. **Reserve about 40 GB on a fast disk for data and outputs.** That covers 10 scenes on the lean pipeline. Weights stay in `$SGC_WEIGHTS`, where about 2.6 GB still has to be added.
4. **Keep the pipeline lean.**
   - Extract only the frames that are used (COLMAP frames or every N-th).
   - Decode depth for all frames; it is cheap.
   - Render depth only for the COLMAP frames.
   - Skip DSLR, laser point clouds and panocam data.
5. **Go wider later if needed.** The whole val split costs 43 GB to download and fits easily. It is the natural step if the three-scene results need more support.
6. **Download with a small script in this repo, not the unmodified official script.** The official script prints the token in three places:
   - the token itself whenever it is not the placeholder, which includes when it comes from the environment;
   - URLs in verbose mode;
   - URLs in its HTTP error messages.

   It also waits for an interactive `y/n` answer.

Stages A and B together stay below the 10 GB limit, but no bulk download starts until the author has seen this page and said go.
