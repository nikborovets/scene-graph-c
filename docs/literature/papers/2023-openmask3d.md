---
title: "OpenMask3D: Open-Vocabulary 3D Instance Segmentation"
authors: "Takmaz et al."
year: 2023
venue: "NeurIPS 2023"
arxiv_id: "2306.13631"
url: "https://arxiv.org/html/2306.13631"
code_url: "https://github.com/OpenMask3D/openmask3d"
read_depth: full
relevance: 3
stages: [lifting, fusion, evaluation]
---

## Summary

A zero-shot way to get open-vocabulary 3D instance masks: take class-agnostic 3D instance proposals from a pretrained closed-set model, then give each mask a CLIP feature built by multi-view fusion of image crops. The result is queryable by free text per instance, unlike per-point feature methods. Venue is taken from the arXiv journal_ref field.

## Method

- Class-agnostic masks from frozen Mask3D (labels and scores discarded), split into contiguous clusters with DBSCAN.
- For each mask, compute per-frame visibility by projecting its points and checking depth consistency against the measured depth (occlusion test), then pick the top-k most visible frames.
- In each chosen frame, get a clean 2D mask by running SAM on random subsets of projected points (RANSAC-style, keep the highest-confidence mask), then crop at several scales around it.
- CLIP image features of all crops are averaged into the mask feature; classes are assigned by cosine similarity with text prompts.

## Reported results

ScanNet200 validation and Replica, metric AP (and AP50/AP25, plus head/common/tail splits). OpenMask3D beats other open-vocabulary baselines (OpenScene variants, using their features pooled per mask), most clearly on the long tail, while fully supervised Mask3D stays better on head classes. Ablation shows both SAM-refined masks and multi-scale crops help. Numbers from the HTML tables: on ScanNet200 validation OpenMask3D gets AP 15.4, AP50 19.9, AP25 23.1 (head/common/tail AP 17.1/14.1/14.9); with ground-truth (oracle) masks AP rises to 29.1 (head/common/tail 31.1/24.0/32.9), against 35.5 (55.2/27.2/22.2) for fully supervised Mask3D with oracle masks (Tables 1 and 5), so mask proposal quality is the bottleneck.

## What we can take

- [lifting] Visibility test by comparing projected depth with measured depth, and top-k view selection, is directly reusable for choosing the best frames per object and for rejecting occluded views.
- [fusion] Average-pooled multi-view, multi-scale CLIP crops give a mask embedding we can store on graph nodes for match-by-CLIP.
- [fusion] SAM prompted by sampled projected points with a confidence-based pick is a robust way to turn noisy 3D points back into a clean 2D mask.
- [evaluation] A must-run baseline when comparing to a 3D-first approach; the oracle-mask experiment is a design to copy (GT masks versus predicted).

## Limitations / differences from our setting

- Needs a reconstructed scene point cloud and a 3D mask proposal network trained on ScanNet200; our pipeline is 2D-first with text prompts.
- The authors state masks bound performance and that features only see the camera frustum, with no scene-level relations. They do not analyse small objects explicitly; small items are plausibly weak because proposals and crops are coarse, but that is my inference, not a reported result.
- Offline, whole-scene processing; no incremental updates.
