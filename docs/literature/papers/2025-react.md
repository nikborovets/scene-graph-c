---
title: "REACT: Real-time Efficient Attribute Clustering and Transfer for Updatable 3D Scene Graph"
authors: "Phuoc Nguyen et al."
year: 2025
venue: "IROS 2025"
arxiv_id: "2503.03412"
url: "https://arxiv.org/html/2503.03412"
code_url: "https://github.com/aalto-intelligent-robotics/REACT"
read_depth: abstract+skim
relevance: 3
stages: [association, graph]
---

## Summary
REACT updates an existing 3D scene graph when a robot revisits a semi-static scene, by re-localising object nodes instead of rebuilding the graph. Object instances are compared with a learned visual embedding, grouped into clusters of similar-looking instances, and then matched across sessions with a distance-minimising assignment. Each object is classified as matched (moved), absent (removed) or new (added).

## Method
- Embedding network: EfficientNet backbone trained with a triplet loss on object crops (trained during the first visit of each scene).
- Attribute clustering: visually similar instances share a cluster (class, images, mean embedding).
- Instance matching: clusters matched by embedding distance, then instances associated by linear sum assignment minimising object travel distance.
- Online mode: embedding library is updated as the graph grows.
- Built on top of an existing 3DSG construction pipeline; its errors (split, merged or missed objects) propagate.

## Reported results
Datasets: a simulated "Flat" scene and three real scenes recorded with a mobile manipulator robot. Reported F1 of 1.0 for matched/new/absent sets on all four scenes, a lower total travel distance than a greedy baseline on two scenes, and instance-matching F1 0.98 versus 0.59 for SuperGlue at about 87 FPS (0.97 precision, 0.98 recall). These were taken from the paper text; the ground truth for the real scenes is recorded from the authors' own scene graph.

## What we can take
- Template for [association]: combine class, 3D position and a visual embedding, and solve the assignment globally (Hungarian/linear sum assignment) rather than greedily.
- Their three-way outcome (matched, absent, new) maps directly onto our re-insertion evaluation: a re-inserted GT node should match its removed counterpart.
- Cheap per-mask embedding (about 11 ms) is compatible with a CLIP-based variant for us.
- Open-source code to read for the matching logic.

## Limitations / differences from our setting
- Needs training an embedding per scene on the first visit; our plan uses off-the-shelf CLIP.
- Evaluation scenes are one simulated flat and three department-building scenes (coffee room, study halls) with large objects only (chairs, tables, couches; cups and plates were excluded as too small); for the real scenes the ground truth is recorded from the authors' own scene graph, so F1 = 1.0 is easy.
- Assumes rigid changes only; failures come from the upstream segmentation/depth noise, which is exactly our small-object problem.
- Not ScanNet++, and no anchor/relation modelling.
