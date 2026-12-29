---
title: "Prompting Depth Anything for 4K Resolution Accurate Metric Depth Estimation"
authors: "Lin et al."
year: 2024
venue: "CVPR 2025"
arxiv_id: "2412.14015"
url: "https://arxiv.org/html/2412.14015"
code_url: "https://github.com/DepthAnything/PromptDA"
read_depth: full
relevance: 3
stages: [lifting, cleaning]
---

## Summary
Prompt Depth Anything feeds a low-resolution LiDAR depth map as a prompt to Depth Anything v2 and outputs accurate metric depth up to 4K. It is evaluated on ARKitScenes and ScanNet++ iPhone data, which matches our input. This is a candidate way to get sharper depth at small-object boundaries.

## Method
- Base: Depth Anything v2 (ViT-L, DPT decoder); a zero-initialised fusion block injects the LiDAR at multiple decoder scales (about 5.7% extra compute).
- Training data: simulated LiDAR on HyperSim; real ScanNet++ with Zip-NeRF pseudo GT depth, because FARO GT has holes and poor edges.
- Edge-aware loss combines FARO GT (L1) and pseudo-GT gradients.
- Speed stated: ViT-L 20.4 FPS at 768x1024 and 2.0 FPS at 2160x3840 on an A100.

## Reported results
Compared with monocular and depth-completion methods on ARKitScenes and ScanNet++. Numbers checked in the paper tables: ARKitScenes L1 0.0132 and RMSE 0.0315 (at 768x1024 input); ScanNet++ TSDF-reconstruction F-score 0.7619 (Acc 0.0699, Comp 0.0616). Also tested in TSDF reconstruction and robot grasping.

## What we can take
- Run it on the iPhone depth before back-projection and compare with raw LiDAR and mesh-rendered depth as one more depth source in our evaluation [lifting, evaluation].
- Sharper edges reduce mask-edge flying pixels and should simplify cleaning [cleaning].
- Handles transparent and specular surfaces better, which helps for glass and metal items.

## Limitations / differences from our setting
- Needs a GPU and adds per-frame time; trained on the 230 ScanNet++ training scenes and validated on 20 of its 50 validation scenes, so our evaluation scenes may overlap with its training data (check the scene list before using it).
- LiDAR prompt is noisy at long range and flickers over time; no temporal consistency.
- Not evaluated on small-object accuracy specifically.
