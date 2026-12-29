---
title: "Vision language models are unreliable at trivial spatial cognition"
authors: "Khemlani et al."
year: 2025
venue: "arXiv preprint"
arxiv_id: "2504.16061"
url: "https://arxiv.org/html/2504.16061"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [relations]
---

## Summary
The paper builds TableTest, a synthetic benchmark of rendered 3D scenes with one to three objects placed side by side on a table, and tests whether VLMs can tell that one object is left of another. Accuracy changes sharply under logically equivalent rewordings of the question. The authors conclude that VLMs cannot be trusted for even trivial spatial relations without checking.

## Method
- Blender renders of Objaverse objects (64 chosen objects); all two-object configurations (4,032 images) and the three-object ones (about 250K).
- Eight prompt types: true/false, pick the correct relation, pick the relation that does not hold, yes/no disjunctions, fill-in-the-blank, and so on.
- Models: Idefics2-8B, InstructBLIP-Vicuna-7B and Llama 3.2-11B; text-only runs as a control.

## Reported results
Per-prompt accuracy ranged widely (about 0.12 to 1.00). In the true/false prompt Idefics2 scored 95%, Llama 3.2 86% and BLIP 50% (chance 50%). On the "select the relation that does not hold" prompt all three were below chance (38 to 44%). The models met a 90% adequacy bar on only 3 of 8 prompts with images. Source: arXiv HTML; the venue was not stated.

## What we can take
- [relations] Direct risk evidence for the Qwen3-VL-8B verification stage: query the VLM with several equivalent phrasings and require agreement, and report the VLM check as an add-on against the geometric on/in rule, not a replacement.
- Avoid negated phrasing ("which relation does not hold") in prompts.
- A small ablation (prompt wording sensitivity) could be a cheap extra experiment in the evaluation.

## Limitations / differences from our setting
- Synthetic renders, left/right relations only, not on/in support; older and smaller models than Qwen3-VL.
- Objects are large relative to the image and uncluttered; our objects are small and the scenes cluttered.
- Not peer-reviewed as far as we confirmed.
