---
title: "TRACKGRAPH: Online Open-Vocabulary 3D Scene Graphs via Image-Space Tracking"
authors: "Peder Borge Hellesylt et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2609.31005"
url: "https://arxiv.org/html/2609.31005"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [fusion, association, graph]
---

## Summary
TrackGraph keeps mask identity in the 2D image stream (tracking) and only afterwards fuses tracked masks into a class-agnostic 3D segment layer of a hierarchical scene graph. This avoids segmenting every frame and associating each detection with 3D segments, which cuts compute and memory for online robot use.

## Method
- Sparse keyframes (every 24 frames): FastSAM masks plus CLIP features. Between keyframes, DINOv3 feature-based label propagation carries mask identity forward.
- Propagated and new masks are matched at keyframes by IoU and feature similarity.
- Tracks are fused into a TSDF, then mesh vertices are grouped into segments; association thresholds use vertex overlap and DINOv3 similarity.
- Long-term re-identification of revisited objects through a k-d tree over segment centroids.
- Built on the Hydra scene-graph system; each segment stores a gallery of CLIP embeddings for text retrieval.

## Reported results
Evaluated on Replica, ScanNet++ and HM3D (OpenLex3D scenes) for open-vocabulary segmentation and retrieval, plus quadruped and drone tests. The paper reports competitive open-vocabulary segmentation against the baselines (highest synonym frequency on Replica, 0.50 per the abstract; second to HOV-SG on ScanNet++), and about 1.7x faster, 3.3x less GPU memory than ViT-H OVI-MAP on the same A100 (abstract-level figures). Object-retrieval results (OpenLex3D, percentages) trail OVI-MAP variants on most metrics; on ScanNet++ TrackGraph (ViT-H) gets AP 2.21, AP50 5.55, AP25 17.15, i.e. retrieval AP is low in absolute terms.

## What we can take
- Alternative for [fusion]: associate masks in image space (tracking) before lifting, instead of merging 3D point clouds. With ScanNet++ video frames this could be a cheap pre-merge step.
- Per-object gallery of multi-view CLIP embeddings is a reasonable representation for [association] matching.
- Evidence that ScanNet++ is a valid benchmark for open-vocabulary mapping.

## Limitations / differences from our setting
- Class-agnostic segments from FastSAM tuned for whole-scene mapping; small objects are not the focus and retrieval AP is low.
- Designed for online robot operation; we process offline posed iPhone frames and need per-object insertion into a given graph.
- No anchor/relation reasoning; no code found; read depth was abstract plus skim, so details of ablations were not verified.
