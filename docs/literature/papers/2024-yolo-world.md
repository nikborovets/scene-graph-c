---
title: "YOLO-World: Real-Time Open-Vocabulary Object Detection"
authors: "Tianheng Cheng et al."
year: 2024
venue: "CVPR 2024"
arxiv_id: "2401.17270"
url: "https://arxiv.org/abs/2401.17270"
code_url: "https://github.com/AILab-CVC/YOLO-World"
read_depth: abstract+skim
relevance: 3
stages: [segmentation]
---

## Summary
YOLO-World adds open-vocabulary detection to a YOLO detector by fusing CLIP text embeddings with image features and pre-training on detection, grounding and image-text data. Its selling point is speed: the abstract reports 35.4 AP at 52.0 FPS on a V100 on LVIS, outperforming many state-of-the-art methods in accuracy and speed. Venue (CVPR 2024) is confirmed by the official GitHub README ("accepted by CVPR 2024") and the CVF open-access page.

## Method
- YOLOv8 backbone plus a frozen CLIP text encoder.
- RepVL-PAN: text-guided feature fusion and image-pooling attention that updates text embeddings.
- Region-text contrastive loss over unified detection, grounding and image-text data.
- "Prompt-then-detect": the vocabulary is encoded once offline and re-parameterized into the weights, so the text encoder is not needed at inference.
- Segmentation is added by fine-tuning on data with mask annotations (COCO or LVIS-base), either the segmentation head only or all modules; it is not a mask output out of the box. Head-only fine-tuning keeps the zero-shot ability to some degree, per the paper.

## Reported results
Evaluated on LVIS (zero-shot, with S/M/L model sizes), plus COCO and fine-tuned instance segmentation. The only numbers we rely on are those in the abstract: 35.4 AP, 52.0 FPS on V100 (L model). We skimmed the other tables through a fetched summary and do not quote them.

## What we can take
- [segmentation] A documented reason for exclusion from the comparison: the planned pair (SAM 3 with text prompts; Grounding DINO + SAM 2.1) both give masks, while YOLO-World gives boxes, and masks need a second model or fine-tuning. Real-time speed is not needed for offline ScanNet++ frames.
- It could appear as a "fast box proposer" ablation if time allows; it is a natural baseline to mention in related work.
- Grounding DINO 1.5 (the successor of our detector, arXiv 2405.10300) appears to be offered through an API (the official repo is named Grounding-DINO-1.5-API); we did not check licensing in detail.

## Limitations / differences from our setting
- LVIS-style categories are mostly mid-sized objects; no evaluation on small indoor objects in 1920x1440 frames, where its speed-oriented backbone and input resolution may hurt.
- Boxes only out of the box; fine-tuning all modules may reduce open-vocabulary ability (the paper reports a 0.6 box APr drop for the L model).
- The GitHub README shows a GPLv3 badge and mentions separate business licensing; weights were not checked. The README also lists higher-resolution (1280x1280) variants claimed to help small objects; not verified by us.
