---
title: "Lost & Found: Tracking Changes From Egocentric Observations in 3D Dynamic Scene Graphs"
authors: "Behrens et al."
year: 2024
venue: "IEEE Robotics and Automation Letters (accepted, per the arXiv comment; volume and pages not checked)"
arxiv_id: "2411.19162"
url: "https://arxiv.org/abs/2411.19162"
code_url: "https://behretj.github.io/LostAndFound/"
read_depth: full
relevance: 3
stages: [association, graph, evaluation]
---

## Summary
Lost & Found updates a 3D scene graph online when a person wearing Aria glasses picks up and places objects. Hand-object contact intervals are detected, then the 6DoF pose of the carried object is tracked from hand position and 2D point tracking with PnP, with no depth input. The scene graph is edited accordingly, including objects put into drawers. The text was read via the arXiv HTML version, including method, experiment setup and the results table.

## Method
- Scene graph: nodes are objects and object parts (drawers) with labels and point sets. Edges are "close to" (nearest neighbor of centroids), "part of" and "contains" (a centroid inside a drawer's 3D box). The graph is stored as a node list, adjacency list and a k-d-tree over centroids.
- Initialization: Mask3D instance segmentation of an iPad scan, plus image detections lifted into the point cloud (for items such as posters), plus a drawer detector.
- Interaction detection: a 2D hand-object detector combined with 3D hand-to-object distance to find start and end of a pick-and-place.
- Pose tracking: CoTracker2 point tracks of projected object points, RANSAC-PnP for rotation, and a hand-anchored offset for translation.
- Update on change: only the edges of the moved node and its neighbours are rechecked.

## Reported results
Tested in a furnished area resembling a living room with Vicon ground truth, with 9 objects and around 10 pick-and-place trajectories per object (96 recordings, 2 interval-detection failures). It is compared with BundleTrack, BundleSDF, FoundationPose and a head-pose baseline. The abstract states that translation error is 34% lower and orientation error 56% lower than the second-best method. Mean over objects in the paper's results table: 6.02 cm translation error and 7.79 degrees orientation error for Lost & Found, versus 9.16 cm / 31.98 deg (BundleTrack, the second-best on translation) and 10.05 cm / 17.62 deg (Head Pose baseline, the second-best on orientation) for the others. Robot demos (teach and repeat, retrieving an object from a drawer) are qualitative.

## What we can take
- [graph] A lightweight graph schema with "part of" / "contains" / "close to" edges and a k-d-tree on centroids. This gives fast nearest-anchor queries for our "on / in" assignment, and a containment test (centroid in a container volume) that is a template for "in".
- [association] Local re-checking of only the affected node's edges when something changes is a good pattern for insertion and matching.
- [evaluation] Shows how to evaluate graph updates against external ground truth (motion capture) and report translation/rotation error. We can mirror the translation-error side with centroid error.

## Limitations / differences from our setting
- Tracks a known moving object from egocentric hand data with a prior 3D scan. It does not detect new small objects or insert new nodes by class and CLIP embedding.
- Needs Aria glasses (hand tracking, SLAM poses, a fixed fiducial marker plus ICP for alignment), not iPhone RGB-D.
- Small lab area, nine household objects, with no benchmark in the form of remove-then-reinsert thing nodes.
- Useful as a design reference only, not as a component we can run.
