---
title: "Detector Confidence Signals Presence Rather Than Occlusion in Cluttered Manipulation"
authors: "Yuanzhi He"
year: 2026
venue: "IEEE MSN 2026 (accepted, per the paper and arXiv comment)"
arxiv_id: "2607.13361"
url: "https://arxiv.org/pdf/2607.13361"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [segmentation, fusion]
---

## Summary
The study checks whether an open-vocabulary detector's confidence tracks how visible a named target really is, using a geometry oracle (pixel count from a ground-truth segmentation render). In controlled clutter, Grounding DINO confidence stays almost flat while the target disappears, because it fires on same-category distractors; OWLv2 and SAM 3 keep a positive correlation with visibility, but all three lose the intended instance under heavy occlusion.

## Method
- LIBERO scenes with one target and 3 to 12 distractors arranged as a wall (occluding) or a ring (not occluding); 24 candidate views on a hemisphere.
- Detectors: Grounding DINO tiny/base, OWLv2, SAM 3 (ViT-L, presence score), public checkpoints.
- A detection counts as on-target if mask or box overlap with the true target exceeds 0.5.
- Extra checks in ManiSkill 3 (300 layouts) and on DAVIS-2017 video; a 40-scene localization test back-projects the SAM 3 mask through metric depth and fuses the three highest-presence views.

## Reported results
From the abstract and method text: Grounding DINO confidence is nearly constant as visibility drops to one in eight; it reports a hidden target present in about nine of ten scenes; confidence understates the benefit of extra views (8 vs 88 percentage points); selecting and fusing views raises target localizability from 5% to 100% over 40 scenes; on DAVIS 99% of occluded frames still yield a detection and 94% of those miss the tracked target. Images are rendered at 224x224 or 256x256.

## What we can take
- [segmentation] Independent, if small-scale, evidence that raw detector scores are an unreliable per-instance signal: Grounding DINO confidence is uncorrelated with visibility, SAM 3 presence correlates weakly with it (0.25) but is at chance as an occluded-vs-visible gate (AUROC 0.46), and neither reliably lands on the intended instance under occlusion. Do not rely on a score threshold alone when comparing SAM 3 with Grounding DINO + SAM 2.1 in our segmentation ablation.
- [fusion] A score threshold alone is a weak per-view filter: same-class distractors (several cups or books in a room) can produce confident but wrong masks. Add geometric and multi-view consistency checks before merging detections.
- [evaluation] The "same-category distractor" failure should be examined in our per-class error analysis.

## Limitations / differences from our setting
- Tabletop simulation with low-resolution renders and household food items; no ScanNet++ data, no small-object lifting to room-scale 3D.
- It evaluates confidence as a visibility signal, not mask quality, and does not compare SAM 3 with Grounding DINO + SAM 2.1 end to end.
- Single-author conference paper (8 pages); no code link found; we did not verify the numbers beyond the text read.
