---
title: "3D Dynamic Scene Graphs: Actionable Spatial Perception with Places, Objects, and Humans"
authors: "Antoni Rosinol et al."
year: 2020
venue: "RSS 2020 (Robotics: Science and Systems XVI, DOI 10.15607/RSS.2020.XVI.079)"
arxiv_id: "2002.06289"
url: "https://arxiv.org/abs/2002.06289"
code_url: ""
read_depth: abstract
relevance: 2
stages: [graph]
---

## Summary
The paper that introduced the layered "3D Dynamic Scene Graph" (DSG) used by the Hydra / Khronos line. A DSG is a directed, hierarchical graph whose layers abstract a dense metric-semantic mesh into objects and agents, places, structures and rooms, linked by inclusion and adjacency edges; dynamic agents (humans, robots) are nodes with spatio-temporal state. The authors also present SPIN, an automatic pipeline that builds a DSG from visual-inertial data, and demonstrate it in a photo-realistic Unity simulator.

## Method
- Layers (bottom to top): metric-semantic mesh; objects and agents; places and structures; rooms; building.
- Edges: inclusion between layers (object in room, room in building) and adjacency within a layer.
- SPIN: Kimera visual-inertial SLAM for the mesh, object detection and pose estimation for object nodes, dense human mesh tracking for agent nodes, and algorithms that segment places and rooms from free space.

## Reported results
Demonstrated in a Unity-based simulator (robustness and expressiveness). The card is built from the abstract only, so no numbers are quoted.

## What we can take
- The origin and vocabulary of our place / room / anchor / thing hierarchy (task graph format; D-13 parent-to-child "hierarchy" edges match its inclusion edges). Cite it as the root of the layered-graph idea when presenting the graph format, with [Hydra](2022-hydra.md) as the real-time successor.
- Its separation of "inclusion" (between layers) from intra-layer relations is the same split as our `hierarchy` vs `on`/`in`/`next_to` edge types.

## Limitations / differences from our setting
- Simulated data, visual-inertial input, no open vocabulary, no small-object focus.
- Objects are a single layer: there is no explicit anchor layer or on/in support relation between furniture and small items.
- Read from the abstract only; the follow-up journal version (Kimera, IJRR 2021, arXiv 2101.06894) was not reviewed.
