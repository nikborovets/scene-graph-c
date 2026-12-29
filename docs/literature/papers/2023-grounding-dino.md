---
title: "Grounding DINO: Marrying DINO with Grounded Pre-Training for Open-Set Object Detection"
authors: "Shilong Liu et al."
year: 2023
venue: "ECCV 2024"
arxiv_id: "2303.05499"
url: "https://arxiv.org/html/2303.05499"
code_url: "https://github.com/IDEA-Research/GroundingDINO"
read_depth: abstract+skim
relevance: 3
stages: [segmentation]
---

## Summary
Grounding DINO turns the closed-set DINO transformer detector into an open-set detector that takes free text (category names or referring expressions) and returns boxes with matched phrases. It fuses language and vision at three places in the network and is pre-trained on detection, grounding and caption data. It is the usual text-to-box front end for SAM-style segmenters.

## Method
- Feature enhancer in the neck: self-attention plus image-to-text and text-to-image cross-attention.
- Language-guided query selection: decoder queries are initialised from image features most similar to the text.
- Cross-modality decoder with image and text cross-attention layers.
- Sub-sentence level text features, which stop unrelated category words from attending to each other when many categories are packed into one prompt.
- BERT text backbone, 900 queries, maximum 256 text tokens; Swin-T and Swin-L variants.

## Reported results
Zero-shot COCO: 52.5 AP (abstract) without COCO training images; ODinW zero-shot mean 26.1 AP (abstract). On LVIS minival zero-shot the Swin-T model gets 25.6 AP (27.4 with caption data) with rare-class AP 14.4 to 18.1, while Swin-L gets 33.9 AP. The authors observe weaker rare-category AP than GLIP. Referring-expression results (RefCOCO/+/g) are reported but I did not read them closely.

## What we can take
- Segmentation stage: detector half of the Grounding DINO + SAM 2.1 baseline. Prompts are lists of class names (the repo's demo separates them with periods); box and text thresholds control precision and must be tuned on small objects.
- Small-object behaviour: the paper reports that rare long-tail classes are a weakness, a warning for tiny items such as keys or remotes; the 900-query ablation suggests more queries help rare classes only marginally.
- The sub-sentence prompt design supports querying several object classes in one call, which saves compute per frame.
- It supplies the box prompts that SAM 2 needs; boxes can also be used as a cheap 2D filter before lifting.

## Limitations / differences from our setting
- Detector only: it produces no masks, so a second model is needed (the authors say it cannot do segmentation tasks).
- Authors report false positives in some cases and less training data than the largest GLIP models.
- Evaluated on COCO, LVIS and ODinW, not on indoor small-object scenes; no ScanNet++ results.
- Prompt-length limit of 256 tokens restricts the number of class names per call.
- Published at ECCV 2024 (Springer LNCS proceedings, ECVA poster page); the year 2023 in the filename and metadata is the arXiv first-submission year.
