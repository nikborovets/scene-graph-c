---
title: "ARKitScenes: A Diverse Real-World Dataset For 3D Indoor Scene Understanding Using Mobile RGB-D Data"
authors: "Baruch et al."
year: 2021
venue: "NeurIPS 2021 Datasets and Benchmarks"
arxiv_id: "2111.08897"
url: "https://arxiv.org/html/2111.08897"
code_url: "https://github.com/apple/ARKitScenes"
read_depth: abstract+skim
relevance: 2
stages: [lifting, evaluation]
---

## Summary
ARKitScenes is a large indoor RGB-D dataset captured with an iPad Pro LiDAR, ARKit poses, and high-resolution laser-scanner ground truth depth for a subset. It also has 3D oriented boxes for 17 furniture categories. It is the closest public analogue of our iPhone LiDAR input.

## Method
- Device data: wide and ultra-wide RGB, LiDAR depth 256x192, ARKit poses; Faro laser scans registered to frames give 1920x1440 GT depth for a subset (2,257 scans over 841 venues).
- Reported scale: about 5,000 sequences (5,047-5,048 depending on the paper's table or text) from 1,661 venues, collected in London, Newcastle and Warsaw.
- Tasks: 3D object detection (VoteNet, H3DNet, MLCVNet) and colour-guided depth upsampling (x2, x4, x8).

## Reported results
Detection results are mAP per model in whole-scene and single-frame settings; learned upsampling beats classical methods. The paper states that detectors do better on large objects (refrigerator, bathtub) and struggle on small ones (stove, dishwasher, TV/monitor); overall whole-scene mAP is 0.358 / 0.383 / 0.419 for VoteNet / H3DNet / MLCVNet. Learned upsampling methods (MSG, MSPF) beat classical ones (bilinear, JBU, FGI) on L1 and RMSE.

## What we can take
- Same depth resolution (256x192) and the same style of ARKit pose, so it motivates our iPhone-vs-mesh depth comparison and the ARKit-pose "harder case" [lifting, evaluation].
- Evidence that small objects are hard for detection on mobile RGB-D [evaluation].
- A source of extra test data if ScanNet++ is not enough.

## Limitations / differences from our setting
- Only 17 furniture-level categories; no small-object annotations.
- GT depth has holes where the scanner was occluded and exists only for a subset of scans; capture was done in three European cities.
- Camera poses are ARKit on-device tracking estimates (not COLMAP-refined as in ScanNet++); the laser scans are registered to frames to produce the GT depth.
