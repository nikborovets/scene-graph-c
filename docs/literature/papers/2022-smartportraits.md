---
title: "SmartPortraits: Depth Powered Handheld Smartphone Dataset of Human Portraits for State Estimation, Reconstruction and Synthesis"
authors: "Kornilova et al."
year: 2022
venue: "CVPR 2022"
arxiv_id: "2204.10211"
url: "https://arxiv.org/abs/2204.10211"
code_url: ""
read_depth: abstract+skim
relevance: 1
stages: [lifting]
---

## Summary
SmartPortraits is a dataset of 1000 handheld smartphone videos of 200 people, recorded with an external Azure Kinect depth camera synchronized to the phone. It also provides person masks and benchmarks camera pose estimation methods against motion capture. The scene (human portraits) is far from ours; the relevant part is the handling of smartphone RGB plus separate depth and how pose quality is judged.

## Method
- Phone camera and IMU plus Azure Kinect DK, software-synchronized (the abstract states sub-millisecond precision), with calibration between them.
- Masks of the foremost person, with a study of how masking affects camera alignment.
- Pose benchmark on a MoCap subset comparing COLMAP and ORB-SLAM variants; COLMAP and ORB-SLAM (RGB-D) are then checked as pseudo ground truth on other scenes with the no-reference MOM metric (same group), and visual and visual-inertial methods are compared on 50 evaluation sequences, using ORB-SLAM (RGB-D) trajectories as the reference.

## Reported results
Evaluation covers 5 MoCap test sequences and 50 further evaluation sequences. In the part I read, COLMAP and ORB-SLAM (RGB-D) agree closely with MoCap, and masking the person did not change COLMAP results. I do not report numbers.

## What we can take
- [lifting] Evidence from a related setup that COLMAP is a reasonable pseudo-GT for smartphone video, supporting the use of ScanNet++ COLMAP poses as reference when we test ARKit poses.
- [lifting] Practical notes on aligning smartphone RGB with a separate depth sensor.

## Limitations / differences from our setting
Humans, not rooms or small objects; Android phone plus external Kinect, not iPhone LiDAR; no segmentation of objects or scene graph. Relation to this project: background.
