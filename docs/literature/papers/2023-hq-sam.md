---
title: "Segment Anything in High Quality"
authors: "Ke et al."
year: 2023
venue: "NeurIPS 2023"
arxiv_id: "2306.01567"
url: "https://arxiv.org/abs/2306.01567"
code_url: "https://github.com/SysCV/SAM-HQ"
read_depth: full
relevance: 3
stages: [segmentation, cleaning, lifting]
---

## Summary
SAM's masks are often coarse at object boundaries, especially for thin or intricate structures. HQ-SAM adds a small learnable High-Quality Output Token and a fused feature map to the frozen SAM, trained on only 44K fine-grained masks, so that it predicts sharper boundaries while keeping SAM's prompting and zero-shot behaviour. Overhead is below 0.5% extra parameters.

## Method
- A new HQ-Output Token is concatenated to SAM's output and prompt tokens and passes through SAM's frozen mask decoder; a new three-layer MLP turns it into mask weights.
- Global-local feature fusion: early-layer ViT features (edges), final-layer ViT features (context) and the decoder mask feature are fused at 256x256.
- At inference the logits of SAM's own mask and of the HQ mask are summed, then upsampled to 1024x1024.
- Training on HQSeg-44K (six fine-grained datasets); prompts are boxes, points and noised coarse masks; 4 hours on 8 RTX 3090 GPUs; only about 5M parameters are trained (SAM-L 1191M).

## Reported results
Evaluated on 10 segmentation datasets (8 zero-shot), with boundary metrics (mBIoU, boundary AP) in addition to mask IoU. From the tables I read: on four fine-grained datasets with ViT-L, mIoU/mBIoU go from 79.5/71.1 (SAM) to 89.1/81.8 (HQ-SAM). On COCO with a detector's boxes, AP rises from 48.5 to 49.5 and boundary AP from 33.3 to 34.4, but small-object AP is flat (34.1 vs 33.9). Inference speed 4.8 FPS vs 5.0 for SAM-L. Grounded-HQ-SAM (Grounding DINO boxes plus HQ-SAM) reached 49.6 mean AP on the SGinW zero-shot track.

## What we can take
- [segmentation] A drop-in ablation: replace SAM with HQ-SAM in the Grounding DINO + SAM pipeline (the authors already built Grounded-HQ-SAM) and measure mask-edge quality and downstream centroid error.
- [cleaning] Sharper masks reduce background points pulled onto the object after back-projection; compare "HQ mask + no erosion" against "SAM mask + erosion + DBSCAN" as an ablation of the cleaning stage.
- [lifting] Use boundary IoU (not only IoU) as a diagnostic for lifted-point quality of small objects.

## Limitations / differences from our setting
- Built on the original SAM; it is not shown to work with SAM 2.1 or SAM 3, so it applies only to the Grounding DINO + SAM branch (HQ variants of SAM 2 were not checked here).
- Gains concentrate on thin, intricate objects and boundary metrics; COCO small-object AP does not improve, so benefits for small household items are unproven.
- Images are resized to 1024x1024 by SAM, which limits boundary precision for objects of a few tens of pixels in our 1920x1440 frames.
- Not an RGB-D method; ignores depth edges, which are the main error source in iPhone LiDAR lifting.
