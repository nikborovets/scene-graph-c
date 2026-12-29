---
title: "Open3DIS: Open-Vocabulary 3D Instance Segmentation with 2D Mask Guidance"
authors: "Nguyen et al."
year: 2023
venue: "CVPR 2024"
arxiv_id: "2312.10671"
url: "https://arxiv.org/html/2312.10671"
code_url: "https://github.com/VinAIResearch/Open3DIS"
read_depth: full
relevance: 3
stages: [lifting, fusion]
---

## Summary
Open3DIS builds open-vocabulary 3D instance proposals from two sources: a pretrained class-agnostic 3D network, and a new 2D-guided module that lifts SAM masks from many frames onto superpoints and merges them. The 2D branch is the part that recovers small and rare objects which the 3D network misses (the paper's example is a tissue box). CLIP features are then aggregated per point to classify each instance.

## Method
- Input: reconstructed point cloud, RGB-D sequence with known camera matrices. Point cloud is over-segmented into superpoints.
- Per frame, Grounding DINO + SAM give 2D masks. A superpoint joins a mask's region if its projected IoU with the mask exceeds a threshold and its 3D-backbone feature is similar to superpoints already in the region.
- Regions from different frames are merged hierarchically with agglomerative clustering. The match test is the AND of feature cosine similarity and 3D IoU.
- 2D-derived proposals are combined with ISBNet 3D proposals.
- Pointwise CLIP feature aggregation (multi-scale, multi-view) classifies instances.

## Reported results
- Datasets: ScanNet200, S3DIS, Replica. ScanNet++ appears only as a class-agnostic proposal-quality check in the appendix.
- Proposal recall on ScanNet200 (read in the paper): 2D-only proposals reach higher recall than 3D-only on the tail classes (34.7 vs 12.1), and combining both gives 73.3 overall recall.
- ScanNet200 open-vocabulary AP with 2D+3D proposals: 23.7. 2D-only (no 3D network) is lower, 18.2.
- ScanNet++ class-agnostic, 2D-only branch, 100 frames per scene: AP 18.5; all frames: AP 20.7 (appendix table).

## What we can take
- Lifting and fusion: the recipe "mask per frame, back-project with depth and pose, merge across views using overlap plus feature similarity" is the template for our [lifting] and [fusion] stages, with DBSCAN/superpoint filtering as the cleaning step.
- Evidence that the 2D branch is what recovers small objects, which supports our choice of 2D text-prompted segmentation (SAM 3, or Grounding DINO + SAM 2.1) over any 3D proposal network.
- The paper already pairs Grounding DINO with SAM, i.e. our baseline segmentation option, and reports frame subsampling studies (fewer frames degrade AP), useful for choosing our frame stride.
- The match rule (similarity AND IoU) is a simple template for the match step of our [association] stage.

## Limitations / differences from our setting
- Offline: needs the full scene point cloud and a superpoint pre-segmentation; our harder case is single-image updates with ARKit poses.
- The 3D branch needs a network trained on ScanNet200; we would use only the 2D branch.
- Evaluated on large ScanNet-style objects; no scene graph, no anchor or relation reasoning.
- ScanNet++ results are class-agnostic and use mesh-based superpoints, not iPhone depth.
