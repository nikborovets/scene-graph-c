---
title: "RIO: 3D Object Instance Re-Localization in Changing Indoor Environments"
authors: "Wald et al."
year: 2019
venue: "ICCV 2019"
arxiv_id: "1908.06109"
url: "https://arxiv.org/html/1908.06109"
code_url: ""
read_depth: full
relevance: 3
stages: [evaluation, association]
---

## Summary

Introduces the task of re-localizing object instances (6DoF pose) between two RGB-D scans of the same room taken at different times, and releases 3RScan, the standard real-world dataset of rescanned, changing indoor scenes. Objects are moved, added or removed between scans, and instance labels are kept consistent across scans of one environment. A multi-scale 3D correspondence network on TSDF patches plus RANSAC and SVD alignment is proposed as the baseline. Venue (ICCV 2019, oral) is taken from the arXiv comment field.

## Method

- 3RScan: 1482 RGB-D scans of 478 environments (abstract), recorded with a Tango phone app; includes textured meshes, camera poses, per-scan dense instance labels with IDs stable across rescans, and per-object 6DoF transforms with symmetry flags.
- Changes are mostly rigid (moved, removed or added objects), plus non-rigid ones (curtains, blankets) and lighting changes.
- Re-localization method: two-scale TSDF patches around keypoints, triplet network producing a 512-d feature, pre-trained on static patches and fine-tuned on patches around moved objects; then kNN matching, RANSAC, SVD rigid fit.
- Labels were propagated from the reference scan to rescans and corrected manually (propagation errors appear where objects moved).

## Reported results

Evaluated on 3RScan only. Keypoint matching (Table 3): the multi-scale network fine-tuned on dynamic patches gives F1 94.37 at 95% recall, versus 85.58 with static-only training. The abstract reports 30.58% accuracy on the instance re-localization benchmark, above hand-crafted FPFH/SHOT and a 3DMatch baseline. The paper notes that classical features work reasonably for distinctive objects such as sofas and beds.

## What we can take

- [evaluation] 3RScan is the natural public dataset to sanity-check our "remove thing nodes, re-insert them" benchmark logic on real changed scenes, and its change annotation scheme (per-instance IDs stable across scans) is a model for our GT-graph bookkeeping.
- [association] Defines the problem of matching an object seen in a source scan to its counterpart in a later scan, which is what our match-to-existing-node step does; we do it with class + 3D position + CLIP instead of 3D geometric features.
- Symmetry-aware success criteria and translation/rotation thresholds are a reference for choosing our 3D distance threshold.

## Limitations / differences from our setting

- Tango sensor and offline rescans, not ScanNet++ iPhone RGB-D with COLMAP poses.
- Objects are mostly furniture-scale and rigid; small items on surfaces are not the focus.
- Geometry-only re-localization with ground-truth segments given; no 2D open-vocabulary detection, no scene graph, no anchor/relation reasoning.
- The hidden test set server is reported as no longer maintained by the later Living Scenes paper, so use the train/val splits.
