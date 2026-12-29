---
title: "Hierarchical Open-Vocabulary 3D Scene Graphs for Language-Grounded Robot Navigation"
authors: "Werby et al."
year: 2024
venue: "RSS 2024"
arxiv_id: "2403.17846"
url: "https://arxiv.org/html/2403.17846"
code_url: "https://github.com/hovsg/HOV-SG"
read_depth: full
relevance: 3
stages: [graph, fusion, association]
---

## Summary
HOV-SG builds a hierarchical open-vocabulary scene graph (root, floors, rooms, objects) from RGB-D video with odometry, with CLIP features at every level and a Voronoi navigation graph. It improves on ConceptGraphs in how segments are merged and how CLIP features are assigned, and reports a much smaller map than dense open-vocabulary maps.

## Method
- SAM masks are back-projected and merged across frames through a fully connected overlap graph whose highly connected subgraphs are fused, so one new segment can bridge several existing ones.
- Mask feature = weighted sum of CLIP features of the whole frame, the mask crop and the background-free mask; segment feature is chosen via DBSCAN over point-wise features (dominant cluster).
- Floors from height-histogram peaks, rooms from a BEV wall mask and watershed; room type via k=10 representative view embeddings voting against room names.
- Objects are attached to rooms by BEV overlap, and segments with large overlap and equal labels are merged into one object node.
- Hierarchical querying (floor, room, object) with an LLM splitting the instruction.

## Reported results
Open-vocabulary 3D segmentation on Replica and ScanNet (a few scenes) against ConceptFusion and ConceptGraphs, floor/room segmentation and room classification on eight HM3DSem scenes (compared with Hydra), a memory-footprint comparison and ablations, plus real-robot navigation. I read these sections; the tables show gains over ConceptGraphs on mIoU variants, but I do not copy figures.

## What we can take
- [association] DBSCAN over per-point CLIP features to get a robust node embedding, and the multi-crop CLIP weighting (context + crop + masked): directly applicable to the CLIP embedding used when matching a thing to an existing node, and likely helpful for tiny crops.
- [fusion] Overlap-graph merging is a more robust alternative to greedy association for multi-view duplicates.
- [graph] The same place/room/object hierarchy with CLIP at each level; room-type voting can label our rooms.

## Limitations / differences from our setting
- Hierarchy stops at objects: no anchor layer and no on / in relations.
- Large-scale navigation focus and HM3DSem/Replica data; small objects are not evaluated, and CLIP on tiny crops is a known weak point.
- Offline map construction from complete sequences; no removal/re-insertion update protocol.
