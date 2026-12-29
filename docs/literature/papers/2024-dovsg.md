---
title: "Dynamic Open-Vocabulary 3D Scene Graphs for Long-term Language-Guided Mobile Manipulation"
authors: "Zhijie Yan et al."
year: 2024
venue: "IEEE Robotics and Automation Letters (RA-L), 2025"
arxiv_id: "2410.11989"
url: "https://arxiv.org/html/2410.11989"
code_url: "https://github.com/BJHYZJ/DovSG"
read_depth: full
relevance: 3
stages: [segmentation, lifting, cleaning, fusion, relations, association, graph, evaluation]
---

## Summary
DovSG builds an open-vocabulary object-level 3D scene graph from an RGB-D scan and then updates it locally when the scene changes, instead of rebuilding it. A robot re-observes a changed region, relocalizes against the stored map, deletes stale voxels and objects, re-detects objects there, and recomputes only the affected graph edges. It is the closest published pipeline to our "remove objects, then re-insert them" setting.

## Method
- Per frame: Recognize-Anything tags, Grounding DINO boxes, SAM 2 masks; CLIP features from the crop and the isolated mask (weighted sum, as in HOV-SG).
- Masks are back-projected with depth and pose, denoised with DBSCAN (adaptive eps from k-NN distances), and moved to the map frame. Poses come from RGB-D DROID-SLAM, and the scene is aligned to a RANSAC-fitted floor plane.
- Association: greedy match of each detection to the most similar existing object. The score is a weighted sum of geometric overlap (fraction of points with a neighbor within a threshold), CLIP visual similarity and text similarity; below a threshold a new object is created. Fusion averages features and merges and downsamples points.
- Relations come from geometry in the floor-aligned frame: "on", "belong", "inside".
- Local update: relocalize new views (ACE, then LightGlue retrieval, then colored ICP). Voxels whose depth or color disagrees with the new view are deleted. New observations are re-fused. Only deleted or changed objects, their parents and their children get their edges recomputed.

## Reported results
Real robot (RealSense D455, 4 rooms, 80 trials per modification type: minor adjustment, appearance, positional shift). Scene Change Detection Accuracy (SCDA) was about 93-95% for DovSG against 41-66% for a GPT-4o chain-of-thought baseline. Scene Graph Accuracy (exact match of the whole graph with the GT, only on/belong/inside) was about 84-89% against 46-55% for the same baseline. Long-term task success was 35% for DovSG against 5% for Ok-Robot. Updating after 1200 frames took about 1 min, against 27 min for ConceptGraphs, which rebuilds everything.

## What we can take
- [association] The match rule (geometric overlap + CLIP + text, greedy, new node below threshold) is a ready template for matching a re-inserted object to a removed node.
- [lifting, cleaning] Mask back-projection followed by DBSCAN denoising matches our lifting and cleaning stages.
- [relations] Simple geometric "on/inside" rules in a gravity-aligned frame are a baseline for anchor and relation assignment.
- [graph] The local sub-graph update (changed object, its parents, its children) is a cheap model for how our insertion should touch the graph.
- [evaluation] SCDA, SGA and a modification taxonomy (minor / appearance / positional shift) are reference points for our update benchmark. Our centroid error, class+distance P/R and anchor accuracy are finer than their exact-match SGA.

## Limitations / differences from our setting
- Mobile-manipulator scenes (4 real rooms, a 40 m2 scene in the timing test) with a D455 on the robot, not ScanNet++ iPhone LiDAR scans.
- Changes are made by hand, and the GT graphs are hand-labeled, whereas we synthesize removals from the GT graph.
- Flat object graph with only three relations, with no place/room/anchor hierarchy.
- Relocalization (ACE/ICP) is not needed for us, since we have COLMAP poses. It would matter for the single-image ARKit-pose case.
- No small-object-specific analysis, no SAM 3, and a failure mode is one object split into several nodes.
