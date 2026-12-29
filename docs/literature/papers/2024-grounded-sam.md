---
title: "Grounded SAM: Assembling Open-World Models for Diverse Visual Tasks"
authors: "Ren et al."
year: 2024
venue: "arXiv preprint"
arxiv_id: "2401.14159"
url: "https://arxiv.org/html/2401.14159"
code_url: "https://github.com/IDEA-Research/Grounded-Segment-Anything"
read_depth: abstract+skim
relevance: 3
stages: [segmentation]
---

## Summary
Grounded SAM chains an open-set text-conditioned detector (Grounding DINO) with a promptable segmenter (SAM): the text prompt yields boxes, the boxes become SAM prompts, and SAM returns masks. The report shows that this modular recipe gives open-vocabulary segmentation and can be combined with other models (tagging, inpainting, 3D human motion) for annotation and editing.

## Method
- Stage 1: Grounding DINO takes image + text phrase and outputs boxes for matching regions.
- Stage 2: each box is passed to SAM as a box prompt to get a mask.
- Optional extra modules (Recognize Anything tags, Stable Diffusion, OSX) are chained on top for other tasks.
- No training; the models are used as released.

## Reported results
Zero-shot SegInW (Segmentation in the Wild, 25 datasets) is the only quantitative benchmark. The abstract and Table 1 give 48.7 mean AP for Grounding DINO-Base + SAM-Huge; the Large + Huge combination is listed lower (46.0; the 48.7 row is marked as tested by the SAM-HQ team). Other applications are shown only qualitatively. Skimmed the HTML version, not the full paper.

## What we can take
- [segmentation] This is the exact "Grounding DINO + SAM" baseline to compare against SAM 3 with text prompts. In our setup the box-then-mask split gives us a place to inspect and filter boxes (score threshold, size, anchor-class exclusion) before masking.
- [segmentation] Implementation: the official repo has ready scripts, so the baseline is cheap to run per frame; SAM 2.1 can replace SAM in the second stage.
- Failure analysis: errors can be attributed to the detector (missing/wrong box) vs the segmenter (bad mask), which helps the segmentation-model comparison.

## Limitations / differences from our setting
- Technical report; the only benchmark is SegInW, with no small-object or indoor-scan evaluation.
- Two separate models means two forward passes per image, and the Grounding DINO box is the bottleneck for small objects (a missed box means no mask).
- No guidance on thresholds; SAM (not SAM 2.1) is used. Single images only, no temporal or 3D handling.
