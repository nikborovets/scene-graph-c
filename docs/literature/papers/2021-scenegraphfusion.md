---
title: "SceneGraphFusion: Incremental 3D Scene Graph Prediction from RGB-D Sequences"
authors: "Wu et al."
year: 2021
venue: "CVPR 2021"
arxiv_id: "2103.14898"
url: "https://arxiv.org/html/2103.14898"
code_url: "https://github.com/ShunChengWu/SceneGraphFusion"
read_depth: full
relevance: 3
stages: [graph, fusion, relations]
---

## Summary
SceneGraphFusion builds a semantic 3D scene graph incrementally from a posed RGB-D stream. Geometric segments are produced online, a GNN with a new feature-wise attention predicts node classes and predicates on the recently changed part of the graph, and predictions are fused over time. It is an early example of exactly the "insert new observations into an existing graph" loop we need, though with learned closed-set semantics.

## Method
- Input: RGB-D frames with poses; incremental geometric segmentation on a dense reconstruction yields segments with centroid, spread, bounding box.
- Neighbor graph: segments whose bounding boxes are closer than a threshold (0.5 m) are linked.
- Only segments whose size changed by more than 10% or that were not updated for 60 frames are re-fed to the GNN, and cached features are reused.
- Feature-wise attention (FAT) makes aggregation robust to missing neighbours.
- Temporal fusion: a running weighted average of class and predicate probabilities per node and edge (weight cap 100). Segments of the same object are linked with a "same part" edge.

## Reported results
Evaluated on 3RScan/3DSSG for relationship, object and predicate recall (with ground-truth instances and with geometric segments, full-scene vs incremental), and panoptic segmentation on ScanNet; runtime around 35 Hz is stated in the abstract. The tables show incremental prediction close to full-scene prediction and a gain from fusion; I do not copy individual numbers.

## What we can take
- [fusion] The running-average fusion of per-view predictions is a simple template for merging class/relation votes of the same object across views.
- [graph] Update only the changed neighbourhood instead of recomputing the whole graph: relevant for a re-insertion benchmark.
- [relations] Support-style predicates (standing on, attached to) predicted from geometry of node pairs; bounding-box proximity as candidate-edge rule.

## Limitations / differences from our setting
- Closed-set classes (20 NYU classes in the incremental experiment, 160 in the full one), trained on 3RScan; no open vocabulary or CLIP.
- Segments are geometric, not semantic masks, so small objects are poorly handled.
- No match-to-existing-node step by embedding and no insertion benchmark with removed nodes.
