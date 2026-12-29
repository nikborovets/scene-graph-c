---
title: "Lifelong small-object navigation in changing object layouts: a benchmark and method"
authors: "Jiagan Huang et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2610.10125"
url: "https://arxiv.org/pdf/2610.10125"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [association, relations, evaluation]
---

## Summary
The paper defines Lifelong Small-object Navigation in Changing Object Layouts (LiSoNav-COL), where a robot with empty memory finds small household objects across a sequence of tasks while some objects are moved. It adds the LiSoNav-Eval benchmark and a method, IVAM-Nav, which inspects supporting surfaces from several viewpoints and anchors memory to those viewpoints so stale entries can be revalidated.

## Method
- IVAM-Nav detects supporting surfaces (YOLO-World + SAM-L), samples viewpoints around a selected surface, and describes surface and surroundings with a VLM (Qwen3-VL).
- Memory is a graph of viewpoint, surface and object nodes with text embeddings; viewpoints observing the same surface are linked.
- On a new observation the stored description is compared with the current one; an inconsistency triggers re-observation and memory update.
- Benchmark built in HM3D scenes with object placements sampled on supporting surfaces; the relocated target is often placed in the same region within 5 m.

## Reported results
LiSoNav-Eval has 145 sequences, 28 HM3D scenes, 500 episodes, 1,199 subtasks, 45 small-object categories, 82 instances, 45.45% of subtasks involving relocated targets (read in the paper). IVAM-Nav reports overall SR 33.4% and SPL 18.4%. Ablations show that removing memory update gives the largest SR drop. Analysis tables split results by object size (small = bounding-box volume under 1 L), relocation distance and environment scale; the text states most methods do worse on smaller objects and longer relocation distances.

## What we can take
- [evaluation] Argument and precedent for reporting the update benchmark per object size and per class, and separating unchanged from relocated objects.
- [relations] Confirms that attaching small objects to supporting surfaces is a common strategy; anchor-level memory makes revalidation local.
- [association] The idea of comparing a stored description with a fresh observation to detect that an object is gone is relevant to the stretch VLM-verification stage (Qwen3-VL is already used here for such calls).

## Limitations / differences from our setting
- Navigation in simulation with success rate and SPL, not 3D insertion accuracy.
- Objects are 3D-asset placements in HM3D, not real LiDAR scans, and detection difficulty differs from ScanNet++.
- The paper says code and data are available, but the link was not resolvable from the PDF text, so no code URL is given.
- Only abstract and the experiment text were skimmed; numbers other than those above were not checked.
