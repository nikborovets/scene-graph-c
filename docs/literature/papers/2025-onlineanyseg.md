---
title: "OnlineAnySeg: Online Zero-Shot 3D Segmentation by Visual Foundation Model Guided 2D Mask Merging"
authors: "Yijie Tang et al."
year: 2025
venue: "CVPR 2025"
arxiv_id: "2503.01309"
url: "https://arxiv.org/html/2503.01309"
code_url: "https://github.com/yjtang249/OnlineAnySeg"
read_depth: full
relevance: 2
stages: [lifting, fusion, association]
---

## Summary
OnlineAnySeg turns per-frame 2D instance masks from a vision foundation model into consistent 3D instances while a posed RGB-D stream is still arriving. Its key trick is a voxel-hashing scene volume whose voxels also store the IDs of the masks that hit them, so spatial overlap between a new mask and all earlier masks is a cheap hash lookup. Masks are then merged with a zero-shot similarity rule, with no training on 3D data.

## Method
- Each keyframe is segmented by CropFormer (entity masks), back-projected with depth and pose, and its hit voxels are written into a VoxelHashing volume (TSDF plus a list of mask IDs per voxel).
- A mask bank stores, per mask, its voxel set, a CLIP feature (multi-scale crops of the bbox), a geometric FCGF feature pooled from the current reconstruction, a weight (count of merged masks) and pairwise overlap ratios.
- Merge rule: overall similarity (overlap, semantic, geometric) above a threshold, or enough "supporter" masks from third views (adapted from MaskClustering).
- Merging only edits a small ID-mapping table; the hash table stays append-only, which keeps updates cheap.
- Keyframes every 10 frames (20 for slow-motion data), merging every 5 keyframes, post-processing as in OVIR-3D.

## Reported results
Evaluated on ScanNet200 and SceneNN against online and offline baselines (EmbodiedSAM, OVIR-3D, MaskClustering, SAM3D). Table 1 (full sequences): the method reaches AP 18.6 / AP50 36.1 / AP25 53.5 on ScanNet200 and runs at 15 FPS on an RTX 4090 (the paper says up from 10 FPS for the prior online method). Offline zero-shot MaskClustering gets AP 19.7, so the result is comparable to offline methods. Among online zero-shot methods it is clearly ahead of SAM3D (raw output AP 9.6). EmbodiedSAM, an online method trained on ScanNet200 and not zero-shot, has a higher AP (28.8). I did not read the ablation numbers in detail.

## What we can take
- Fusion stage: the overlap + CLIP similarity + view-consensus merge rule is a ready template for merging detections of the same small object across frames, using our GT poses and iPhone depth.
- Association stage: the "query existing instances by 3D overlap, otherwise create a new one" pattern is the same logic as matching a new detection to an existing thing node by class, 3D position and CLIP embedding.
- Lifting: back-projection into a hashed voxel grid is a lightweight alternative to keeping raw point clouds per detection; per-voxel mask IDs make later cleaning and centroid computation easy.
- Keyframe selection (every 10th frame) is a reasonable compute-saving default for 60 FPS iPhone streams.

## Limitations / differences from our setting
- Segments with CropFormer (entity-level masks), not text-prompted small-object masks; the scene-level benchmarks (ScanNet200, SceneNN) emphasise furniture-size instances.
- Needs a TSDF reconstruction running alongside; we do not fuse a full scene, only object points.
- Authors report weakness under under-segmentation and heavy occlusion, and poor scaling to floor-level scenes.
- No scene graph, anchors or relations; it ends at instance segmentation.
