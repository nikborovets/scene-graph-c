---
title: "Toward Open Room-Scale Scanning with Consumer LiDAR via Depth-Inertial Odometry"
authors: "Minsuk Jang"
year: 2026
venue: "arXiv preprint"
arxiv_id: "2611.30166"
url: "https://arxiv.org/pdf/2611.30166"
code_url: ""
read_depth: abstract+skim
relevance: 3
stages: [lifting, cleaning, evaluation]
---

## Summary
The paper builds Mobile-LIO, an open depth-inertial odometry pipeline for iPhone LiDAR that does not use ARKit poses, and tests it on ScanNet++ iPhone recordings. For us the useful part is not the odometry but the error budget: the author compares recorded iPhone depth with depth rendered from the laser-scanned mesh, binned by range, and measures how pose error and depth error each affect the fused map.

## Method
- Rendered depth from the laser mesh at the dataset poses is compared pixel by pixel with the recorded (ARKit-delivered) depth on 10 ScanNet++ scenes (3 held out, 7 development), 300 to 1,446 frames per scene, binned by recorded range.
- Mobile-LIO is a depth-inertial estimator (3 m range limit in the phone configuration, optional visual update); six open LiDAR-inertial estimators are run for comparison, explicitly not as a controlled ranking.
- Fused maps (0.25-4.0 m range, 2 cm voxels) are scored by point-to-triangle distance to the laser mesh.
- A controlled test on one scene swaps only the depth input (range-limited recorded depth, pixels filtered against the mesh, noise-free rendered depth).

## Reported results
Numbers below were read in the PDF. Median absolute depth error per scene was 0.9-2.2 cm at 0-1 m, 1.6-4.8 cm at 2-3 m, 2.9-10.3 cm at 4-5 m and 19.7-53.5 cm at 5-7 m; about 90% of the 14.2 million compared pixels lay within 3 m. The 90th percentile within 3 m was 3-32 cm, so there is a tail even at close range. Maps fused with the dataset poses lay a median 1.84-2.29 cm from the mesh (17-27% of points beyond 5 cm). Mobile-LIO maps lay 8-17 cm away. Mobile-LIO deviated 0.2-2.0 m from the ARKit-derived reference on seven scenes.

## What we can take
- [evaluation] A precedent and a protocol for our "iPhone depth vs mesh-rendered depth" comparison: render depth from the mesh at the frame poses and bin the error by range. Their per-range numbers are a prior to compare against.
- [cleaning] Evidence for a depth range cutoff (about 3-4 m) when back-projecting small objects; beyond 5 m errors reach tens of cm, larger than a small object. The paper itself notes that the effect of a range limit on a scan was not tested as a protocol.
- [lifting] Raw ARKit poses differ from the dataset poses by 3-8 cm (RMS, after rigid alignment) on the three held-out scenes and up to 17 cm over all ten scenes, which is a reference level for the ARKit-pose "harder case" (note that the paper measures the scale/alignment adjustment, not ARKit accuracy).
- Useful depth confidence caveat: converted ScanNet++ data carry no native confidence map.

## Limitations / differences from our setting
- The paper reconstructs the whole scene and does not do segmentation, objects or graphs.
- The "dataset poses" are ARKit poses scaled and aligned to the mesh, not the COLMAP poses we use as ground truth; the author says they are not independent ground truth.
- The estimator results come from a build that was later corrected; only the depth-error analysis transfers to us.
- Single-author preprint, no code link found in the PDF, not peer reviewed as far as we could confirm.
