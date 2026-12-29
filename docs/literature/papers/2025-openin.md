---
title: "OpenIN: Open-Vocabulary Instance-Oriented Navigation in Dynamic Domestic Environments"
authors: "Yujie Tang et al."
year: 2025
venue: "arXiv preprint"
arxiv_id: "2501.04279"
url: "https://arxiv.org/html/2501.04279"
code_url: ""
read_depth: abstract+skim
relevance: 3
stages: [relations, association, graph]
---

## Summary
OpenIN targets robots that must find specific instances of everyday items (cups, books) whose positions change. It builds an open-vocabulary Carrier-Relationship Scene Graph (CRSG) in which small "carried" objects are attached to "carrier" furniture, and updates those attachments while the robot moves. Navigation is then framed as a Markov decision process over carriers to explore and candidate targets to visit.

## Method
- Instance map: every object keeps a CLIP feature, captions and a sentence-embedding text feature.
- Carrier layer: objects are scored against a "furniture that holds objects" text query, passed to an LLM (GPT-4o), then filtered by size and ground contact.
- Carried layer: a non-carrier object is assigned to a carrier using size, distance and x-y-z overlap criteria (hand-set thresholds).
- Update: new carriers are matched to stored ones by size, centre distance and text similarity. Carried objects are added, removed or kept by the same criteria. A carrier seen without its expected object triggers removal of that candidate. Partially observed carriers are guarded by a point-cloud distance check.
- Navigation policy: ranks candidates by text similarity, distance, depth confidence and room; otherwise an LLM picks the most likely carrier.

## Reported results
Evaluated in Habitat on Gibson scenes (offline map queries and long multi-object navigation sequences) plus one real-robot demonstration. Offline queries: 82.4% success versus 52.9% (ConceptGraph) and 43.5% (VLMaps) on 85 queries in 5 scenes. Ablations show that disabling graph updates removes the SPL gain over a sequence; the update ablation is only plotted, without numbers in the text.

## What we can take
- Direct template for [relations]: a "thing" is attached to an anchor via simple geometric criteria (the thing's dimensions, closest distance and overlap rate in x, y and z directions). Our anchor list (table, desk, shelf, ...) maps to their carrier layer.
- Anchor-first design: detect and keep carriers (large, ground-contact) stable, then attach small objects. Useful for [association] too: match anchors first, then things within an anchor.
- Add/remove/keep logic when an anchor is re-observed without the thing is a sound model for our remove-and-reinsert benchmark.
- Anchor-accuracy metric idea: correct carrier assignment.

## Limitations / differences from our setting
- Navigation-oriented; metrics are navigation success and SPL, not insertion precision/recall or centroid error.
- Depends on GPT-4o for carrier identification and goal checks (cost, external API).
- Hand-tuned thresholds; small evaluation (14-19 queries per scene); one real-world demo.
- Simulated Gibson scenes and a robot sensor stack, not ScanNet++ iPhone frames. Only "carried by" is modelled, with no explicit in/on distinction.
- The arXiv page notes substantial text overlap with arXiv:2409.18743; no venue confirmed. Project page https://openin-nav.github.io exists, but no code repository was found.
