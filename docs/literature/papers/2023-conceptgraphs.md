---
title: "ConceptGraphs: Open-Vocabulary 3D Scene Graphs for Perception and Planning"
authors: "Gu et al."
year: 2023
venue: "ICRA 2024"
arxiv_id: "2309.16650"
url: "https://arxiv.org/html/2309.16650"
code_url: "https://github.com/concept-graphs/concept-graphs"
read_depth: full
relevance: 3
stages: [segmentation, lifting, cleaning, fusion, relations, association, graph]
---

## Summary
ConceptGraphs builds an open-vocabulary object-centric 3D scene graph from posed RGB-D frames by lifting class-agnostic 2D masks with CLIP features, associating them across views, captioning each object with a vision-language model and inferring edges with an LLM. It covers almost every stage of our pipeline and is the most direct baseline to compare against or reuse.

## Method
- Per frame: SAM masks (a variant uses RAM tags + Grounding DINO boxes), CLIP/DINO descriptor per mask, back-projection with depth, DBSCAN denoising, transform to the map frame.
- Association: for each new detection, geometric similarity (fraction of points with a nearest neighbour in the object cloud within 2.5 cm) plus semantic similarity (normalized CLIP cosine); greedy match, new node if the sum is below a threshold (1.1).
- Fusion: running mean of the CLIP feature, point-cloud union and downsampling.
- Captions: an LVLM describes the best 10 views, an LLM summarizes; edges: bounding-box IoU graph pruned by minimum spanning tree, then an LLM labels pairs ("a on b", "b in a").
- Object-based localization and map update are demonstrated qualitatively in simulation.

## Reported results
Replica is the main dataset (plus a lab scan). Scene-graph quality was judged by crowd workers (node caption precision roughly 0.6-0.7 on average, edge precision roughly 0.9, a few duplicates per scene); open-vocabulary 3D segmentation on Replica is compared to ConceptFusion; object retrieval with CLIP vs LLM is reported per query type. I read these tables; numbers here are approximate and not for citing without checking the paper.

## What we can take
- [lifting][cleaning] Mask -> depth back-projection -> DBSCAN is the reference recipe; reuse thresholds as starting values.
- [fusion][association] The geo + CLIP similarity with greedy matching is precisely our "class + 3D position + CLIP" association; adapt it to match a new detection to a removed-and-reinserted thing node.
- [relations] LLM/VLM-based on/in labelling is the model for our stretch stage (Qwen3-VL verifying relations); the IoU+MST candidate edges are a cheap alternative to anchor selection.
- [segmentation] Their detector variant (Grounding DINO) is a baseline for the SAM 3 vs Grounding DINO + SAM 2.1 comparison.

## Limitations / differences from our setting
- Authors state that the graph occasionally misses small or thin objects and makes duplicates: our target regime.
- Scene-graph quality (node/edge precision) is human-judged on Replica; the only ground-truth comparison is 3D semantic segmentation mIoU, so there is no precision/recall against ground-truth thing nodes and no update benchmark.
- Mask proposals are class-agnostic and dense; no text-prompted small-object detection; relations come from an expensive LLM.
