---
title: "Alpha-CLIP: A CLIP Model Focusing on Wherever You Want"
authors: "Sun et al."
year: 2023
venue: "CVPR 2024"
arxiv_id: "2312.03818"
url: "https://arxiv.org/abs/2312.03818"
code_url: "https://github.com/SunzeY/AlphaCLIP"
read_depth: full
relevance: 3
stages: [association, segmentation]
---

## Summary
Alpha-CLIP adds an extra alpha-channel input to the CLIP image encoder, so a mask (or box/point) tells the model which region to emphasise while the whole image remains visible. It is fine-tuned on millions of region-text pairs produced with SAM and captioning models, and it keeps CLIP's output space so it can replace CLIP in existing systems.

## Method
- A parallel "Alpha Conv" layer next to the first RGB patch-embedding conv, weights initialised to zero, so the starting model equals CLIP.
- Fine-tune only the image encoder (text encoder frozen), with a lower learning rate for later transformer blocks; occasionally train on plain image-text pairs with alpha set to all ones to keep global recognition.
- Data: two pipelines. (1) GRIT box-text pairs (GRIT-20m for the ImageNet zero-shot model) with SAM turning each box into a mask; (2) ImageNet classification pipeline: SAM masks scored by CLIP, top-ranked masks kept, captions made with BLIP-2 on the object over a white background. The 460k ImageNet pairs are combined with GRIT data for the other tasks.
- Compared with cropping, masking pixels, and red-circle prompts.

## Reported results
Zero-shot classification on ImageNet-S (ViT-L/14, top-1): CLIP 73.48, MaskCLIP-style baseline 77.04, Alpha-CLIP with the mask 77.41; with a box 75.62; with an all-ones alpha it stays on par with CLIP (73.37). Also evaluated on zero-shot referring expression comprehension (RefCOCO family), region-level captioning/VQA through MLLMs, open-vocabulary detection data engines, and 2D/3D generation. Retrieval or re-identification of instances was not evaluated.

## What we can take
- [association] A candidate embedding for the visual term of node matching: feed the full frame plus the SAM mask as alpha, instead of a tight crop that is mostly background for tiny objects. The authors report that cropping hurt in their REC experiment.
- [association] Because the output space equals CLIP's, class-text prompts and existing CLIP node embeddings remain comparable; an A/B test crop-CLIP vs Alpha-CLIP is cheap.
- [segmentation] Possible secondary use: re-score open-vocabulary masks by text similarity to reject false positives from SAM/Grounding DINO.

## Limitations / differences from our setting
- The authors say the low input resolution inherited from CLIP hinders recognition of small objects, which is exactly our regime; they also say it cannot focus on multiple objects or model relationships between objects.
- Trained for semantic region recognition, not instance discrimination: two similar mugs may still collide, so it should be compared with DINOv2 features.
- Venue (CVPR 2024) confirmed on the CVF open-access page (openaccess.thecvf.com, CVPR 2024) and the repository README.
