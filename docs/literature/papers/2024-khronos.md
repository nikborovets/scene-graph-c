---
title: "Khronos: A Unified Approach for Spatio-Temporal Metric-Semantic SLAM in Dynamic Environments"
authors: "Lukas Schmid et al."
year: 2024
venue: "RSS 2024"
arxiv_id: "2402.13817"
url: "https://arxiv.org/html/2402.13817"
code_url: "https://github.com/MIT-SPARK/Khronos"
read_depth: abstract+skim
relevance: 2
stages: [association, graph, evaluation]
---

## Summary
Khronos formalizes Spatio-temporal Metric-semantic SLAM: keep a dense map that is correct at all times while objects move or appear and disappear. A fast process tracks short-term dynamics in an active window. A slow global process optimizes a factor/deformation graph and reconciles observations of the same entity at different visits, deciding when an object appeared or disappeared.

## Method
- Active window: local reconstruction and short-term dynamic object tracking.
- Global optimization: a deformation graph over robot poses, mesh control points and object "fragments" keeps the map consistent.
- Reconciliation: fragments from different visits are associated, and geometric verification (the place is seen empty) provides evidence of absence, so the disappearance time lies between the last presence and the first absence observation.
- Runs on a laptop CPU in real time.

## Reported results
Evaluated in two photo-realistic simulated scenes (Apartment, Office) with annotated static, dynamic and long-term-changing objects, and on real Jackal and Spot robots. Precision, recall and F1 are reported for background, static objects, dynamic objects and change labels, against Hydra, Dynablox and Panoptic Mapping. I skimmed the setup only and did not read the tables.

## What we can take
- [association] The idea that absence must be verified by seeing the space empty is useful for deciding that a node was truly removed.
- [graph] The change-event labels (newly appeared / disappeared) are a vocabulary for our remove/re-insert benchmark.
- [evaluation] Per-category P/R/F1 against GT, where an estimated object counts as positive if it corresponds to a GT object (a 20 cm vertex distance is used for the background), is similar in spirit to our scoring.

## Limitations / differences from our setting
- Needs multiple temporal visits, while ours is a single static scan with synthetic removals.
- Robot-scale sensing, with tracks and fragments rather than small objects.
- It is a SLAM and mapping system, not an object-to-hierarchy insertion method. The semantics come from a closed-set network (OneFormer), and the main quantitative tests use GT semantics.
