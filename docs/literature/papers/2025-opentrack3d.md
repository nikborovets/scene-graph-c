---
title: "OpenTrack3D: Towards Accurate and Generalizable Open-Vocabulary 3D Instance Segmentation"
authors: "Zhou et al."
year: 2025
venue: "arXiv preprint"
arxiv_id: "2512.03532"
url: "https://arxiv.org/html/2512.03532"
code_url: ""
read_depth: full
relevance: 3
stages: [lifting, cleaning, fusion, evaluation]
---

## Summary
OpenTrack3D builds 3D instances online from an RGB-D stream without a mesh: a 2D open-vocabulary detector plus SAM masks are lifted with depth, cleaned with DBSCAN, and associated across frames by a tracker that scores DINO appearance and voxel-IoU overlap together. Proposals are then denoised by 2D-3D voting and classified by a multimodal LLM instead of CLIP. No peer-reviewed venue was confirmed (the HTML shown is arXiv v3); no official code link found, so code_url is empty.

## Method
- Per frame: YOLO-World-X boxes, SAM 2-L masks, back-projection with depth and pose, DBSCAN to remove noise; mask-averaged DINOv2 feature per object.
- Tracker: similarity = alpha * cosine(DINO) + (1 - alpha) * voxel IoU, alpha = 0.5; Hungarian assignment; match threshold 0.4; track features updated by EMA.
- Consistency refinement: expand with nearby scene points (0.03 m), project to all views, keep points inside the track's masks in enough views (threshold 0.1). Optional superpoint refinement when a mesh exists. NMS-style merge of duplicate tracks at voxel IoU 0.6.
- Classification: top-K views per instance with the object boxed in red; Qwen3-VL-4B asked to name the class from a given list.

## Reported results
- Datasets: ScanNet200, Replica, ScanNet++ (100-class subset), SceneFun3D (functional small elements such as handles and buttons).
- ScanNet++ AP 20.6 / AP50 34.2 / AP25 43.4 vs Any3DIS 12.9 / 19.0 / 21.9 (Table 2).
- ScanNet200 AP 26.0 with the MLLM classifier vs 22.9 with CLIP (Table 4); similar gains on the other datasets.
- Ablation: removing the DINO term or the IoU term lowers ScanNet200 AP from 26.0 to 24.3 and 24.2; removing denoising lowers it to 25.5.

## What we can take
- [lifting] and [cleaning]: a complete mesh-free recipe close to ours (text-prompted masks, depth back-projection, DBSCAN, multi-view voting to drop mask-leak points). The 2D-3D consistency vote is a concrete way to remove mask-edge and depth-noise points.
- [fusion]: the DINO + voxel-IoU score is a simple, checkable rule for merging detections across views; the paper says appearance alone merges two separate chairs, and IoU alone needs too strict a threshold, an argument for combining class, position, and visual embedding in our association.
- [evaluation]/stretch: Qwen3-VL as a verifier with a red-box prompt and a fixed label list is a ready template for our VLM stage; SceneFun3D is a small-element benchmark worth citing when arguing about object size.
- It states that imperfect poses or depth hurt localization, which matters for our ARKit-pose case.

## Limitations / differences from our setting
- Offline sequence processing with tracks; no single-image update path.
- Uses a multi-model stack (YOLO-World, SAM 2, DINOv2, Qwen3-VL-4B served with vLLM on an A100); the paper reports about half the runtime of a CLIP-based baseline pipeline, but compute for our budget is still to be checked.
- Metric is instance AP, not precision/recall by class and 3D distance, and no scene graph, anchor, or relation output.
- Venue and code availability not confirmed.
