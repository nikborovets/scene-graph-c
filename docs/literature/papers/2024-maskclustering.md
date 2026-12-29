---
title: "MaskClustering: View Consensus based Mask Graph Clustering for Open-Vocabulary 3D Instance Segmentation"
authors: "Yan et al."
year: 2024
venue: "CVPR 2024"
arxiv_id: "2401.07745"
url: "https://arxiv.org/html/2401.07745"
code_url: "https://github.com/PKU-EPIC/MaskClustering"
read_depth: full
relevance: 3
stages: [fusion, association]
---

## Summary
MaskClustering fuses per-frame 2D masks into 3D instances without any training. It builds a global graph whose nodes are 2D masks and whose edges reflect a "view consensus rate": two masks belong together if, among the frames that see both, most contain another single mask covering both. Iterative clustering of this graph gives the instances. The authors say it segments small objects on counters and shelves well (venue confirmed by the project page and the official repository description).

## Method
- Inputs: posed RGB-D frames, scene point cloud, class-agnostic per-frame masks (CropFormer). Each mask is back-projected with depth and matched to the scene points.
- View consensus rate = supporters / observers over frames in which both masks are visible. Edges where the rate is at least 0.9.
- Under-segmented masks (one mask spanning several instances in other views) are detected and removed.
- Clustering is iterative: pairs with many observers merge first, then rates are recomputed for merged nodes.
- Each cluster's point cloud is the union of its masks; its CLIP feature is aggregated from the member masks. DBSCAN post-processing splits disconnected clusters.

## Reported results
- Datasets: ScanNet++ (validation), ScanNet200, Matterport3D; all zero-shot except ScanNet200 baselines.
- ScanNet++ class-agnostic AP 27.9 (OVIR-3D 19.4); semantic AP 7.8 (OVIR-3D 3.6), in the paper's Table 1. Protocol note: this is ScanNet++ with its full label set (the paper cites 1554 classes), not the 100-class subset used by Any3DIS and OpenTrack3D, so it is not directly comparable with their 11.9-20.6.
- ScanNet200 class-agnostic AP 19.2, semantic AP 12.0.
- Ablation: under-segment filtering plus iterative clustering lifts ScanNet200 semantic AP from 10.0 to 12.0.

## What we can take
- [fusion]: a principled way to decide whether detections from different views are the same object, using multi-view agreement rather than adjacent-frame overlap. A simplified version (count frames in which both detections fall inside the same larger mask or the same 3D region) could be our cross-view merge.
- [association]: the same "same-instance" test can be reused when matching a new detection to an existing node of the scene graph.
- Its own qualitative examples include items on counters and boxes on shelves, i.e. the object-on-anchor situation we target; the authors note such small objects are often labeled as part of their container in GT, which warns us about GT quality.
- The DBSCAN post-processing step matches our [cleaning] plan.

## Limitations / differences from our setting
- Offline and global: needs all frames and the scene point cloud; naive view-consensus computation is O(N^2 T) in the number of masks N and frames T (the authors speed it up, but it remains a whole-scene method); not directly usable for single-image updates.
- The authors state it assumes near-perfect 2D segmentation and 2D-3D correspondence, and yields only object-level masks.
- Evaluated with AP over whole-scene instance segmentation, not small-object precision/recall with 3D distance; no anchors or relations.
