---
title: "Indoor Segmentation and Support Inference from RGBD Images"
authors: "Silberman et al."
year: 2012
venue: "ECCV 2012"
arxiv_id: ""
url: "https://link.springer.com/chapter/10.1007/978-3-642-33715-4_54"
code_url: ""
read_depth: full
relevance: 3
stages: [relations, evaluation]
---

## Summary
The paper parses a single Kinect RGB-D image of a typical, messy indoor room into floor, walls, supporting surfaces and object regions, and infers for each region which other region physically supports it. It introduces the NYU Depth v2 dataset (1449 RGB-D images, 464 scenes) with manually annotated support relations, and shows that combining physical constraints with statistical priors on support beats simple rules. It is the classical root of "object X is on / against surface Y" reasoning in RGB-D.

## Method
- Hierarchical segmentation using RGB and depth cues, after aligning the point cloud to the room axes (floor orientation estimated from the 3D data).
- Every region gets a structure class (ground, furniture, prop, structure) and a support label: supported from below (cup on table), from behind (picture on wall), by a hidden region, or ground.
- Joint MAP inference over support, support type and structure class, written as an integer program; the authors solve an LP relaxation (duality gap 0 in 1394 of 1449 images) and round it.
- Terms: logistic-regression support classifier on geometric (proximity, containment on the ground plane), shape and location features; support consistency (supporter and supported must be close); transition prior between structure classes; "every non-ground region must be supported".
- Baselines: Image Plane Rules (region directly below) and Structure Class Rules (props get the region beneath them, furniture gets the floor).

## Reported results
Evaluated on the new 1449-image set. Hierarchical segmentation weighted score (read from Table 1): RGB only 52.5, depth only 55.9, RGBD 62.7. Support accuracy (Table 2), type-aware, ground-truth regions: image-plane rules 50.7, structure-class rules 57.7, support classifier 63.4, full model 72.6. With bottom-up segmented regions the full model reaches 54.5 type-aware against 41.4 for structure-class rules. The authors note that the simple rule baselines are strong when regions are clean but fail on occlusion and on support type. Dataset statistics: 35,064 object instances over 894 classes.

## What we can take
- [relations] Justification and a baseline for a rule-based on/in anchor assignment: restrict anchors to large supporting surfaces, require geometric proximity (object bottom close to the anchor top plane, overlap of footprints projected on the ground plane), and use a class prior (mugs on tables, rarely on walls). Their "structure class" idea maps to our anchor classes (table, desk, shelf, counter...).
- [relations] Their finding that the rules are decent on clean regions but degrade with segmentation errors tells us to report anchor accuracy separately for GT-mask and predicted-mask inputs.
- [evaluation] Metric template: support correct if the predicted supporter matches, reported type-agnostic and type-aware (our on vs in).
- Gravity-aligned reasoning (floor normal) is cheap with ScanNet++ poses.

## Limitations / differences from our setting
- Single-image Kinect v1 scenes, no multi-view fusion or incremental graph; rooms from 464 scenes of lower resolution.
- No "in" (containment) relation, only below/behind support; objects are labelled at a coarse level and not specifically small.
- Hand-engineered features and an LP solver; far heavier than needed for our threshold rules.
- Note: the PDF read was the ECCV submission-format version; the abstract and venue were checked on the Springer chapter page (ECCV 2012, LNCS 7576). Dataset page: cs.nyu.edu/~silberman/datasets/nyu_depth_v2.html (from the paper).
