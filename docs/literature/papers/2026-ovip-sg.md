---
title: "OVIP-SG: Open-Vocabulary Instance-Preserving Scene Graphs for Mapping and Retrieval of Small, Fine-Grained Objects"
authors: "Hao et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2608.17633"
url: "https://arxiv.org/html/2608.17633"
code_url: "https://github.com/Agibot-Spatial-Intelligence/OVIP-SG"
read_depth: abstract+skim
relevance: 3
stages: [segmentation, fusion, association, graph]
---

## Summary
OVIP-SG builds an object-level 3D scene graph with open-vocabulary detection, changing ConceptGraphs-style association so that small independent objects are not merged into larger neighbours. It also partitions the scene into functional regions and retrieves small objects, including deciding when an object is absent. Method and experiments were read through an extracted summary of the HTML version, not line by line.

## Method
- Enumerate-to-ground front end: a VLM lists visible object types per frame; a word is kept only if seen in at least 3 frames; boxes from LocateAnything-3B, masks from SAM2.
- Per-detection CLIP (ViT-H-14) features.
- 3D association: symmetric 3D IoU instead of a containment score, plus a label-mismatch penalty; a detection joins an object if its score exceeds a threshold, otherwise a new object is created.
- Area-weighted feature fusion: observations weighted by box area (relative to the image) and closeness of the box centre to the image centre.
- Object node: accumulated points, 3D box, fused CLIP feature, label history (majority label).
- Functional partition (BEV watershed + VLM function types + DBSCAN) and a four-tier retrieval cascade with an explicit absence decision.

## Reported results
Datasets: Replica (six scenes) for mapping, ReplicaCAD and HM3D (simulation) for regions and retrieval, real-robot office/hotel. Mapping: mAcc 51.31 vs ConceptGraphs 45.00; F-mIoU 61.45 vs 56.30; class-agnostic native-instance PQ 0.398 vs 0.338. Ablation (cumulative mAcc gains): enumeration front end +3.99, symmetric IoU +0.43, label penalty +0.93, area-weighted fusion +0.96. Absence test (44 queries): balanced accuracy 0.773.

## What we can take
- [association]/[fusion] Symmetric 3D IoU (instead of containment) plus label-mismatch penalty is a direct recipe for matching a re-detected small object to an existing node while keeping neighbours separate; use it as the geometric term next to CLIP similarity.
- [segmentation] Frame-count filtering (word seen in at least 3 frames) is a cheap guard against hallucinated prompts; usable for our per-scene prompt lists.
- [fusion] Area-weighted CLIP fusion is a simple baseline for node embeddings.
- [graph] Node fields (points, box, fused feature, label history) are a reasonable template for thing nodes.
- Not ours to copy: the VLM-based functional partition is out of scope, but a VLM label check fits the Qwen3-VL stretch stage.

## Limitations / differences from our setting
- Replica (synthetic), not ScanNet++; poses/depth source not specified in the parts read.
- Static offline mapping with no node removal/re-insertion benchmark and no anchor/relation (on/in) assignment.
- Uses large external VLMs (Kimi-k2.6) and LocateAnything, not SAM 3; mAcc gains over ConceptGraphs are about 6 points, and the per-scene table shows area-weighted fusion lowering mAcc on three of six Replica scenes (room2 most, 51.93 to 47.25), and the authors report a room2 regression.
- Preprint, not peer-reviewed as far as confirmed.
