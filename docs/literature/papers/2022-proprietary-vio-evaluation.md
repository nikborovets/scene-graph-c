---
title: "An Empirical Evaluation of Four Off-the-Shelf Proprietary Visual-Inertial Odometry Systems"
authors: "Jungha Kim et al."
year: 2022
venue: "arXiv preprint; a journal version under a different title is in Sensors 22(24), 9873 (2022)"
arxiv_id: "2207.06780"
url: "https://arxiv.org/abs/2207.06780"
code_url: ""
read_depth: full
relevance: 3
stages: [evaluation, lifting]
---

## Summary
The paper benchmarks four commercial visual-inertial odometry stacks (Apple ARKit on an iPhone 12 Pro Max, Google ARCore, Intel RealSense T265, Stereolabs ZED 2) side by side on a rigid capture rig, indoors and outdoors. There is no external motion-capture ground truth, so the main metric is final drift error on closed-loop trajectories. ARKit is the most consistent and robust of the four. The arXiv comment says "submitted, under review". A journal version under a different title, "A Benchmark Comparison of Four Off-the-Shelf Proprietary Visual-Inertial Odometry Systems", appeared in Sensors 2022, 22(24), 9873 (doi 10.3390/s22249873).

## Method
- Custom rig carrying all four devices at once; poses logged by custom apps (ARKit at 60 Hz), cameras calibrated into one reference frame.
- Default settings for each platform; SLAM-style relocalization or loop closure was disabled (stated in the paper).
- Six sequences: indoor corridor (145 m), hallway (84 m), multi-floor stairs (114 m), outdoor campus (514 m), underground parking lot (446 m), car on urban roads (about 3.1 km).
- Metric: final drift error (FDE) between start and end of a loop, plus qualitative overlay on floorplans or maps and floor-height consistency.

## Reported results
Table I (FDE in metres, read from the paper; ARKit / ARCore / T265 / ZED 2):
- Indoor corridor: 0.79 / 0.12 / 1.88 / 1.44
- Indoor hallway: 0.14 / 0.09 / 0.61 / 4.58
- Indoor stairs: 0.19 / 3.98 / 1.49 / 4.76
- Outdoor campus: 2.01 / 0.07 / 4.08 / 206.38
- Parking lot: 0.26 / 1.14 / 9.01 / 10.85
- Roads: 2.68 / 140.08 / failed / 409.25

ARCore has the lowest FDE in several walking sequences, but its trajectory matched the floorplan worse than ARKit's. ARKit estimated floor heights close to blueprint values.

## What we can take
- [evaluation] A citable reason to treat ARKit poses as good but not perfect: drift of roughly 0.1 to 0.8 m over 80 to 145 m of indoor walking. Use this as a reference scale when choosing synthetic pose noise (translation and rotation perturbations) for the "single-image update with ARKit poses" case, compared against COLMAP GT poses.
- [lifting] Pose error enters lifting directly: a drift of tens of centimetres shifts back-projected centroids by a similar amount, so centroid error on the harder case should be reported next to the pose error.
- Justifies a sensitivity plot: centroid error and association recall versus injected pose noise.

## Limitations / differences from our setting
- Metric is drift over long loops, not per-frame relative pose error over a few metres, which is what a single-image update sees. Translating FDE into noise magnitude for a short window is an assumption we must state.
- iPhone 12 Pro Max, not the ScanNet++ capture device; trajectories are far longer than a room scan; no LiDAR or depth evaluation; no ground truth other than loop closure and floorplans.
- The numbers on this card are from the arXiv version; they were not compared with the journal version.
