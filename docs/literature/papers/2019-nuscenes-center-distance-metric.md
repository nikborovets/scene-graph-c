---
title: "nuScenes: A multimodal dataset for autonomous driving"
authors: "Holger Caesar et al."
year: 2019
venue: "CVPR 2020"
arxiv_id: "1903.11027"
url: "https://arxiv.org/pdf/1903.11027"
code_url: "https://github.com/nutonomy/nuscenes-devkit"
read_depth: abstract+skim
relevance: 3
stages: [evaluation]
---

## Summary
nuScenes is a large driving dataset with 1000 annotated scenes, camera, radar and lidar. For us its main value is the evaluation protocol: detections are matched to ground truth by 2D center distance rather than IoU, so that small or poorly localized objects are not scored zero, and true-positive error terms are reported next to average precision.

## Method
- Matching by center distance on the ground plane, to decouple detection from object size and orientation; AP is averaged over matching thresholds of 0.5, 1, 2 and 4 m and over classes.
- Operating points with recall or precision under 10% are dropped before computing AP.
- True-positive metrics (translation, scale, orientation, velocity, attribute errors) computed at a 2 m center distance, and a composite nuScenes Detection Score combining mAP and the TP errors.
- Ablation of the matching rule: with IoU matching, pedestrians and bicycles get near-zero AP and methods cannot be ranked; center distance fixes that.

## Reported results
Dataset: 1000 scenes of 20 s, 23 classes, 3D boxes, 10 detection classes. The paper argues, with baseline detectors (PointPillars, MonoDIS), that center-distance matching is more appropriate for ranking image-based against lidar methods. We read the metric section and the matching discussion, not the full dataset analysis.

## What we can take
- [evaluation] Direct precedent for our "precision/recall by class + 3D distance" and "centroid error" metrics: match re-inserted things to removed ground-truth things by class and center distance, then report mean translation error over matched pairs.
- Average over several thresholds rather than one; for indoor small objects scale them down (for example 5, 10, 25, 50 cm); these values are our own suggestion, not from the paper.
- Drop low-recall operating points or report them separately; keep TP errors separate from the composite score.
- Cite it to justify that IoU is a poor criterion for small objects with noisy depth.

## Limitations / differences from our setting
- Outdoor driving, large objects (cars, pedestrians), ground-plane 2D distance; we need 3D distance and indoor scale.
- AP assumes confidence-scored detections; our insertions may need a different ranking score (or a plain precision/recall at fixed thresholds).
- The dataset itself is not used in this project; only its evaluation protocol is.
