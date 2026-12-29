---
title: "ScanNet++: A High-Fidelity Dataset of 3D Indoor Scenes"
authors: "Chandan Yeshwanth et al."
year: 2023
venue: "ICCV 2023"
arxiv_id: "2308.11417"
url: "https://arxiv.org/html/2308.11417"
code_url: "https://github.com/scannetpp/scannetpp"
read_depth: full
relevance: 3
stages: [evaluation, lifting]
---

## Summary
ScanNet++ is a dataset of 460 indoor scenes, each captured with a Faro laser scanner, a 33-megapixel DSLR camera and an iPhone 13 Pro RGB-D stream, all registered into one coordinate system. Scenes carry open-vocabulary instance and semantic annotations on the laser-scan mesh, with multiple labels allowed per segment. It introduces benchmarks for novel view synthesis and 3D semantic understanding.

## Method
- Laser scans: roughly 4 scans for a medium room, about 40M points per scan.
- iPhone: RGB at 1920x1440 and LiDAR depth at 256x192, recorded at 60 FPS in default auto exposure, white balance and focus; about two minutes per medium room.
- Registration: DSLR and iPhone images are registered to the laser scan with COLMAP, using rendered pseudo-images from the scan, then refined with dense photometric alignment; iPhone frames with large depth disagreement against rendered scan depth are filtered out.
- Annotation: free-text instance labels on a mesh over-segmentation (over 1000 unique labels, about 1 hour per scene), with multi-label support for occlusion and part-whole ambiguity.
- Split: 360 train, 50 validation, 50 test scenes; test labels hidden.

## Reported results
Dataset statistics: 460 scenes, 280,000 DSLR images, over 3.7M iPhone RGB-D frames. Baselines for 3D semantic segmentation (mIoU: PointNet 0.07, PointNet++ 0.15, MinkowskiNet 0.28, KPConv 0.30) and 3D instance segmentation on 75 classes (AP50: PointGroup 0.148, HAIS 0.167, SoftGroup 0.237). The authors note that these supervised closed-set baselines do poorly on small objects and on ambiguous cases such as a whiteboard on a wall (said of the baselines, not of open-vocabulary methods). Novel view synthesis baselines are also reported; I did not read them in detail.

## What we can take
- Evaluation stage: this is our data source. The GT scene graph can be derived from the instance annotations; "thing" nodes to remove and re-insert come from the open-vocabulary labels. The mesh gives rendered depth for the iPhone-vs-mesh depth comparison.
- Lifting: the paper confirms the sensor specification (RGB 1920x1440, depth 256x192, 60 FPS) and that poses come from COLMAP aligned to the scan, so we can treat them as GT poses.
- Cleaning: the paper itself says iPhone LiDAR depth is noisy and low resolution compared with the scanner, which motivates depth filtering and mesh-rendered depth as an alternative.
- Harder case: the iPhone auto-exposure setting is a useful reminder that images will have exposure and focus variation.

## Limitations / differences from our setting
- No scene graph, anchors or on/in relations are provided; we must construct them.
- Labels live on the laser-scan mesh, not per-frame 2D masks, so 2D masks must be obtained by projection or by models.
- Registration of iPhone frames is imperfect; unreliable frames were filtered, and the poses are COLMAP-derived, not ARKit.
- Capture is static scenes only, so "living" updates must be simulated by removing nodes.
- The test-set annotations are hidden; we should use train/validation scenes.
