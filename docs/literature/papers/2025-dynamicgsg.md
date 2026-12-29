---
title: "DynamicGSG: Dynamic 3D Gaussian Scene Graphs for Environment Adaptation"
authors: "Ge et al."
year: 2025
venue: "IROS 2025"
arxiv_id: "2502.15309"
url: "https://arxiv.org/html/2502.15309"
code_url: "https://github.com/GeLuzhou/Dynamic-GSG"
read_depth: full
relevance: 3
stages: [association, graph, evaluation]
---

## Summary

A system that builds an open-vocabulary hierarchical scene graph on top of an object-centric Gaussian-splatting map from posed RGB-D, and then updates both the map and the graph locally when objects disappear, move or appear. The graph separates large "asset" furniture from objects placed on it. The dynamic update is tested only in a real lab (80 manual changes over 30 scenes, reported as success rates); the other quantitative tables test segmentation, retrieval and reconstruction. Venue is taken from the arXiv journal_ref field.

## Method

- Per frame: YOLO-World boxes, SAM masks, CLIP feature per mask.
- Association: render all map objects into the current view, then greedily match detections to visible objects by weighted sum of 2D mask IoU and CLIP cosine similarity; a new object is created if the best score is below a threshold. Object CLIP feature is a running average.
- Graph: GPT-4o labels which classes are assets (tables, cabinets, chairs); an object whose centre lies above an asset's spatial range becomes its "ordinary" child (carried-by edge); the rest attach to the room.
- Update: render objects in view, compare to the RGB with SSIM; objects below threshold are removed (an asset removal also removes its children), new detections are inserted with the same rules. Poses come from VIO refined by rendering loss, or ground truth for public datasets.

## Reported results

Replica 3D open-vocabulary segmentation against ConceptGraphs and HOV-SG: mAcc 54.04 and mIoU 31.06 for DynamicGSG against 41.18/26.82 (ConceptGraphs-Detector) and 39.95/27.52 (HOV-SG). Also language-guided retrieval, and novel-view synthesis on two ScanNet++ scenes. Real-world dynamic updates (30 lab scenes, 80 manual changes, success rate counted per change): 27/30 object disappearances, 25/30 relocations, 19/20 new objects, 71/80 (88.8%) in total (Table V). This is a success-rate count, not precision/recall against a ground-truth graph, and it is not run on a public dataset.

## What we can take

- [association] Mask-IoU plus CLIP similarity with a threshold for match-or-create is almost exactly our class + position + CLIP rule, and gives a baseline design and thresholds to tune.
- [graph/relations] The "centre above asset's extent gives on-edge" rule is a cheap geometric baseline for our anchor + on relation, against which a VLM verifier can be compared.
- [evaluation] Remove-then-reinsert as an update scenario mirrors our benchmark, though they report only a per-change success rate from a lab study, not precision/recall or position error on a public dataset; we can fill that gap.
- Their remark that point-cloud overlap merges small objects into large ones supports using 2D-3D association.

## Limitations / differences from our setting

- Robot-oriented, requires GPU-heavy Gaussian optimization and GPT-4o calls.
- Update detection relies on re-observing the same view (SSIM), not a held-out re-insertion benchmark.
- Only a single "on" relation; no "in".
- ScanNet++ used just for view synthesis, not iPhone depth or small objects.
