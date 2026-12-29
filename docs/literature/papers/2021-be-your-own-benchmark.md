---
title: "Be your own Benchmark: No-Reference Trajectory Metric on Registered Point Clouds"
authors: "Kornilova and Ferrer"
year: 2021
venue: "ECMR 2021"
arxiv_id: "2106.11351"
url: "https://arxiv.org/abs/2106.11351"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [evaluation, lifting]
---

## Summary
The paper proposes MOM (Mutually Orthogonal Metric), a way to judge the quality of camera or sensor poses without ground truth. It aggregates the point clouds registered with those poses into a map and measures local plane variance, but only on points from mutually orthogonal surfaces. This makes the score track Relative Pose Error, a standard full-reference trajectory metric.

## Method
- Existing no-reference map metrics (Mean Map Entropy, Mean Plane Variance) are sensitive to unbalanced or non-orthogonal planes; the paper shows this on synthetic planes.
- Gives a lemma linking sample covariance along a direction to RPE, then restricts the map to points whose normals are pairwise nearly collinear or orthogonal.
- An algorithm extracts that orthogonal subset from a point cloud; it needs far fewer points than the earlier metrics (the paper states 40-60 times fewer).
- Released as a pip package.

## Reported results
Evaluated on synthetic random plane scenes and on CARLA LiDAR with Pearson, Spearman and Kendall correlation against RPE; the orthogonal-subset variants correlate better than the earlier metrics. Subset extraction is checked on KITTI urban sequences. I skimmed the experiments and did not copy per-experiment numbers.

## What we can take
- [evaluation] A ground-truth-free check of pose quality. Indoor ScanNet++ scenes are rich in orthogonal planes (walls, floor, tables), so MOM could rank COLMAP poses against ARKit poses, or quantify drift in the single-image ARKit case, before blaming the lifting step for centroid error.
- [lifting] A diagnostic for how much of the 3D position error comes from poses rather than depth noise: aggregate the iPhone depth with each pose set and compare map consistency.

## Limitations / differences from our setting
Developed and validated on LiDAR (CARLA, KITTI) and synthetic planes, not on indoor RGB-D or iPhone depth. It scores trajectory/map consistency, not object detection. Assumes enough orthogonal structure; cluttered or sparse views may have too few points. Not used in this project; at most an optional check for a 3-week schedule.
