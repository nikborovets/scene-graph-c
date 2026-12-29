---
title: "EVOPS Benchmark: Evaluation of Plane Segmentation from RGBD and LiDAR Data"
authors: "Kornilova et al."
year: 2022
venue: "IROS 2022"
arxiv_id: "2204.05799"
url: "https://arxiv.org/abs/2204.05799"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [evaluation, relations]
---

## Summary
EVOPS is a benchmark for plane segmentation in 3D data. It annotates planes on existing SLAM datasets (RGBD and LiDAR) and ships a metric package, so that plane detectors can be compared on shared ground truth. The value for us is less the planes themselves than the way the evaluation is designed: instance-level plane metrics plus point-level metrics, with explicit failure categories.

## Method
- Annotates RGBD sequences (ICL-NUIM, TUM RGBD) by hand in CVAT on RGB, remaps masks to depth, then filters with RANSAC and drops planes with too many invalid depth pixels or too far from the camera. LiDAR: KITTI is annotated manually on aggregated submaps and remapped to single scans; CARLA planes are labeled automatically from simulator labels and map meshes.
- Plane-based metrics: precision, recall, under-segmentation rate, over-segmentation rate, missed (false negative) and noise (false positive). A prediction matches a GT plane only above an overlap threshold (80% on synthetic data, 50% on real data).
- Point-based metrics: IoU and DICE, with the best prediction-to-GT pairing chosen by maximizing the metric.
- Docker images of the open-source RGBD plane detectors that are compared (CAPE, PEAC, DDPFF, PCL region growing, PCL connected components, etc.) and a learnable LiDAR baseline (DSNet).

## Reported results
Datasets: 10k RGBD and 7k LiDAR frames over ICL-NUIM, TUM RGBD, CARLA and KITTI (counts from the abstract). In the RGBD comparison the paper names CAPE and PEAC as the two leaders, with a larger gap to the other methods on real TUM data than on synthetic ICL data. Several other methods (TAMS, PCL region growing, DDPFF) are close on synthetic data but over-segment and produce noise planes on real data, while PCL connected components under-segments. (I read the results table and discussion; I do not quote per-metric numbers here.)

## What we can take
- [evaluation] A template for matching predictions to GT with an explicit overlap threshold, and for reporting separate missed / noise (false negative / false positive) and under/over-segmentation categories. This maps onto our controlled update benchmark: re-inserted things matched by class plus 3D distance, with misses and duplicates reported separately.
- [evaluation] The idea of using a looser overlap threshold on real, noisy sensor data than on synthetic data; we can justify a distance threshold that is looser for iPhone LiDAR depth than for mesh-rendered depth.
- [relations] Plane detectors (CAPE, PEAC, RANSAC) give a geometric fallback for finding the support surface (table top, shelf board, bed) of a small object, as a cross-check on the learned anchor.

## Limitations / differences from our setting
Planes, not small objects; no semantics. Data are TUM/ICL/KITTI/CARLA, not ScanNet++ or iPhone LiDAR. Evaluation is per frame, not per scene graph. No scene-graph or anchor-relation evaluation.
