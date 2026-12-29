---
title: "Living Scenes: Multi-object Relocalization and Reconstruction in Changing 3D Environments"
authors: "Zhu et al."
year: 2023
venue: "CVPR 2024"
arxiv_id: "2312.09138"
url: "https://arxiv.org/html/2312.09138"
code_url: ""
read_depth: full
relevance: 3
stages: [association, evaluation]
---

## Summary

MoRE treats a room scanned repeatedly over time as a "living scene". Given instance-segmented point clouds from several scans, it matches instances across scans, estimates each object's rigid motion, and accumulates points into a better per-object reconstruction. A single SE(3)-equivariant encoder-decoder trained only on synthetic shapes handles all three steps. Venue (CVPR 2024 camera-ready) is taken from the arXiv comment field; no official code link was found, so code_url is empty.

## Method

- Vector-neuron encoder gives invariant and equivariant embeddings per instance; a DeepSDF decoder is trained on shape reconstruction only.
- Matching: cosine similarity of invariant embeddings combined with an alignment residual of equivariant embeddings, solved with Hungarian assignment. Unmatched instances are treated as added or removed.
- Registration: Kabsch initialization, then optimization against the target's SDF zero level set, then ICP.
- Static versus dynamic objects are separated by thresholding transform distance.
- Joint optimization of a pose graph and shared embedding accumulates observations over more scans.

## Reported results

Datasets: a synthetic FlyingShape set and the 3RScan validation set (the 3RScan test GT server is noted as no longer maintained). On 3RScan, end-to-end MR recall is 49.07 against 44.02 for a combined baseline, and MRR recall 40.74 against 30.77 (Table 1). Instance matching recall on 3RScan: 71.77 all, 87.50 dynamic (Table 3). Metrics: instance and scene-level matching recall, registration recall, Chamfer distance, volumetric IoU.

## What we can take

- [association] Matching with an assignment solver (Hungarian) and treating unmatched instances as added/removed is a clean template for our insert-versus-match decision.
- [evaluation] Instance-level matching recall plus scene-level recall at fixed thresholds (25/50/75% on 3RScan) is a ready metric design; the end-to-end metric that chains errors from earlier stages matches our wish to report whole-pipeline numbers.
- Accumulating several observations per object supports our multi-view fusion idea.

## Limitations / differences from our setting

- Input is instance-segmented point clouds from whole-room scans; no 2D masks, no CLIP, no scene graph.
- Test-time optimization, so offline only; no incremental or single-image update.
- Struggles with multiple identical or symmetric shapes (authors' limitation), which is exactly the case for small repeated objects.
- Trained on ShapeNet-style furniture shapes; small objects are not addressed.
- 3RScan rather than ScanNet++.
