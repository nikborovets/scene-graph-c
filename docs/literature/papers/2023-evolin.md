---
title: "EVOLIN Benchmark: Evaluation of Line Detection and Association"
authors: "Ivanov et al."
year: 2023
venue: "arXiv preprint"
arxiv_id: "2303.05162"
url: "https://arxiv.org/abs/2303.05162"
code_url: "https://prime-slam.github.io/evolin/"
read_depth: abstract+skim
relevance: 1
stages: [evaluation]
---

## Summary
EVOLIN is a benchmark for visual line features in a SLAM front end. It evaluates each stage separately (line detection, line association across frames, and the resulting pose error) on SLAM datasets that the authors annotated with lines. It is only loosely related to our task and is useful mainly as an example of staged evaluation.

## Method
- Hand-annotated line segments on ICL-NUIM and TUM RGB-D frames, with depth, intrinsics and GT poses available.
- Detection metrics: precision, recall, F-score, average precision, plus repeatability.
- Association metrics: precision and recall of cross-frame matches.
- Downstream metric: pose error when aligning frame pairs with different detector and associator combinations.
- Compares 17 line detectors and 5 association methods (counts from the abstract); the code is packaged on the project page.

## Reported results
Per the paper's discussion, several neural detectors (e.g. HAWP, F-Clip, LETR) clearly outperform hand-crafted ones (LSD, ELSED) on detection metrics, while hand-crafted detectors do well on repeatability, probably because neural line segments are displaced from the true lines. Classical detectors (e.g. EDLines, FLD) run much faster than most neural ones, with M-LSD an exception among fast neural detectors. I did not copy per-method numbers.

## What we can take
- [evaluation] Reporting detection, association and the end task as separate layers. For us: segmentation quality, then fusion/association across views, then final graph insertion, so that errors can be attributed to a stage.
- [evaluation] Timing reported alongside accuracy; useful when comparing SAM 3 against Grounding DINO + SAM 2.1.

## Limitations / differences from our setting
Line features for SLAM, not objects. Different datasets and no scene graph. Venue not confirmed from a paper page (arXiv comment has none), so listed as preprint.
