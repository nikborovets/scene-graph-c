---
title: "Multi-Modal 3D Scene Graph Updater for Shared and Dynamic Environments"
authors: "Emilio Olivastri et al."
year: 2024
venue: "CoRL 2024 Workshop on Lifelong Learning for Home Robots (per arXiv comments)"
arxiv_id: "2411.02938"
url: "https://arxiv.org/html/2411.02938"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [association, graph, evaluation]
---

## Summary
The paper proposes MM-3DSGU, a framework that keeps a robot's 3D scene graph consistent in a changing environment. Change signals come from four sources (human text, robot actions, perception and elapsed time), and all are converted into a common set of graph operations.

## Method
- Assumes known robot pose and an initial graph with an object layer and a room layer; no object-to-object edges.
- Human input: an LLM extracts the operation, object and rooms from text.
- Robot action module: pick and place events imply changes.
- Perception module: compares expected visible objects with detected ones from RGB-D, using YOLOv8 for classes, SAM for masks and GPT-4 for semantic association.
- Time module: decay-based probability that an object is still where last seen; decay rate suggested by an LLM.
- Updater primitives: Find, Add, Remove, Move (Move = Remove then Add).

## Reported results
A single simulated Unity house with four rooms, 10 runs, logged operations compared with manually annotated changes. Per-operation success: Add 100%, Remove 66.67%, Move 66.67%. The time module was not evaluated. The authors attribute a wrong removal to a moved tv remote and note YOLOv8 struggles with small objects.

## What we can take
- Clean vocabulary for our benchmark: Add / Remove / Move as graph operations; our "remove, then re-insert" test is an Add test with ground truth known.
- Evidence that small objects are the weak point of closed-set detectors, which supports using open-vocabulary segmentation.
- Idea of "expected but not seen" for removal; only relevant if we extend beyond insertion.

## Limitations / differences from our setting
- Preliminary evidence only: one simulated scene, few runs, no real data, no standard metrics.
- Relies on GPT-4 and on LLM-tuned hyperparameters.
- No geometric lifting or anchor relations; does not match by 3D position and visual embedding. Not ScanNet++ and not RGB-D iPhone data.
- Workshop paper; no code found.
