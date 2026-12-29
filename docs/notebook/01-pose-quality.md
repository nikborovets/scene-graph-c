# COLMAP pose quality per frame, exploratory

- commit: see the commit that adds this file · scripts: `scripts/pose_quality.py`, `scripts/pose_flags.py` · raw: `$SGC_OUTPUTS/pose_quality/`, `.../pose_flags/` on the GPU server (not in git)
- scenes: cc5237fd77 (development), 0d2ee665be and 9071e139d9 (evaluation), acd95847c5 and f9f95681fd (rule-check) · CPU only, about 1–2 min per scene and script · GPU hours: 0
- noticed by the author on the project dashboard (2026-12-14), who asked whether the labels or the pose were wrong; traced to the pose by the visualizer session; reproduced independently by a Sonnet agent and checked by an Opus agent that wrote its own render path and PnP refit.

## Question
On some frames the GT mask rendered from the mesh misses the object in the photo (cc5237fd77, portable speaker `obj_85`, frame 6940), although the annotation on the mesh is right. Why, how often, and what does it mean for the benchmark and the pipeline?

## Hypothesis
Exploratory. Candidate causes: a bug in the viewer, a frame-index offset, lens distortion (D-22), a depth-timing lag, or a wrong COLMAP pose.

## Setup
- Per COLMAP frame: (1) median |iPhone depth − mesh depth| over pixels with both valid and iPhone depth ≤ 4 m, at 256×192 with the depth K (D-20); (2) the best 2D shift between gradient images of the photo and a vertex-colour render of the mesh; (3) a PnP refit of the pose against the vertex-colour render (SIFT matches, 3D points from rendered depth, `solvePnPRansac` with the COLMAP K and distortion), used as pseudo-GT when it has ≥ 20 inliers. A frame is "pose-wrong" if the refit differs from COLMAP by ≥ 3° or ≥ 10 cm; the control frame 1000 differs by 0.7° / 3 cm.
- GT-free flag for inference: disagreement between COLMAP and the raw ARKit poses of `pose_intrinsic_imu.json`, after a local rigid fit over the 120 nearest COLMAP frames (frame left out, worst 30 % trimmed); score = max(rot / 3°, trans / 10 cm).
- Reproduce: `just server-run 0 sh -c "python /repo/scripts/pose_quality.py compute --scenes <scenes> --procs 8"`, then `pose_quality.py refit --scene <s> --procs 8 --depth-over-cm -1`, `pose_quality.py summary --scenes <scenes>`, `pose_flags.py compute`, `pose_flags.py evaluate`.

## Result
**Cause.** On frames 6940 and 7620 the COLMAP pose itself is wrong. It is not the viewer, not a frame offset (RGB and depth both agree best at offset 0), and not distortion (10–14 px at the image edge).

| frame | refit vs COLMAP | median \|iPhone − mesh\| depth, COLMAP → refit |
|---|---|---|
| 1000 (control) | 0.7° / 3 cm | 3.2 → 2.7 cm |
| 6940 | about 8–11° / 27–38 cm (few inliers; three independent estimates) | 6.4 → 1.1–1.4 cm |
| 7620 | 10.5–10.8° / 25–26 cm | 8.9 → 1.0–1.5 cm |

The refit does not use iPhone depth, so the depth agreement after the refit is an independent confirmation. At 6940 the speaker moves about 170–228 px between the COLMAP and the refitted pose, matching what the viewer showed.

**How often.**

| scene | frames | depth median p50 / p90 / max (cm) | frames > 5 cm | PnP usable | pose-wrong |
|---|---|---|---|---|---|
| cc5237fd77 | 583 | 2.4 / 7.4 / 15.3 | 88 | 305 | 47 |
| 0d2ee665be | 418 | 1.8 / 3.7 / 9.5 | 15 | 215 | 2 |
| 9071e139d9 | 544 | 2.6 / 5.1 / 7.1 | 59 | 278 | 1 |
| acd95847c5 | 1029 | 1.3 / 3.0 / 8.9 | 24 | 343 | 1 |
| f9f95681fd | 726 | 1.4 / 2.4 / 7.6 | 8 | 11 | 0 |

The development scene's pose errors sit in three clusters: 6900–7130, 7310–7500 and 7560–7620. The whole-image 2D shift does not detect them: rotation and translation errors cancel for far content, and the shift flags 1 of 47. Depth disagreement does detect them (Spearman 0.3 with the pose error).

**Evaluation-side rule (D-33)**: drop a frame from GT-rendered artefacts if its median depth disagreement exceeds 6 cm. It was set on the development scene, where 42 of 42 verifiable flagged frames are real pose errors and it finds 42 of the 47. The threshold has no margin in-sample: the two refuted frames are at 5.3 and 5.7 cm.

| scene | frames dropped | small-thing observations dropped |
|---|---|---|
| cc5237fd77 | 81 / 583 | 605 / 4243 (14.3 %) |
| 0d2ee665be | 2 / 418 | 3 / 3705 (0.1 %) |
| 9071e139d9 | 19 / 544 | 603 / 8177 (7.4 %) |
| acd95847c5 | 7 / 1029 | 88 / 9925 (0.9 %) |
| f9f95681fd | 3 / 726 | 2 / 2473 (0.1 %) |

Some dropped frames have a good pose but disagreeing depth or mesh. This holds for cc5237fd77 frames 2930–3110, and about half of the 9071e139d9 drops vanish with a ±1-frame depth offset.

**GT-free flag (inference).** On cc5237fd77 the ROC AUC against the PnP-verified errors is 1.0 with window 120 (0.99 with window 60). At score > 1 it flags 61 frames: 46 of the 47 verified errors, 0 refuted, 15 unverified. On the other scenes it flags 27 / 418, 12 / 544, 24 / 1029 (3 refuted) and 30 / 726 frames. These cannot be verified, because PnP finds almost no pose-wrong frames there. `aligned_pose` cannot serve as the check: it equals COLMAP exactly on 17–49 keyframes per scene, so it is anchored to COLMAP.

## Verdict
GT poses are not uniformly good. Errors below ScanNet++'s own 0.3 m filter remain: about 8 % of the development scene's frames are off by roughly 3–11° and 10–40 cm, and small objects suffer first. A 10° error moves a near object by hundreds of pixels, while large furniture still overlaps its mask. The evaluation scenes are much cleaner (0.5 % and 3.5 % of frames dropped). The earlier hint that iPhone depth lags by one frame is not reproduced (V3).

## Decision
D-33:
- **Evaluation:** the 6 cm rule is applied to GT-rendered artefacts.
- **Inference:** the ARKit-disagreement flag; whether flagged frames are excluded is decided on the development scene by the D-6 rule.
- **Depth comparison:** reported on frames kept by the evaluation-side rule and on all frames.
- **Poses:** no re-estimation against the mesh in the main results.

V3, V5 and V6 are updated.
