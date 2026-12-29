---
title: "Fantastic Tractor-Dogs and How Not to Find Them With Open-Vocabulary Detectors"
authors: "Ruis et al."
year: 2026
venue: "ICLR 2026"
arxiv_id: ""
url: "https://iclr.cc/virtual/2026/poster/10007873"
code_url: ""
read_depth: abstract
relevance: 2
stages: [segmentation]
---

## Summary
Authors: Frank Ruis, Gertjan J. Burghouts, Hugo J. Kuijf (poster page). The paper shows that open-vocabulary detectors such as Grounding DINO and LLMDet often output confident false positives on images that contain none of the prompted objects, a failure that COCO and LVIS rarely expose. It traces the cause to the vision-language fusion layers and proposes a training-free fix: appending attention sink tokens to the text prompt. Only the poster page abstract was read; no arXiv version or code link was found there (an OpenReview forum is linked: https://openreview.net/forum?id=jUuXNrG7wh).

## Method
- Diagnosis: early-fusion detectors spread irrelevant class information into image features when the prompted object is absent.
- Fix: add attention sink tokens to the text prompt to redirect spurious attention; no retraining.
- Evaluated on six early-fusion models.

## Reported results
Abstract states improvements on all six models tested, in some cases more than 5x LVIS AP at a 0.01 false-positive rate. Details were not read.

## What we can take
- [segmentation] In our pipeline each frame sees only a few of the small-object prompts, so most prompts are absent in most frames. Expect Grounding DINO to hallucinate boxes (and SAM to mask them). Measure false positives on frames without the target.
- [fusion]/[association] Multi-view consistency (an object must be seen in several views) and a CLIP/score filter are complementary safeguards against such hallucinated detections.
- If we use Grounding DINO + SAM 2.1, the attention-sink prompt trick is a cheap candidate ablation once the details are read.

## Limitations / differences from our setting
- Abstract only; the exact sink-token recipe and numbers are unverified.
- Focus on 2D detection benchmarks (LVIS), not indoor scans or small objects; says nothing about SAM 3, which has its own presence handling.
- No code link found, so reproduction cost is unknown.
