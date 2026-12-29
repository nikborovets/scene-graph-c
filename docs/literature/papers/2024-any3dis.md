---
title: "Any3DIS: Class-Agnostic 3D Instance Segmentation by 2D Mask Tracking"
authors: "Nguyen et al."
year: 2024
venue: "CVPR 2025"
arxiv_id: "2411.16183"
url: "https://arxiv.org/html/2411.16183"
code_url: ""
read_depth: full
relevance: 3
stages: [segmentation, lifting, fusion]
---

## Summary
Any3DIS replaces the "segment every frame, then merge" step of Open3DIS with video-style tracking: SAM 2 is prompted with the projected points of a 3D superpoint in its best view and tracks the mask through the RGB-D sequence. Each track is lifted to 3D, and a dynamic-programming step picks which views to trust. This reduces redundant, over-segmented proposals. Venue taken from the project page, which links the CVPR 2025 open-access paper. Only an unofficial implementation is linked there, so no official code URL is given.

## Method
- Input: point cloud with superpoints (normal-based graph cut), RGB-D frames, intrinsics and extrinsics.
- Farthest point sampling picks seed superpoints. For each, a pivot view is chosen (most projected points, scaled by neighbour visibility).
- Three projected points prompt SAM 2 in the pivot view; the mask is tracked forward and backward. Extra point prompts re-seed the track when the object reappears (SAM 2 memory is 7 frames).
- Track lifted to 3D by taking superpoints whose projection IoU with any track mask exceeds 0.5; occlusion depth threshold 0.1.
- Mask optimization chooses the superpoint set by cumulative overlap over views (NP-hard in general, solved with dynamic programming).
- Open-vocabulary variant reuses Open3DIS CLIP pointwise features; an open-ended variant uses an MLLM-based tagger.

## Reported results
- Datasets: ScanNet200 and ScanNet++ (validation, 1554 classes class-agnostic, 100-class subset for open-vocabulary).
- ScanNet++ class-agnostic AP 22.2 vs Open3DIS 17.9 with the same SAM 2-L segmenter (20.7 with SAM-HQ), Table 1 of the paper.
- ScanNet++ open-vocabulary (100 classes) AP 12.9 vs 11.9 for Open3DIS.
- Ablation on ScanNet++: tracking and mask optimization each help; baseline AP 17.0, full 22.2.

## What we can take
- [segmentation] and [lifting]: confirmation that SAM 2 tracking can be driven by projected 3D points and works on ScanNet++ RGB-D; useful for our Grounding DINO + SAM 2.1 variant when we have a frame sequence.
- [fusion]: tracking gives cross-view identity for free, so a track can replace pairwise merging for a single sequence. The pivot-view heuristic (most visible, with visible neighbours) is a cheap way to pick the best view per object for CLIP embeddings or depth sampling.
- The default depth occlusion tolerance and frame stride (every 10th view) are reasonable starting values.

## Limitations / differences from our setting
- Class-agnostic and scene-level AP; not small-object specific, no text prompts in the core method.
- Needs the reconstructed point cloud and superpoints (mesh-based), and a continuous video; our single-image update case has no tracks.
- SAM 2 forgets objects beyond a 7-frame window, so reappearance needs extra prompts.
- No code from the authors; only an unofficial reimplementation exists.
