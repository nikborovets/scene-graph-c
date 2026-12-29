---
title: "SmartDepthSync: Open Source Synchronized Video Recording System of Smartphone RGB and Depth Camera Range Image Frames with Sub-millisecond Precision"
authors: "Faizullin et al."
year: 2021
venue: "IEEE Sensors Journal (per the arXiv comment field; not checked on the publisher page)"
arxiv_id: "2111.03552"
url: "https://arxiv.org/abs/2111.03552"
code_url: ""
read_depth: abstract
relevance: 1
stages: [lifting]
---

## Summary
The paper presents a hardware-software recording rig that pairs a smartphone with an external depth camera. Each RGB frame is exposed at the same moment as a depth frame, with sub-millisecond precision. It also offers a method and tool to measure RGB-depth synchronization quality for any camera pair. Only the abstract was read.

## Method
- Smartphone plus external depth camera, with visual, depth and inertial streams synchronized at the time level and the frame level.
- A sync-evaluation method and tool that works for any RGB/depth pair.
- Open-sourced materials so the system can be replicated or extended (the link was not extracted, so code_url is empty).

## Reported results
Only the abstract was read. It claims sub-millisecond RGB-depth synchronization. No other numbers were read.

## What we can take
- [lifting] A reminder that back-projection error has a temporal component. If RGB and depth frames are not exactly simultaneous, masks land on the wrong depth values. This matters most for fast camera motion at object edges.
- ScanNet++ iPhone data is captured by one device, so this is a background argument, not something we implement. It could support a short remark in the error analysis.

## Limitations / differences from our setting
- It is a capture-hardware paper with an external depth sensor. It has no detection, segmentation or scene graph.
- Our iPhone LiDAR depth is already registered to the RGB stream by ARKit and the ScanNet++ pipeline, so we cannot change the sync.
- Relation to this project: background on depth/RGB misalignment, for at most one sentence in the error analysis.
