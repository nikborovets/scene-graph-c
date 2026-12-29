---
title: "Hydra: A Real-time Spatial Perception System for 3D Scene Graph Construction and Optimization"
authors: "Hughes et al."
year: 2022
venue: "RSS 2022"
arxiv_id: "2201.13360"
url: "https://arxiv.org/html/2201.13360"
code_url: "https://github.com/MIT-SPARK/Hydra"
read_depth: abstract+skim
relevance: 3
stages: [graph]
---

## Summary
Hydra constructs a layered 3D scene graph (mesh, objects/agents, places, rooms, building) in real time from visual-inertial data, and adds scene-graph-based loop closure and graph optimization. For us it is mainly the reference design of the layered hierarchy and of incremental object-node maintenance.

## Method
- Layers: 1 metric-semantic mesh, 2 objects and agents (label, centroid, bounding box), 3 places (obstacle-free topological map from a Generalized Voronoi Diagram), 4 rooms (community-detection-inspired segmentation of places), 5 building.
- Objects come from Euclidean clustering of mesh vertices per semantic class inside an 8 m active window; a new cluster is merged into an existing object of the same class if its centroid lies in the other object's bounding box, otherwise it becomes a new node.
- Hierarchical descriptors across layers for loop closure, and deformation-graph optimization to correct the graph after loop closures.
- Frontend/backend split so that fast layers run at sensor rate and slow layers (rooms, optimization) run asynchronously.

## Reported results
Evaluated on the simulated uHumans2 scenes and a real SidPac handheld recording; object layer reported as percent found / correct within a radius, places as position error, rooms as precision/recall, plus runtime on a workstation and an embedded board. With ground-truth trajectory the real-time graph is comparable to a batch method. I skimmed the experiments, not the appendix; no numbers copied.

## What we can take
- [graph] Our place / room / anchor / thing hierarchy mirrors this layering; reuse the vocabulary and the idea of parent-child edges across layers.
- [graph] Class-aware overlap test (centroid inside box, same class) is a minimal baseline for "match to an existing node" before adding the CLIP term.
- [graph] Evaluation of objects by "found" and "correct" within a distance radius is close to our class + 3D distance precision/recall.

## Limitations / differences from our setting
- Closed-set ADE20k labels, mesh-vertex clustering; objects are mostly furniture-scale and small items would be lost.
- Robotics focus: drift, loop closure and real-time constraints do not matter for us, since ScanNet++ poses are ground truth.
- No open-vocabulary embedding or relation (on / in) edges between objects.
