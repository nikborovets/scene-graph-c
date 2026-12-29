---
title: "DualMap: Online Open-Vocabulary Semantic Mapping for Natural Language Navigation in Dynamic Changing Scenes"
authors: "Jiang et al."
year: 2025
venue: "IEEE Robotics and Automation Letters, vol. 10, no. 12, pp. 12612-12619, 2025 (per the arXiv journal reference)"
arxiv_id: "2506.01950"
url: "https://arxiv.org/abs/2506.01950"
code_url: "https://github.com/Eku127/DualMap"
read_depth: full
relevance: 3
stages: [fusion, association, graph]
---

## Summary
DualMap is an online open-vocabulary mapping system for robots that must follow language queries in scenes where objects move. It builds a concrete object map from an RGB-D stream and derives an abstract map of static anchors (beds, desks) with volatile objects attached to them by an "on" relation. New observations are matched to existing objects by CLIP similarity and 3D overlap. The full text was read (HTML version), including method, tables and limitations.

## Method
- Hybrid 2D frontend: YOLO-World (class list from an LLM) plus MobileSAM masks, supplemented by non-overlapping FastSAM segments. Each observation holds a back-projected point cloud (depth + intrinsics + given pose), a CLIP feature mixing image and text parts, a class id and a timestamp.
- Association: a similarity matrix combining CLIP cosine similarity and 3D point-cloud overlap. The best match above a threshold updates the object; otherwise a new object is made.
- Cheap per-object checks replace costly 3D inter-object merging: a stability check (enough observations, majority class at least two thirds) and split detection when different class ids co-occur on one object.
- Abstraction: CLIP similarity to anchor and volatile category lists classifies anchors. A volatile object is "on" an anchor if its XY footprint overlaps the anchor's supporting plane (found from the Z-histogram) and its bottom lies within a height threshold of it.

## Reported results
Datasets: Replica, ScanNet, HM3D and real robot scenes. Metrics: mIoU, F-mIoU, mAcc, an Object Density Ratio (predicted/GT object count), time per frame, and navigation success rate. Numbers read in the paper: ODR of 0.97 on Replica; mIoU +2.8% over HOV-SG and +10.3% over ConceptGraphs on Replica; peak memory down over 96% and time per frame down 99.3% versus HOV-SG on Replica. HM3D static navigation success is 70.5%, versus 61.5% for ConceptGraphs and 52.6% for HOV-SG. Dynamic cross-anchor success is 60.3%. The ablation shows that removing weighted text+image features and removing FastSAM hurt most.

## What we can take
- [association][fusion] The matching score (CLIP cosine + 3D overlap, threshold, size-weighted feature update) is almost exactly our "class + 3D position + CLIP" rule. We can copy it as the baseline and ablate the terms.
- [relations] The "on" test (supporting plane from the Z-histogram, XY footprint overlap, height gap) is a ready recipe for assigning a thing to a table/desk/shelf anchor. We can compare it with our own rule and a VLM check.
- [cleaning] The stability check (min observations, majority class) is a cheap filter for noisy lifted detections.
- [evaluation] The Object Density Ratio is a simple over/under-segmentation diagnostic worth reporting next to precision/recall.
- [graph] The anchor-versus-volatile split mirrors our place/room/anchor/thing hierarchy.

## Limitations / differences from our setting
- Navigation focus. Its dynamic experiments move objects between anchors, but there is no remove-and-reinsert benchmark with centroid error.
- Uses YOLO-World and FastSAM, tuned for speed on room-scale objects, not SAM 3 or small objects. Relations cover only "on", not "in".
- Assumes given poses and clean-ish RGB-D (Replica, simulated HM3D). Our iPhone LiDAR depth (256x192) is noisier and lower resolution.
- Anchors are only a flat abstract map. It is not a full hierarchical scene graph with rooms.
