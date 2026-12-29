---
title: "RelWitness: Open-Vocabulary 3D Scene Graph Generation with Visual-Geometric Relation Witnesses"
authors: "Minh Anh Nguyen et al."
year: 2026
venue: "arXiv preprint"
arxiv_id: "2605.20823"
url: "https://arxiv.org/html/2605.20823"
code_url: ""
read_depth: abstract+skim
relevance: 1
stages: [relations]
---

## Summary
RelWitness proposes to verify scene-graph relations with "relation witnesses", concrete visual-geometric cues in posed RGB-D data. Support needs contact plus vertical ordering, containment needs enclosure, proximity needs metric closeness. The witness verifier sorts unannotated candidate relations into missing positives, reliable negatives and uncertain cases, and a positive-unlabeled loss trains on that split.

IMPORTANT CAVEAT: the arXiv abstract itself states that the experiments are "simulated manuscript-planning" runs and that all numerical results are planning values that must be replaced by reproduced measurements. The results should not be cited as evidence.

## Method
- Witness families per relation type: support, containment, proximity, orientation, and multi-view persistence.
- Verifier scores RGB, depth, reconstructed 3D geometry, role consistency and object-prior null tests.
- Three-way memory (verified positives, reliable negatives, uncertain) with a momentum teacher.
- Witness-consistent decoding to drop redundant relation phrases; an RGB-D audit protocol with human annotators.

## Reported results
Evaluated (by the paper's own description, in simulation) on 3DSSG/3RScan and ScanNet-derived open-vocabulary splits. No numbers are quoted here because the authors label them as planning values, not measurements.

## What we can take
- The conceptual rules for our [relations] stage are usable without trusting the numbers: "on" = contact between object bottom and anchor top surface plus object above anchor; "in" = object enclosed by the anchor's extent (shelf/cabinet interior), with multi-view persistence as a filter.
- Suggests that relation decisions should be accepted only when the geometric evidence is present, and left "uncertain" otherwise; this fits a VLM-verification stretch step.

## Limitations / differences from our setting
- No reproduced results, no code, no venue; treat as an idea source only.
- The paper states (in its simulated planning results, so only as an expectation) that noisy masks lower witness precision and that small contact regions are hard, which is our setting.
- It targets relation classification on 3RScan-like scans, not insertion of small objects into an existing hierarchical graph.
