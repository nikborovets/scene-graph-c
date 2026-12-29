---
title: "Has Anything Changed? 3D Change Detection by 2D Segmentation Masks"
authors: "Adam et al."
year: 2023
venue: "arXiv preprint"
arxiv_id: "2312.01148"
url: "https://arxiv.org/html/2312.01148"
code_url: "https://github.com/katadam/ObjectChangeDetection"
read_depth: abstract+skim
relevance: 2
stages: [lifting, evaluation]
---

## Summary

An unsupervised method that finds added, moved or removed objects between two posed RGB-D scans of a room. Seeds come from depth render-and-compare, which mostly catches object boundaries; SAM masks (run on colour and on depth images) are then used to propagate the change to the whole object by a graph cut over supervoxels. A peer-reviewed venue was not confirmed from the sources I opened, so it is listed as a preprint.

## Method

- Render depth for both scans at the same poses, subtract, threshold, back-project to get "changing" seeds.
- Supervoxel over-segmentation of the 3D scan.
- Each supervoxel gets the most frequent SAM mask of its points; supervoxels sharing a mask are tied together by a Potts penalty in a graph optimization (L0-cut pursuit), keeping the result close to the seeds.
- Compared against the geometric-consistency and photo-consistency propagation constraints.

## Reported results

Evaluated only on the 3RScan validation set (47 scenes), with recall at IoU 0.20/0.25/0.50 and AP@0.25. The mask constraint beats the geometric-constraint baseline (for example Recall@0.25 of 65.70 versus 61.83 with SAM on colour). Authors note that 3RScan change annotation is not exhaustive, so they rely on recall rather than precision.

## What we can take

- [evaluation] Depth render-and-compare between a reference render and a sensor frame is the idea behind our "iPhone depth versus mesh-rendered depth" comparison; the paper shows how raw depth differences mainly highlight edges, a failure mode to expect.
- [lifting] Assigning 2D masks to 3D primitives via back-projection with depth and poses mirrors our lifting step; applying SAM to depth images is a curious cheap option for boundary checks.
- Their warning that changes are small and partially detected suggests using masks to complete object extent before cleaning.
- Recall at IoU thresholds with incomplete annotation is a caution for our precision numbers: unlabeled real objects will count as false positives.

## Limitations / differences from our setting

- Class-agnostic and unlabeled: no categories, no anchors, no graph.
- Both scans are given, not a single-image update; 3RScan Tango data.
- Skimmed method and experiments; I did not read the supplementary material.
- Household changes are described as small-scale, but results are not broken down by object size, so small-object performance is not analysed.
- The linked repository held only a README saying the code is "available soon" when checked (2026-12-13); no usable implementation yet.
