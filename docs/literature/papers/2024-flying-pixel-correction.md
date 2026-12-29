---
title: "Color-Guided Flying Pixel Correction in Depth Images"
authors: "Vasudevan et al."
year: 2024
venue: "IEEE MMSP 2024 (26th International Workshop on Multimedia Signal Processing; per the arXiv comment)"
arxiv_id: "2410.08084"
url: "https://arxiv.org/abs/2410.08084"
code_url: "https://github.com/STAC-USC/Color_Guided_Flying_Pixel_Correction_in_Depth_Images"
read_depth: full
relevance: 3
stages: [cleaning, lifting]
---

## Summary
Time-of-flight depth sensors produce "flying pixels" at depth discontinuities: a mixed foreground/background signal gives a confident depth that floats between two objects. The paper detects such pixels and moves them back onto the correct surface using a depth-aligned RGB image, instead of just deleting them. It is a short 6-page workshop paper with a small evaluation.

## Method
- Back-project the depth map to a 3D point cloud with the camera intrinsics.
- Detection: sum of absolute differences in a local window of the depth map; the top 5% of scores are flagged as flying pixels.
- Correction: each flagged point is constrained to its own line of sight and moved along it by a closed-form weighted least-squares solution over a 3D neighbourhood that mimics the pixel's field of view. Neighbours with similar colour get higher weight.
- Two-step iteration: detect, correct, then re-detect on the corrected map so earlier corrections can help neighbours.

## Reported results
Synthetic test: flying pixels simulated on edge pixels of iBims-1 against baselines (neighbour-distance filter, bilateral filter) with RMSE/MAE tables on five scenes; the proposed method is competitive or better on RMSE (for example 8.51 vs 13.83 for neighbour distance on lectureroom_02). The main real-data test is qualitative, on point clouds from an Oyla single-lens RGB-D camera. The authors state that Kinect v2 data cannot be used because the sensor already removes flying pixels internally.

## What we can take
- [cleaning] A well-motivated justification for an edge-pixel step before back-projection: flag depth pixels with large local depth variation (or near mask boundaries) and either drop them or correct them along the ray.
- [lifting] Correcting along the line of sight keeps the point on the camera ray, which preserves pixel-to-3D consistency when projecting SAM masks; a cheap variant is to erode the mask and drop high-SAD depth pixels.
- Sensible comparison: raw iPhone depth vs flying-pixel-filtered depth vs mesh-rendered depth.

## Limitations / differences from our setting
- Not evaluated on iPhone LiDAR; our depth is only 256x192 and the RGB is 1920x1440, so alignment and the RGB-to-depth resolution ratio (6x for their sensor) differ.
- Real-data evidence is qualitative only; the method fails when foreground and background share similar colours, where deletion is advised.
- Operates on a single depth frame, with no multi-view reasoning; per-pixel optimisation may be slow in Python.
