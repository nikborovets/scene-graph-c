---
title: "AutoInst: Automatic Instance-Based Segmentation of LiDAR 3D Scans"
authors: "Perauer et al."
year: 2024
venue: "IROS 2024 (per the arXiv comment 'to be published in IROS 2024'; proceedings page not checked)"
arxiv_id: "2403.16318"
url: "https://arxiv.org/abs/2403.16318"
code_url: "https://github.com/artonson/autoinst"
read_depth: abstract
relevance: 1
stages: [cleaning, fusion]
---

## Summary
AutoInst predicts 3D instance segmentation of outdoor LiDAR scans without ground-truth labels. It first makes pseudo-instances by graph cuts on a proxy graph of 3D points, then trains a point-based network by self-training to refine them. Chunk-wise processing and a merging step scale it to scene level. Only the abstract was read.

## Method
- A weighted proxy graph connects 3D points with edges that combine image-based and point-based self-supervised features, and graph cuts isolate pseudo-instances.
- A state-of-the-art point-based architecture is trained on these noisy pseudo-labels (self-training).
- Local point chunks are processed separately, then merged into scene-level instances.

## Reported results
Evaluated on SemanticKITTI. The abstract claims 13.3% higher AP and 9.1% higher F1 than the best baseline. Only the abstract was read, so these are quoted as claimed.

## What we can take
- [cleaning][fusion] The idea of grouping 3D points with a graph that mixes geometric and 2D self-supervised appearance features. This is a possible alternative to plain DBSCAN when cleaning a lifted mask.
- Chunk-then-merge is a pattern for combining per-view object fragments, though our fusion will be simpler (class + 3D distance + CLIP).

## Limitations / differences from our setting
- Outdoor, sparse LiDAR (SemanticKITTI), not indoor RGB-D.
- Evaluated on outdoor street scenes (SemanticKITTI), not on small tabletop items.
- Needs training and is offline. It is not run in this project; the relation is conceptual.
