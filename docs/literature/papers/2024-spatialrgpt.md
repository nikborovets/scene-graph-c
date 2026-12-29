---
title: "SpatialRGPT: Grounded Spatial Reasoning in Vision Language Models"
authors: "Cheng et al."
year: 2024
venue: "NeurIPS 2024"
arxiv_id: "2406.01584"
url: "https://arxiv.org/html/2406.01584"
code_url: "https://github.com/AnjieCheng/SpatialRGPT"
read_depth: abstract+skim
relevance: 2
stages: [relations]
---

## Summary
SpatialRGPT is a VLM that takes region prompts (box or mask) and optional depth, and answers questions about relative direction and metric distance between regions. It is trained on data generated from automatically built single-image 3D scene graphs. It is a candidate model for a mask-conditioned relation check.

## Method
- Single-image scene-graph data engine: open-vocabulary tagging, GroundingDINO and segmentation, Metric3Dv2 depth, camera intrinsics estimation, canonicalised point cloud; template and LLM-written QA from the graph.
- Depth plugin: relative-depth map goes through the image encoder with a separate connector; the model also works without depth.
- Region prompts: region features pooled by mask and inserted as special tokens (RegionGPT style).
- Three-stage training; LLaMA2-7B and VILA-1.5 based variants.

## Reported results
Evaluated on its own SpatialRGPT-Bench (Omni3D cuboids from nuScenes, KITTI, SUNRGBD, ARKitScenes, Hypersim; 657 qualitative and 749 quantitative questions) and BLINK relative depth. The 7B model reaches 91.78 average on the qualitative set against 58.14 for GPT-4V, and 87.9 on BLINK relative depth for the VILA-1.5-8B variant. The paper reports no on/in support-relation numbers on cluttered tabletop objects.

## What we can take
- [relations] Ask a mask-prompted VLM about two of our masks (small object, candidate anchor) instead of a whole image; useful for the VLM stretch stage.
- [relations] The same idea works non-learned: build a graph from depth and masks, as their data engine does; this supports our geometric on/in rule.
- Our iPhone LiDAR depth is metric, which could replace their estimated depth.

## Limitations / differences from our setting
- Trained on OpenImages-style images; accuracy on small objects in ScanNet++ is untested.
- Predicts direction and distance, not support/containment (on/in).
- Based on LLaMA2-7B/VILA; not Qwen3-VL, so integration requires extra work.
- Only first ~100k characters of the HTML read.
