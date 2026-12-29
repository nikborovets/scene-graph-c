---
title: "3D Scene Graphs: Open Challenges and Future Directions"
authors: "Rotondi et al."
year: 2026
venue: "arXiv preprint (invited article for Annual Review of Control, Robotics, and Autonomous Systems, Vol. 10, per arXiv comment)"
arxiv_id: "2606.19383"
url: "https://arxiv.org/abs/2606.19383"
code_url: ""
read_depth: abstract
relevance: 1
stages: [graph]
---

## Summary
A survey that formalises 3D scene graphs under one definition and compares the modelling choices of existing work: node and edge attributes, hierarchical structure, dynamic scenes and affordance-aware extensions. It then reviews how graphs are built from raw sensor data, and how they are used and evaluated, from intrinsic graph quality to task-level performance. A companion website (https://3dscenegraphs.com/) organises the surveyed content.

## Method
- Not a method paper. Sections (from the abstract): common formalisation; construction pipelines; downstream applications and evaluation strategies; open challenges.

## Reported results
None; this is a survey. Only the abstract was read, so no statement about its contents beyond the abstract is made here.

## What we can take
- [graph] A recent citation for related-work framing of the place/room/anchor/thing hierarchy and dynamic scene graphs.
- [graph] The terminology and evaluation taxonomy may help justify our controlled update benchmark (remove nodes, re-insert them) as an intrinsic graph-quality test.
- The companion website could serve as a reading list for further papers.

## Limitations / differences from our setting
- Broad survey with no small-object or ScanNet++-specific analysis (not verified beyond the abstract).
- Full text not read; check the sections on dynamic graphs and evaluation before citing specific claims.
