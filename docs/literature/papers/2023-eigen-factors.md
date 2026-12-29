---
title: "Eigen-Factors a Bilevel Optimization for Plane SLAM of 3D Point Clouds"
authors: "Ferrer et al."
year: 2023
venue: "Autonomous Robots 2025"
arxiv_id: "2304.01055"
url: "https://arxiv.org/abs/2304.01055"
code_url: "https://github.com/prime-slam/EF-plane-SLAM"
read_depth: abstract+skim
relevance: 1
stages: [relations]
---

## Summary
Eigen-Factors (EF) is a SLAM back end that treats planes as the main primitive. It computes the error of all points on a plane in constant time using a summation matrix, estimates plane parameters in closed form, and optimizes only the sensor poses. It is a pose-optimization paper; for us it only provides background on plane primitives.

## Method
- Summation matrix of homogeneous points gives the point-to-plane cost at O(1) per plane.
- Alternating (bilevel) optimization: plane parameters in closed form, poses by Newton-Raphson with analytic gradient and Hessian on SE(3).
- Compared with other plane SLAM back ends in synthetic scenes, then on ICL-NUIM (RGBD, also with Kinect-like noise) and KITTI LiDAR. The journal reference (Autonomous Robots, 2025) comes from the arXiv record.

## Reported results
The abstract states the evaluation on synthetic data, ICL-NUIM and KITTI. I skimmed the evaluation; the text reports EF as robust and accurate among compared plane back ends, but I do not give numbers.

## What we can take
- [relations] Planes as compact landmarks: fitting a plane (eigen-decomposition of the point covariance) to a candidate anchor surface is a cheap way to get its normal and height, which we could use to test whether a small object's centroid sits just above a horizontal surface ("on").
- Nothing needed for the pipeline beyond that; we do not optimize poses.

## Limitations / differences from our setting
SLAM back end, no semantics, no object-level reasoning. We use GT COLMAP or ARKit poses and do not refine them. Relation to this project: background.
