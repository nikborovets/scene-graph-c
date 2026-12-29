---
title: "The Bare Necessities: Designing Simple, Effective Open-Vocabulary Scene Graphs"
authors: "Kassab et al."
year: 2024
venue: "arXiv preprint"
arxiv_id: "2412.01539"
url: "https://arxiv.org/html/2412.01539"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [graph, fusion, association]
---

## Summary
The paper reexamines the design choices of ConceptGraphs-style open-vocabulary scene graphs. It finds that image pre-processing (cropping, SAM masking) gives little gain at triple the cost, and that averaging CLIP features across views hurts. It proposes a cheaper pipeline with matching accuracy and about three times less computation.

## Method
- General framework: 3D instance segmentation, view selection, image pre-processing, CLIP feature extraction, multi-view fusion.
- Study 1: crop scales and SAM2 masks; Study 2: averaging versus other fusion; Study 3: entropy-based view and feature selection.
- Ground-truth segments are used, so segmentation quality and graph edges are not studied.

## Reported results
Datasets: ten ScanNet++ scenes and Replica scenes, with a 1687-label prompt list. Metrics are mIoU, F-mIoU, mAcc, FPS and VRAM. The paper reports FPS of 0.51 and 5 GB VRAM for its method, versus 0.16 / 8 GB for ConceptGraphs, on Replica. Absolute accuracies are low.

## What we can take
- Per-view CLIP embeddings are viewpoint-sensitive, so for our fused objects keep several view embeddings or choose the best view instead of a plain mean [fusion, association].
- Skip heavy crop multi-scale preprocessing; use one moderate crop to save compute [segmentation].
- Their ScanNet++ setup is a reference for CLIP matching on this dataset [association].

## Limitations / differences from our setting
- Studies the classification of objects, not insertion into an existing hierarchical graph.
- Uses GT poses and accumulated clouds; small number of scenes.
- Entropy selection depends strongly on the chosen prompt list.
- I only skimmed the paper; code URL not confirmed.
