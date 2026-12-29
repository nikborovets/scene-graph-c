---
title: "The Cost of Omission: How Missing Class Names Degrade Open-Vocabulary Detection"
authors: "Zhang et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2611.38083"
url: "https://arxiv.org/html/2611.38083"
code_url: ""
read_depth: abstract+skim
relevance: 2
stages: [segmentation]
---

## Summary
Open-vocabulary detectors are usually evaluated with the full class list, but users often prompt with only a few classes. The paper shows that shortening the list hurts text-fusion detectors, because names of other objects present in the image help recognition, and proposes NoM, a training-free method that adds image-proposed scene names to the prompt but reports only the queried classes. Code is announced as "will be made publicly available"; no link found.

## Method
- Scene nomination: frozen CLIP ranks the 1,203 LVIS names against the image and keeps the top eight.
- Query-relative screening: remove names related to any queried class (WordNet-based rule).
- Condition-only readout: run the detector on query + proposed names, but score and report only the queried classes.
- Overhead stated as about 40 ms per image.

## Reported results
COCO val2017 with 8, 16 or 80 queried classes; transfer tests on LVIS, ODinW-13, M-OWODB. Per the paper: shortening to eight classes costs Grounding DINO-L up to 16.2 AP50 points; NoM recovers 79% (GD-L) and 66% (LLMDet-L) of the lost AP50. NoM slightly lowers results with a complete prompt (about -2.3 AP50 on GD-L). Skimmed the first part of the HTML only.

## What we can take
- [segmentation] Our per-scene small-object prompts are short lists, which is exactly the regime where Grounding DINO degrades. Design a prompt-list ablation: small-object-only list vs list extended with furniture names (table, shelf, bed...) that we need as anchors anyway.
- [segmentation] Detect anchors and small things in the same pass, and report only the classes needed downstream; this matches the "condition-only readout" idea.
- [evaluation] Report segmentation results per prompt-list configuration, since the list composition changes AP.

## Limitations / differences from our setting
- Evaluated on COCO-style 2D detection with boxes, not masks or indoor small objects; results depend on the checkpoint.
- No code yet, and NoM was tested on Grounding DINO/LLMDet, not SAM 3.
- Findings were read only in part; treat the conclusions as hypotheses for our ablation.
