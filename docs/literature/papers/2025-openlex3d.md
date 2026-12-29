---
title: "OpenLex3D: A Tiered Evaluation Benchmark for Open-Vocabulary 3D Scene Representations"
authors: "Kassab et al."
year: 2025
venue: "NeurIPS 2025"
arxiv_id: "2503.19764"
url: "https://arxiv.org/html/2503.19764"
code_url: "https://github.com/openlex3d/openlex3d"
read_depth: full
relevance: 3
stages: [evaluation]
---

## Summary
OpenLex3D provides new open-vocabulary label annotations for Replica, ScanNet++ and HM3D scenes. Instead of one correct label per object, each object gets tiers of acceptable labels (synonyms, depictions, visually similar, clutter). It defines open-set segmentation and object retrieval tasks and shows that no existing method does well on both.

## Method
- ScanNet++ part: eight scenes (e.g. 0a76e06478, 1f7cbbdde1, fd361ab85f) annotated by four annotators using projected crops and SAM masks; 3,812 labelled objects overall across datasets.
- Tiered segmentation: Top-N frequency of predictions per tier, with each object's point count normalised by object size so large objects do not dominate.
- Set-ranking metric checks that synonyms rank above depictions and look-alikes.
- Retrieval: AP at IoU 0.25 and 0.5 plus mAP over 0.5-0.95, with template queries.
- Evaluated: ConceptGraphs, HOV-SG, Kassab2024, OpenMask3D, ConceptFusion, OpenScene.

## Reported results
Per-method results are reported per dataset. Stated facts: ConceptGraphs with GPT captions is best on synonym frequency; OpenScene and Kassab2024 are best on depiction / visually-similar tiers; retrieval AP is low everywhere (OpenMask3D with NMS leads on ScanNet++ with 4.00% mAP, 6.90% AP50, 10.34% AP25 in Table 4).

## What we can take
- Size-normalised per-object scoring is a good template for scoring small objects fairly [evaluation].
- Tiered label acceptance (synonym = correct) could replace exact class match in our precision/recall, since "mug" vs "cup" should not count as a miss [evaluation].
- The ScanNet++ scenes and masks are usable as a cross-check of our segmentation prompts [segmentation].
- Their retrieval IoU thresholds (0.25/0.5) give a reference for 3D matching tolerance [association].

## Limitations / differences from our setting
- Only eight ScanNet++ scenes; labels follow original dataset segments, so small parts (handles, cushions) are often missing.
- Evaluates 3D representations built by other methods, not insertion into an existing scene graph.
- Retrieval queries come from a simple template, and many queries fail to match any prediction at IoU 0.25.
