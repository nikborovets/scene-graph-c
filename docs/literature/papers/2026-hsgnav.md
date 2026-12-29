---
title: "HSGNav: Hypothesis Scene Graphs for Multi-Scale Lifelong Navigation under Object Relocation"
authors: "Kaiyao Liao et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2611.10547"
url: "https://arxiv.org/pdf/2611.10547"
code_url: ""
read_depth: abstract+skim
relevance: 3
stages: [graph, association, relations]
---

## Summary
HSGNav proposes a two-level scene graph. Large furniture becomes persistent 3D entities that serve as anchors, while small on-surface objects are kept as revisable "hypotheses" attached to an anchor, storing only visual evidence and not independent 3D geometry. When the robot revisits and finds a target missing, the contradicted record is invalidated locally without rebuilding the graph. It is the closest published design to our anchor/thing layering.

## Method
- Hybrid graph: entity nodes (with anchors = furniture and support surfaces) plus hypothesis nodes, at most one per class per anchor, each holding appearance records with supporting views.
- Hypotheses come from running an open-vocabulary detector (YOLO-World) on an expanded crop around each anchor so that the support surface and objects on it are included; they are never fused into the 3D map.
- Retrieval picks entity or hypothesis evidence by target scale (a VLM infers the scale); verification with fresh views confirms or invalidates records.
- Introduces FAROS-Bench: 210 subtasks over 7 HM3D scenes, YCB objects relocated between support surfaces mid-episode, goals tiny/small/large.

## Reported results
Evaluated on GOAT-Bench and FAROS-Bench in Habitat-Sim. In the GOAT-Bench table we read HSGNav at SR 71.2 and SPL 50.3 (%), against 69.1 / 48.9 for 3D-Mem. FAROS-Bench results are broken down by target scale and static/dynamic queries; we did not extract those numbers reliably from the PDF text, so none are quoted here. Also reported: evidence retention rate, false-removal recovery, revisit rate, wasted travel ratio.

## What we can take
- [graph/relations] Supports our design choice of anchor classes (table, desk, shelf...) as stable nodes with small objects attached as children, and gives a reason to store the object-to-anchor link explicitly.
- [association] The insert-or-match decision can be framed as "match to an existing record on the same anchor, otherwise add". The one-record-per-class-per-anchor rule is a simple baseline; ours additionally uses 3D position and CLIP similarity.
- [evaluation] A model for reporting memory-update quality (evidence retention, false removal), and a reminder that tiny objects must be reported separately.
- Cheap anchor-crop detection (expanded box above the anchor) is a possible recall trick for small objects on surfaces.

## Limitations / differences from our setting
- Embodied navigation in simulated HM3D with an active agent, VLM calls and success rate; we do offline reconstruction from recorded ScanNet++ frames and evaluate 3D centroids.
- Hypotheses deliberately have no 3D geometry, whereas our task is to lift masks to 3D and place a node with a position.
- Anchors are assumed stable; the authors note moving anchors as future work.
- Code link not found; the exact FAROS-Bench numbers were not verified by us.
