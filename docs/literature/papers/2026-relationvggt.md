---
title: "RelationVGGT: Visual Geometry Transformers for 3D Spatial Relation Segmentation"
authors: "Kim et al."
year: 2026
venue: "NeurIPS 2026 (poster; as stated in the arXiv comment)"
arxiv_id: "2610.00970"
url: "https://arxiv.org/html/2610.00970"
code_url: "https://github.com/minsu1206/RelationVGGT"
read_depth: abstract+skim
relevance: 2
stages: [relations, evaluation]
---

## Summary
RelationVGGT segments, across several unposed views, the object that stands in a given relation (e.g. "resting on") to a subject marked in one reference view. It fuses DINOv2 semantic features with Pi3 geometry features and a relation transformer. For us the most useful part is the automatic ScanNet++ relation annotation pipeline, which filters VLM-proposed relations by multi-view agreement and 3D geometry.

## Method
- Input: multi-view images without poses, a subject mask in one view, and a relation text query; output is a per-view mask of the target.
- Frozen DINOv2 and Pi3 features are mixed; a small relation transformer alternates subject-conditioned cross-attention with multi-view self-attention; a DPT-style decoder gives pixel-level relation maps scored against a text embedding.
- Annotation pipeline on ScanNet++: instance masks are projected into posed frames; Qwen3-VL-8B (with Set-of-Mark prompting) proposes directed relations per frame; a relation is kept only if at least 3 frames agree; pairs with non-overlapping 3D boxes and distant centroids are rejected; an LLM rephrases predicates.
- Relation families include support-contact (on, resting-on, mounted-on), topology (inside, contains), vertical, proximity.

## Reported results
Read in the arXiv HTML. Benchmarks are small, manually annotated query sets on ScanNet++, LERF and Replica (119 queries in total, 28 predicates). Average mIoU is 0.382 for RelationVGGT against 0.303 for RelationField; on ScanNet++ 0.445 against 0.307. A human audit of 25 scenes (4,695 proposals) showed the filtering raised precision of VLM relation proposals from 36.4% to 67.2%, while keeping only 28.5% of correct ones.

## What we can take
- [relations] Evidence that raw VLM relation proposals on ScanNet++ are only about 36% precise, so a Qwen3-VL-8B relation check in our stretch stage needs filtering.
- [relations] The recipe (multi-frame voting plus a 3D geometric sanity check) fits our on/in anchor assignment: a vote across views and a bbox-overlap/centroid-distance test.
- [evaluation] Shows how to audit relation labels by hand on a small number of scenes.

## Limitations / differences from our setting
- Task is relation-conditioned segmentation, not scene-graph insertion; no object-size focus.
- Pose-free feed-forward setting; we have GT or ARKit poses.
- Evaluation sets are tiny (40 ScanNet++ queries); the code repository was not inspected.
- Training uses 900 ScanNet++ scenes and H200 GPUs; not reproducible in our compute budget. Only the arXiv HTML was read (first ~100k characters), not the appendix.
