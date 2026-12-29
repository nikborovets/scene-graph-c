# Literature synthesis — Subproject C

> Written on 2026-12-13, before implementation, and kept as a record. Sections 2, 3 and 6 describe the plan at that date; the current state is in [decisions.md](../decisions.md) and [report.md](../report.md).

Scope: 67 cards in [`papers/`](papers/) (68 at the time of writing; one card that nothing cited was removed later; [3D DSG](papers/2020-3d-dynamic-scene-graphs.md) was added after this synthesis was drafted and is cited only in § 1.7). Index and field definitions: [README.md](README.md). Everything below is based on the cards, not on the papers directly; where a card was written from the abstract only, that is marked **(abstract only)**. Numbers are quoted only where the card reports them as read in the paper. Plan references are to `docs/decisions.md` (D-n) and `docs/hypotheses.md` (H-n).

The recommendations in § 3 are **proposals for the executor to review**. None of them changes a decision by itself.

---

## 1. What the field does, per stage

### 1.1 Segmentation (open-vocabulary 2D masks of small objects)

Three families appear in the systems we read:

- **Text -> box -> mask, two models.** Grounding DINO boxes prompt SAM/SAM 2 ([Grounded SAM](papers/2024-grounded-sam.md), [Grounding DINO](papers/2023-grounding-dino.md), [SAM 2](papers/2024-sam2.md)). It is the front end of [DovSG](papers/2024-dovsg.md), [Open3DIS](papers/2023-open3dis.md) and the detector variant of [ConceptGraphs](papers/2023-conceptgraphs.md). A faster box proposer, [YOLO-World](papers/2024-yolo-world.md), is used with SAM-family masks in [DualMap](papers/2025-dualmap.md), [DynamicGSG](papers/2025-dynamicgsg.md), [OpenTrack3D](papers/2025-opentrack3d.md), [HSGNav](papers/2026-hsgnav.md) and [LiSoNav-COL](papers/2026-lisonav-col.md).
- **Class-agnostic masks, labelled later by CLIP or a VLM.** SAM / CropFormer / FastSAM / MobileSAM masks everywhere, then classification by CLIP ([ConceptGraphs](papers/2023-conceptgraphs.md), [MaskClustering](papers/2024-maskclustering.md), [OnlineAnySeg](papers/2025-onlineanyseg.md), [TrackGraph](papers/2026-trackgraph.md), [BBQ](papers/2024-bbq.md)) or by an MLLM ([OpenTrack3D](papers/2025-opentrack3d.md) reports AP 26.0 vs 22.9 with CLIP on ScanNet200).
- **One-model concept segmentation.** [SAM 3](papers/2025-sam3.md) returns all instances of a noun phrase with a presence head; on SA-Co/Gold it reports cgF1 54.1 against 3.3 for Grounding DINO-T + SAM 1, and LVIS mask AP 48.5. No card describes a published 3D scene-graph pipeline built on SAM 3; the only 3D use is a small localization test in [detector-confidence](papers/2026-detector-confidence-presence.md).

Known small-object problems and fixes:

- Small and rare classes are the weak point. Grounding DINO reports weaker rare-class AP ([card](papers/2023-grounding-dino.md)), ScanNet++'s supervised closed-set 3D baselines do poorly on small objects ([ScanNet++](papers/2023-scannetpp.md); said of PointGroup/HAIS/SoftGroup-style baselines, not of open-vocabulary methods), and [ConceptGraphs](papers/2023-conceptgraphs.md), [BBQ](papers/2024-bbq.md) and [3DSG-Updater](papers/2024-3dsg-updater.md) name tiny objects as a failure.
- Tiling ([SAHI](papers/2022-sahi.md)) raises small-object AP without retraining. It was shown on aerial boxes, not on masks or open-vocabulary prompts.
- Sharper boundaries ([HQ-SAM](papers/2023-hq-sam.md)) help thin structures, but COCO small-object AP did not change (34.1 vs 33.9). It is built on SAM 1 only.
- Prompt composition matters. Short class lists cost Grounding DINO-L up to 16.2 AP50 on COCO, and adding other scene names recovers most of it ([cost-of-omission](papers/2026-cost-of-omission.md)). Early-fusion detectors give confident false positives when no prompted object is in the image ([tractor-dogs](papers/2026-tractor-dogs.md), **abstract only**).
- Scores are a weak gate. Grounding DINO confidence stays flat as the target disappears and fires on same-class distractors. SAM 3 presence correlates only weakly with visibility ([detector-confidence](papers/2026-detector-confidence-presence.md), small simulated study).
- Cheap hallucination guard: keep a label only if it is seen in at least 3 frames ([OVIP-SG](papers/2026-ovip-sg.md)).

### 1.2 Lifting (mask + depth + pose -> 3D points)

- Back-projecting each mask with depth and a known pose into a world-frame point set is the standard step in every mesh-free pipeline ([ConceptGraphs](papers/2023-conceptgraphs.md), [DovSG](papers/2024-dovsg.md), [BBQ](papers/2024-bbq.md), [DualMap](papers/2025-dualmap.md), [OpenTrack3D](papers/2025-opentrack3d.md)). Mesh-based methods instead project superpoints into masks ([Open3DIS](papers/2023-open3dis.md), [Any3DIS](papers/2024-any3dis.md), [MV3DIS](papers/2026-mv3dis.md)).
- Visibility and occlusion tests compare projected depth with measured depth: [OpenMask3D](papers/2023-openmask3d.md) uses it to pick the top-k views, [Any3DIS](papers/2024-any3dis.md) uses an occlusion threshold of 0.1, and [MV3DIS](papers/2026-mv3dis.md) uses a relative tolerance of 0.05 with a continuous weight.
- **iPhone depth quality on ScanNet++.** [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md) compares recorded iPhone depth with mesh-rendered depth, binned by range. The median absolute error is 0.9-2.2 cm at 0-1 m, 1.6-4.8 cm at 2-3 m and 19.7-53.5 cm at 5-7 m. The 90th percentile within 3 m is 3-32 cm. Caveat: it renders at the ARKit-aligned poses, not COLMAP, and it is a single-author preprint.
- **Depth upgrade.** [Prompt Depth Anything](papers/2024-prompt-depth-anything.md) uses the iPhone LiDAR as a prompt and reports sharp metric depth on ARKitScenes and ScanNet++. It was trained on ScanNet++ training scenes and validated on 20 of the 50 validation scenes.
- **Pose error.** ARKit drift is 0.1-0.8 m over 80-145 m indoor loops ([VIO evaluation](papers/2022-proprietary-vio-evaluation.md), long loops). Raw ARKit poses differ by 3-8 cm RMS from the aligned dataset poses on three held-out ScanNet++ scenes ([Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)). There is weak support for COLMAP as pseudo-GT on smartphone video ([SmartPortraits](papers/2022-smartportraits.md)). A GT-free pose check also exists ([MOM](papers/2021-be-your-own-benchmark.md)). RGB-depth time offset is a further error source ([SmartDepthSync](papers/2021-smartdepthsync.md), **abstract only**).

### 1.3 Cleaning

- DBSCAN on each lifted mask is near-universal ([ConceptGraphs](papers/2023-conceptgraphs.md), [BBQ](papers/2024-bbq.md), [OpenTrack3D](papers/2025-opentrack3d.md), [MaskClustering](papers/2024-maskclustering.md) as post-processing). [DovSG](papers/2024-dovsg.md) sets eps adaptively from k-NN distances.
- Flying pixels at depth edges can be flagged by local depth variation and dropped or corrected along the ray ([flying-pixel correction](papers/2024-flying-pixel-correction.md); real-data evidence is qualitative only). Range gating at about 3-4 m is supported by the error-by-range numbers in [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md).
- Multi-view consistency removes mask-leak points: keep points that fall inside the track's masks in enough views ([OpenTrack3D](papers/2025-opentrack3d.md)), or weight them by depth consistency ([MV3DIS](papers/2026-mv3dis.md)).
- Object-level filters: drop objects with few points or few detections ([BBQ](papers/2024-bbq.md)), or require enough observations and a two-thirds class majority ([DualMap](papers/2025-dualmap.md)).
- Graph-cut grouping is an alternative to DBSCAN ([AutoInst](papers/2024-autoinst.md), **abstract only**, outdoor LiDAR).

### 1.4 Fusion (same object across views)

- **Greedy incremental merge** on geometric overlap plus feature similarity, with a running-mean feature and the union of points: [ConceptGraphs](papers/2023-conceptgraphs.md) (match if the score is at least 1.1), [DovSG](papers/2024-dovsg.md), [DualMap](papers/2025-dualmap.md), [BBQ](papers/2024-bbq.md) (DINOv2), [DynamicGSG](papers/2025-dynamicgsg.md) (rendered 2D mask IoU + CLIP).
- **Global assignment.** Hungarian matching on 0.5·cos(DINOv2) + 0.5·voxel IoU with a threshold of 0.4 ([OpenTrack3D](papers/2025-opentrack3d.md)). Its ablation: dropping either term lowers AP, and appearance alone merged two separate chairs.
- **Graph or consensus methods.** An overlap graph with dense-subgraph fusion ([HOV-SG](papers/2024-hov-sg.md)), multi-view view consensus ([MaskClustering](papers/2024-maskclustering.md)), and supporter masks ([OnlineAnySeg](papers/2025-onlineanyseg.md)).
- **2D tracking before lifting** gives cross-view identity cheaply ([Any3DIS](papers/2024-any3dis.md), [TrackGraph](papers/2026-trackgraph.md), [SAM 2](papers/2024-sam2.md)).
- **Small-object specifics.** A containment-style overlap merges small objects into larger neighbours. [OVIP-SG](papers/2026-ovip-sg.md) switches to symmetric 3D IoU plus a label-mismatch penalty, and [DynamicGSG](papers/2025-dynamicgsg.md) notes the same merging problem with point overlap.
- **Unresolved conflict on embedding fusion.** [Bare Necessities](papers/2024-bare-necessities.md) finds that plain multi-view CLIP averaging hurts on ScanNet++/Replica. [OpenMask3D](papers/2023-openmask3d.md) and [ConceptGraphs](papers/2023-conceptgraphs.md) average. The alternatives are a view-embedding gallery ([TrackGraph](papers/2026-trackgraph.md)), area-weighted fusion ([OVIP-SG](papers/2026-ovip-sg.md), which itself regresses on 3 of 6 scenes) and a dominant DBSCAN cluster of point features ([HOV-SG](papers/2024-hov-sg.md)).

### 1.5 Relations (anchor + on / in)

- **Geometric rules dominate.**
  - [NYUv2 support inference](papers/2012-nyuv2-support-inference.md) is the root. Its simple rules reach 57.7 type-aware support accuracy on GT regions (full model 72.6) and degrade with predicted regions.
  - [3DSSG](papers/2020-3dssg.md) finds support candidates within about 5 cm.
  - [DualMap](papers/2025-dualmap.md) finds the support plane from a Z-histogram, then requires XY footprint overlap and a bottom-height gap.
  - [DynamicGSG](papers/2025-dynamicgsg.md) uses "centre above the asset's extent".
  - [DovSG](papers/2024-dovsg.md) uses on/belong/inside in a floor-aligned frame.
  - [OpenIN](papers/2025-openin.md) attaches objects by size, distance and xyz overlap.
  - [Lost & Found](papers/2024-lost-and-found.md) uses "contains" = centroid inside a container box.
- **"In" is rarely modelled.** DualMap, DynamicGSG and OpenIN handle only on or carried-by. DovSG (inside) and Lost & Found (contains, for drawers) are the exceptions. [RelWitness](papers/2026-relwitness.md) states the cleanest rule (on = contact + vertical order, in = enclosure), but its numbers are self-declared planning values and must not be cited.
- **Anchor-first organisation.** Large furniture is kept as stable anchors and small objects are attached ([HSGNav](papers/2026-hsgnav.md), [OpenIN](papers/2025-openin.md), [DualMap](papers/2025-dualmap.md), [DynamicGSG](papers/2025-dynamicgsg.md), [LiSoNav-COL](papers/2026-lisonav-col.md)).
- **VLM/LLM relations.**
  - [ConceptGraphs](papers/2023-conceptgraphs.md) labels edges with an LLM.
  - [RelationVGGT](papers/2026-relationvggt.md) measured raw Qwen3-VL-8B relation proposals on ScanNet++ at 36.4% precision. Multi-frame voting (at least 3 frames) plus a 3D box/centroid check raised this to 67.2%, while keeping 28.5% of the correct ones.
  - [TableTest](papers/2025-tabletest.md) shows VLM answers flip under equivalent rewordings and fall below chance with negated prompts (older 7-11B models, left/right only).
  - [SpatialRGPT](papers/2024-spatialrgpt.md) handles direction and distance, not support.
  - [Qwen3-VL](papers/2025-qwen3-vl.md) is **abstract only**.

### 1.6 Association (insert vs match to an existing node)

- **The usual score** is class (or a label-mismatch penalty) + 3D overlap or distance + visual embedding, with a new node below a threshold: [ConceptGraphs](papers/2023-conceptgraphs.md), [DovSG](papers/2024-dovsg.md) (adds text similarity), [DualMap](papers/2025-dualmap.md), [DynamicGSG](papers/2025-dynamicgsg.md), [OVIP-SG](papers/2026-ovip-sg.md). The minimal baseline is same class and centroid inside the box ([Hydra](papers/2022-hydra.md)).
- **Global assignment with "unmatched = new or absent"**: Hungarian ([Living Scenes](papers/2023-living-scenes.md), [OpenTrack3D](papers/2025-opentrack3d.md)), or linear-sum assignment on travel distance after embedding clustering ([REACT](papers/2025-react.md), large objects only).
- **Embedding choice.**
  - CLIP crop is the default.
  - [DINOv2](papers/2023-dinov2.md) is far stronger than OpenCLIP on instance retrieval (Oxford M/H 68.8/43.2 vs 50.7/19.7 mAP). It is used for association by [BBQ](papers/2024-bbq.md) and [OpenTrack3D](papers/2025-opentrack3d.md).
  - [Alpha-CLIP](papers/2023-alpha-clip.md) keeps context with a mask channel and stays in CLIP space. Its authors say low resolution hurts small objects.
  - HOV-SG mixes full-frame, crop and masked CLIP.
- **Anchor-conditioned matching.** One record per class per anchor ([HSGNav](papers/2026-hsgnav.md)); match carriers first, then carried objects ([OpenIN](papers/2025-openin.md)).
- **Absence.** Absence should be verified by seeing the place empty ([Khronos](papers/2024-khronos.md)). This is relevant only if removals are ever detected, not for our insertion benchmark.

### 1.7 Graph (representation and construction)

- **Layered hierarchies.** The layered "3D Dynamic Scene Graph" with inclusion (between layers) vs adjacency (within a layer) edges originates in [3D DSG](papers/2020-3d-dynamic-scene-graphs.md) (**abstract only**). Mesh / objects / places / rooms / building ([Hydra](papers/2022-hydra.md)); floor / room / object with CLIP at every level ([HOV-SG](papers/2024-hov-sg.md)); task-driven granularity ([Clio](papers/2024-clio.md)). A recent survey ([3DSG survey](papers/2026-3dsg-survey.md), **abstract only**) formalises the design space.
- **Anchor layers** exist as separate node kinds: anchor vs volatile ([DualMap](papers/2025-dualmap.md), a flat abstract map); asset vs ordinary ([DynamicGSG](papers/2025-dynamicgsg.md)); entity vs hypothesis ([HSGNav](papers/2026-hsgnav.md)); carrier vs carried ([OpenIN](papers/2025-openin.md)). None of the cards combines an explicit anchor layer with both on and in *and* a place/room hierarchy.
- **Incremental and local update.** Update only the changed neighbourhood ([SceneGraphFusion](papers/2021-scenegraphfusion.md)), the changed object with its parents and children ([DovSG](papers/2024-dovsg.md)), or the moved node's edges ([Lost & Found](papers/2024-lost-and-found.md), which keeps a k-d tree over centroids).
- **Node content.** Points, box, fused feature and label history ([OVIP-SG](papers/2026-ovip-sg.md)); caption, centre, extent and id ([BBQ](papers/2024-bbq.md)).
- **Operation vocabulary.** Add / Remove / Move ([3DSG-Updater](papers/2024-3dsg-updater.md)); matched / absent / new ([REACT](papers/2025-react.md)).

### 1.8 Evaluation

- **Matching by centre distance** instead of IoU for small or poorly localised objects, averaged over several thresholds, with true-positive error terms reported separately ([nuScenes](papers/2019-nuscenes-center-distance-metric.md)). Related rules: "found / correct within a radius" ([Hydra](papers/2022-hydra.md)); strict or relaxed centroid-in-box ([Clio](papers/2024-clio.md)); per-category P/R/F1 ([Khronos](papers/2024-khronos.md)).
- **Update and change benchmarks are weak in the literature.**
  - [DovSG](papers/2024-dovsg.md): robot trials with exact-match graph accuracy (SGA about 84-89%).
  - [DynamicGSG](papers/2025-dynamicgsg.md): lab success rate, 71/80 changes.
  - [3DSG-Updater](papers/2024-3dsg-updater.md): one simulated house.
  - [HSGNav](papers/2026-hsgnav.md), [LiSoNav-COL](papers/2026-lisonav-col.md), [OpenIN](papers/2025-openin.md): navigation success in simulation.
  - Real rescans with stable instance IDs exist in [3RScan](papers/2019-rio-3rscan.md), evaluated with matching recall ([Living Scenes](papers/2023-living-scenes.md)).
  - Change detection on 3RScan reports recall only, because the change GT is incomplete ([Has Anything Changed](papers/2023-has-anything-changed.md)).
- **Reporting practices worth copying.**
  - Missed, noise, over- and under-segmentation as separate counts ([EVOPS](papers/2022-evops.md)).
  - Head/common/tail groups ([ScanNet200](papers/2022-scannet200.md)) and results by object size ([LiSoNav-COL](papers/2026-lisonav-col.md)).
  - An over/under-count ratio, ODR ([DualMap](papers/2025-dualmap.md)).
  - Tiered synonyms and size-normalised scoring on ScanNet++ ([OpenLex3D](papers/2025-openlex3d.md)).
  - Oracle (GT) masks vs predicted masks: OpenMask3D AP rises from 15.4 to 29.1 with oracle masks ([OpenMask3D](papers/2023-openmask3d.md)).
  - Staged evaluation of detection, then association, then end task ([EVOLIN](papers/2023-evolin.md)).
  - Support accuracy reported both type-agnostic and type-aware ([NYUv2](papers/2012-nyuv2-support-inference.md)).
- **GT caveat.** In ScanNet++ GT, small objects on counters and shelves are often labelled as part of their container ([MaskClustering](papers/2024-maskclustering.md)). Small parts are often missing from the label segments ([OpenLex3D](papers/2025-openlex3d.md)).

---

## 2. Where the plan agrees with or differs from the literature

| Plan | Literature | Verdict |
|---|---|---|
| D-6 SAM 3 vs Grounding DINO + SAM 2.1; YOLO-World only optional | These are the two dominant front-end families (§1.1). YOLO-World gives boxes only ([card](papers/2024-yolo-world.md)) | **Agrees.** A SAM 3 vs GD + SAM 2.1 comparison inside a 3D pipeline on small objects is not in any card. |
| H-3 basis "presence score, no separate box threshold" | SAM 3's own gains are against GD-*T* boxes + SAM 1 on web images ([SAM 3](papers/2025-sam3.md)). Presence is a weak visibility gate ([detector-confidence](papers/2026-detector-confidence-presence.md)) | **Partly supported.** The gap on ScanNet++ small objects is unknown, and we use GD-*base* + SAM 2.1. |
| D-2 prompt vocabulary = 10-15 thing classes | Short lists degrade text-fusion detectors; including other scene names helps ([cost-of-omission](papers/2026-cost-of-omission.md)). Absent prompts cause false positives ([tractor-dogs](papers/2026-tractor-dogs.md), abstract only) | **Differs.** See R-2. |
| D-7 iPhone depth main, mesh-rendered depth as upper bound; D-4 | Same protocol as the [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md) error analysis. [Has Anything Changed](papers/2023-has-anything-changed.md) shows that raw depth differences sit mostly at edges | **Agrees.** A third source, [Prompt Depth Anything](papers/2024-prompt-depth-anything.md), is an option. |
| H-1 / H-2 (sensor depth costs centroid error ≥ 2 cm) | Median iPhone depth error is about 1-2 cm at < 1 m and 1.6-4.8 cm at 2-3 m, with a heavy tail ([Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)) | **Plausible, but the 2 cm threshold is close to the noise level.** See R-10. |
| D-8 COLMAP poses, every N-th frame, 200-300 frames; ARKit for the harder case | COLMAP frames are about every 10th ([V11](../decisions.md)). Others use every 10th keyframe ([OnlineAnySeg](papers/2025-onlineanyseg.md), [Any3DIS](papers/2024-any3dis.md)). Fewer frames lower AP ([Open3DIS](papers/2023-open3dis.md)). ARKit error scale is in [VIO eval](papers/2022-proprietary-vio-evaluation.md) and [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md) | **Agrees.** |
| D-26 depth cleaning (range gate + 3×3 flying-pixel filter), DBSCAN in stage [3] | DBSCAN is standard. Flying-pixel and range filtering are supported ([flying-pixel](papers/2024-flying-pixel-correction.md), [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)) | **Agrees.** Missing: an occlusion/visibility test and multi-view point voting (R-3). |
| D-9 class + centroid first, CLIP added in week 3; without CLIP stays as ablation | Every recent system uses a visual term from the start. Appearance alone over-merges and geometry alone needs strict thresholds ([OpenTrack3D](papers/2025-opentrack3d.md)). DINOv2 is the stronger instance feature ([DINOv2](papers/2023-dinov2.md), [BBQ](papers/2024-bbq.md)) | **Agrees in content, differs in timing and embedding.** See R-4, R-5. |
| D-9 association rule (unspecified solver) vs D-3 Hungarian with gating in evaluation | Systems use both greedy matching ([ConceptGraphs](papers/2023-conceptgraphs.md), [DovSG](papers/2024-dovsg.md)) and Hungarian matching ([OpenTrack3D](papers/2025-opentrack3d.md), [Living Scenes](papers/2023-living-scenes.md), [REACT](papers/2025-react.md)) | **Open.** See R-4. |
| Hierarchy place / room / anchor / thing; edges on / in (task); D-13 parent -> child | Hydra / HOV-SG layering plus the anchor layers of DualMap / DynamicGSG / HSGNav / OpenIN (§1.7) | **Agrees.** Our combination is less common than either part. |
| D-11 world AABB; D-12 centroid = mean of points | Hydra and Clio use boxes and centroids. Lost & Found's "contains" needs a box: an AABB is enough for axis-aligned furniture | **Agrees.** An AABB is coarse for "in" with rotated cabinets (R-6). |
| D-3 benchmark: remove 20-30 % of things, re-insert, P/R by class + distance, τ = 0.1/0.25/0.5 m, Hungarian with gating, class-agnostic next to class-aware | Multi-threshold centre-distance matching ([nuScenes](papers/2019-nuscenes-center-distance-metric.md)). Hungarian with unmatched = added/removed ([Living Scenes](papers/2023-living-scenes.md)). No published remove-and-reinsert benchmark on a public real dataset with these metrics (§1.8) | **Agrees, and is the gap we fill.** Proposed additions in R-1 and R-8. |
| D-30 VLM relation check only after the geometric baseline | Raw VLM relations are unreliable ([RelationVGGT](papers/2026-relationvggt.md), [TableTest](papers/2025-tabletest.md)) | **Agrees.** See R-7 for the safeguards. |
| D-28 / D-5 scenes from `nvs_sem_val` | [Prompt Depth Anything](papers/2024-prompt-depth-anything.md) validated on 20 of the 50 validation scenes. [OpenLex3D](papers/2025-openlex3d.md) annotated 8 ScanNet++ scenes | **Check overlap** (R-9). |
| V8 up axis is TBV | Gravity alignment from a floor fit is standard ([NYUv2](papers/2012-nyuv2-support-inference.md), [DovSG](papers/2024-dovsg.md) RANSAC floor plane) | Needed before the relation rules (R-6). |

---

## 3. Recommendations (proposals for the executor to review)

Ordered by expected value per hour. Each names the cards and the D-n / H-n it would touch.

**R-1. Add an oracle-mask run to the benchmark.** Run the same lifting, fusion and association with GT 2D masks, projected from the ScanNet++ mesh instances, next to SAM 3 and GD + SAM 2.1. This separates segmentation errors from lifting and association errors, and gives the ceiling for the D-4 segmentation comparison. Support: oracle masks double OpenMask3D's AP ([OpenMask3D](papers/2023-openmask3d.md)); rule quality depends on the regions ([NYUv2](papers/2012-nyuv2-support-inference.md)); staged evaluation ([EVOLIN](papers/2023-evolin.md)). *Affects D-3, D-4, D-6.*

**R-2. Fix the prompt list with anchors included, and measure false positives on frames without the object.**
- Prompt SAM 3 and Grounding DINO with the thing classes plus the D-2 anchor names, and keep only the thing classes downstream. This is the "condition-only readout" of [cost-of-omission](papers/2026-cost-of-omission.md).
- Log per-class false positives on frames where the class is absent in the GT projection ([tractor-dogs](papers/2026-tractor-dogs.md), abstract only).
- Do not compare the two models at one score threshold only: report the recall/precision curve, since scores behave differently ([detector-confidence](papers/2026-detector-confidence-presence.md)).
- Freeze the list composition before evaluation, like the synonym map.

*Affects D-2, D-6, H-3.*

**R-3. Add a visibility test and multi-view support to cleaning and fusion.**
- Reject back-projected points whose depth disagrees with the frame (relative tolerance about 0.05, [MV3DIS](papers/2026-mv3dis.md); [OpenMask3D](papers/2023-openmask3d.md)).
- Keep a fused object only if it is seen in ≥ k views with a class majority ([DualMap](papers/2025-dualmap.md), [OVIP-SG](papers/2026-ovip-sg.md), [BBQ](papers/2024-bbq.md)).
- Keep the D-26 range gate. About 3-4 m fits [Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md).

This is the main defence against the hallucinated and same-class-distractor detections of R-2. *Affects D-26 (stage [3]), D-9 fusion.*

**R-4. Make association a gated global assignment, conditioned on the anchor.**
- Score = class gate × (3D term + embedding term). Use symmetric 3D IoU or centroid distance rather than containment, so small objects are not absorbed ([OVIP-SG](papers/2026-ovip-sg.md), [DynamicGSG](papers/2025-dynamicgsg.md)).
- Solve with Hungarian matching and treat unmatched detections as new ([OpenTrack3D](papers/2025-opentrack3d.md), [Living Scenes](papers/2023-living-scenes.md), [REACT](papers/2025-react.md)).
- Restrict candidates to things under the same or a neighbouring anchor ([HSGNav](papers/2026-hsgnav.md), [OpenIN](papers/2025-openin.md)).

This also makes the pipeline and the D-3 evaluation use the same matching logic. Keep the greedy ConceptGraphs rule as the baseline. *Affects D-9, D-3, H-4.*

**R-5. Treat the embedding as an ablation axis, and consider DINOv2 next to CLIP.**
- Options: CLIP tight crop (current plan), CLIP with context crop or mask mix ([HOV-SG](papers/2024-hov-sg.md)), [Alpha-CLIP](papers/2023-alpha-clip.md), and [DINOv2](papers/2023-dinov2.md) (instance-discriminative, used by [BBQ](papers/2024-bbq.md) and [OpenTrack3D](papers/2025-opentrack3d.md)).
- For fused nodes, compare the mean embedding with a best-view or gallery embedding, because averaging hurt in [Bare Necessities](papers/2024-bare-necessities.md) ([TrackGraph](papers/2026-trackgraph.md) keeps a gallery).
- H-4 (duplicates) is exactly where instance-level features should matter.
- DINOv2 weights are not in D-29 yet; they would be a new fetch through `hf_fetch.py`.

*Affects D-9, D-29, H-4.*

**R-6. Specify the geometric on/in rule in a gravity-aligned frame before using the VLM.**
- Resolve V8 with a floor-plane fit first.
- *on*: XY footprint overlap with the anchor plus a small gap between the object's bottom and the anchor's support plane. Find the support plane by a Z-histogram of anchor points, which also handles shelf boards ([DualMap](papers/2025-dualmap.md), [3DSSG](papers/2020-3dssg.md) ~5 cm radius).
- *in*: centroid inside the anchor's extent and below its top surface ([Lost & Found](papers/2024-lost-and-found.md), [DovSG](papers/2024-dovsg.md); idea in [RelWitness](papers/2026-relwitness.md)).
- Report anchor accuracy type-agnostic (anchor only) and type-aware (anchor + on/in), for oracle and predicted masks ([NYUv2](papers/2012-nyuv2-support-inference.md)).
- Write the shelf/cabinet on-vs-in convention into D-2 before evaluation (see Q-3).

*Affects D-2, D-3, V8; may warrant a new D-n for the relation rule.*

**R-7. If the D-30 VLM stage runs, add three safeguards.**
1. Ask each question in several equivalent phrasings and require agreement. Avoid negated prompts ([TableTest](papers/2025-tabletest.md)).
2. Vote over ≥ 3 views and veto VLM relations that fail the 3D check ([RelationVGGT](papers/2026-relationvggt.md): 36% -> 67% precision with Qwen3-VL-8B on ScanNet++).
3. Mark the object with a red box or Set-of-Mark and give a fixed answer list ([OpenTrack3D](papers/2025-opentrack3d.md), [RelationVGGT](papers/2026-relationvggt.md)).

Report the VLM as an add-on to the geometric rule, not as a replacement. *Affects D-30.*

**R-8. Extend benchmark reporting at no extra pipeline cost.**
- Report misses and duplicates as separate counts ([EVOPS](papers/2022-evops.md)), plus the ratio of predicted to GT object count ([DualMap](papers/2025-dualmap.md) ODR).
- Give results per class and per size group, e.g. by bounding-box volume ([ScanNet200](papers/2022-scannet200.md), [LiSoNav-COL](papers/2026-lisonav-col.md), [HSGNav](papers/2026-hsgnav.md)).
- Report centroid error over true positives separately from P/R ([nuScenes](papers/2019-nuscenes-center-distance-metric.md)).
- Add a sentence on GT incompleteness: unlabelled real objects count as false positives, and small items may be merged into their container in the GT ([Has Anything Changed](papers/2023-has-anything-changed.md), [MaskClustering](papers/2024-maskclustering.md)). This argues for checking the chosen thing classes against the D-5 scenes' annotations.

*Affects D-3.*

**R-9. Check scene overlaps before fixing D-5.**
- If [Prompt Depth Anything](papers/2024-prompt-depth-anything.md) is used as a depth source, exclude the validation scenes it used.
- If any of [OpenLex3D](papers/2025-openlex3d.md)'s 8 ScanNet++ scenes is in `nvs_sem_val`, it is a cheap cross-check of synonym tiers for the D-2 synonym map.

*Affects D-5, D-28, D-7.*

**R-10. Revisit the H-2 threshold before freezing the hypotheses.** iPhone depth error near 1 m is already about 1-2 cm median ([Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)), while centroid error also depends on mask-edge flying pixels. A threshold of "≥ 2 cm" may be met or missed by noise alone. Options:
- tie the threshold to a measured per-scene depth error;
- state H-2 relative to the bootstrap interval from D-26.

The Mobile-LIO numbers come from ARKit-aligned poses and a single-author preprint, so treat them as a prior, not a reference. *Affects H-1, H-2 (still drafts).*

**R-11. Optional, if time allows.**
- A SAHI tiling ablation for the segmenter: full frame vs 640-px tiles with 25 % overlap, merged by mask IoU ([SAHI](papers/2022-sahi.md); untested on masks).
- A pose-noise sensitivity sweep for the harder case at the ARKit error scale: a few cm per frame ([Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)), tens of cm of drift over long paths ([VIO evaluation](papers/2022-proprietary-vio-evaluation.md)).

*Affects D-6, D-8, H-5.*

---

## 4. Read these first

Suggested reading order:

1. [2023-conceptgraphs.md](papers/2023-conceptgraphs.md): the reference end-to-end pipeline our stages mirror. Read the method sections on object association and fusion (geometric + CLIP score, threshold) and the stated limitations on small objects and duplicates.
2. [2024-dovsg.md](papers/2024-dovsg.md): the closest published *update* pipeline, with GD + SAM 2, DBSCAN, on/inside rules and a local subgraph update. Read the method (association, relations, local update) and the evaluation metrics SCDA/SGA.
3. [2025-dualmap.md](papers/2025-dualmap.md): the matching score we will likely copy and a ready geometric "on anchor" rule. Read the association section and the anchor/volatile abstraction.
4. [2025-sam3.md](papers/2025-sam3.md): our main segmenter. Read the presence head, prompt format, Table 1 (and which baselines it uses) and the limitations.
5. [2023-scannetpp.md](papers/2023-scannetpp.md): our data. Read the iPhone capture, the registration/filtering of iPhone frames, and the annotation format.
6. [2026-mobile-lio-consumer-lidar.md](papers/2026-mobile-lio-consumer-lidar.md): iPhone vs mesh-rendered depth on ScanNet++, by range. Read only the depth-error analysis, not the odometry; note the pose caveat.
7. [2023-openmask3d.md](papers/2023-openmask3d.md): the visibility/occlusion test and the oracle-mask experiment design. Read the method (view selection) and Tables 1 and 5.
8. [2025-opentrack3d.md](papers/2025-opentrack3d.md): the closest mesh-free recipe (masks -> depth -> DBSCAN -> DINOv2 + voxel-IoU Hungarian) with ablations. Read the tracker and the ablation table.
9. [2025-dynamicgsg.md](papers/2025-dynamicgsg.md): asset/ordinary hierarchy and remove/move/add updates. Read the graph construction and Table V, to see how weakly updates are usually evaluated.
10. [2022-hydra.md](papers/2022-hydra.md): the layered hierarchy behind place/room/anchor/thing. Read the layer definitions and the object-layer merge rule.
11. [2012-nyuv2-support-inference.md](papers/2012-nyuv2-support-inference.md): the classic support-relation baseline and metric. Read the support-label definition and Table 2 (rules vs model, GT vs predicted regions).
12. [2019-nuscenes-center-distance-metric.md](papers/2019-nuscenes-center-distance-metric.md): why centre-distance matching at several thresholds suits small objects. Read only the detection-metric section.

---

## 5. Positioning for the final presentation

**Standard (cite, do not claim):**
- 2D open-vocabulary masks lifted with depth and pose, then DBSCAN ([ConceptGraphs](papers/2023-conceptgraphs.md), [DovSG](papers/2024-dovsg.md), [OpenTrack3D](papers/2025-opentrack3d.md)).
- Cross-view merging and node matching by class/label + 3D overlap + visual embedding ([DualMap](papers/2025-dualmap.md), [DynamicGSG](papers/2025-dynamicgsg.md), [OVIP-SG](papers/2026-ovip-sg.md)).
- Hierarchical scene graphs ([Hydra](papers/2022-hydra.md), [HOV-SG](papers/2024-hov-sg.md)).
- Attaching small objects to furniture anchors ([HSGNav](papers/2026-hsgnav.md), [OpenIN](papers/2025-openin.md), [DualMap](papers/2025-dualmap.md)).
- Geometric support rules ([NYUv2](papers/2012-nyuv2-support-inference.md), [3DSSG](papers/2020-3dssg.md)).
- Centre-distance matching ([nuScenes](papers/2019-nuscenes-center-distance-metric.md)).

*(Note 2026-12-24: item 1 below does not list [REACT](papers/2025-react.md), which reports F1 for matched, new and absent objects when a scene graph is updated on revisit, or [Khronos](papers/2024-khronos.md), which reports precision, recall and F1 of change detection in simulation. Report §8 compares both with this project.)*

**What is new here, within the literature we reviewed** (say "to our knowledge"; see `search_log.md` for coverage):
1. **A controlled, reproducible update benchmark on a public real dataset.** Remove thing nodes from a GT graph, re-insert them, and score P/R by class + 3D distance, anchor accuracy (on vs in) and centroid error. Published update evaluations use lab success rates ([DynamicGSG](papers/2025-dynamicgsg.md)), robot trials with exact-match graph accuracy ([DovSG](papers/2024-dovsg.md)), one simulated house ([3DSG-Updater](papers/2024-3dsg-updater.md)) or navigation success ([HSGNav](papers/2026-hsgnav.md), [LiSoNav-COL](papers/2026-lisonav-col.md), [OpenIN](papers/2025-openin.md)).
2. **Small-object focus with a controlled segmentation comparison inside a 3D pipeline**, SAM 3 vs Grounding DINO + SAM 2.1. SAM 3's published comparisons are 2D web benchmarks against GD-T + SAM 1 ([SAM 3](papers/2025-sam3.md)).
3. **Object-level cost of iPhone LiDAR vs mesh-rendered depth.** Prior ScanNet++ analysis is per pixel and per map ([Mobile-LIO](papers/2026-mobile-lio-consumer-lidar.md)), not per object centroid or detection.
4. **Both on and in, with a fixed anchor list**, in one place/room/anchor/thing graph. Most anchor-style systems model only "on" or "carried by" (§1.5).

**Honest limits to state:**
- Removal is simulated on static scans. The objects are still physically present in the frames, so the benchmark tests re-detection and matching, not real change.
- The poses are GT.
- There are few scenes (D-5).
- Small objects may be incompletely labelled in ScanNet++ ([MaskClustering](papers/2024-maskclustering.md)).

---

## 6. Open questions

- **Q-1. Embedding fusion.** Mean vs gallery vs best view for node embeddings: the cards disagree ([Bare Necessities](papers/2024-bare-necessities.md) vs [OpenMask3D](papers/2023-openmask3d.md) / [ConceptGraphs](papers/2023-conceptgraphs.md)), and none tests small objects. Only our own ablation (R-5) settles it.
- **Q-2. SAM 3 presence threshold.** Is SAM 3's presence score usable as a filter on small, partially visible ScanNet++ objects, or does it behave like [detector-confidence](papers/2026-detector-confidence-presence.md) suggests? Its 0.5 default ([SAM 3](papers/2025-sam3.md)) is untested in our regime.
- **Q-3. On vs in for shelves and open cabinets.** An object on a shelf board is both on the board and in the shelf. No card gives a convention. It must be fixed in D-2 before evaluation, and the GT relations must follow the same rule.
- **Q-4. Ground-truth relations.** How are the GT anchor and relation of each thing derived from ScanNet++, which has no relations ([ScanNet++](papers/2023-scannetpp.md))? If they come from the same geometric rule as the predictions, anchor accuracy measures only the lifting error. This should be stated or hand-checked on a sample ([RelationVGGT](papers/2026-relationvggt.md) audited by hand).
- **Q-5. Choice of τ.** Is τ = 0.1 m meaningful given depth noise of a few cm plus mask-edge leakage? [nuScenes](papers/2019-nuscenes-center-distance-metric.md) argues for several thresholds. The smallest one may mostly measure depth noise (link to H-2, R-10).
- **Q-6. Harder case without tracks.** Can the single-image case use any of the multi-view safeguards (R-3)? Nearly all reviewed methods assume a sequence ([Any3DIS](papers/2024-any3dis.md), [MaskClustering](papers/2024-maskclustering.md), [OpenTrack3D](papers/2025-opentrack3d.md)). [HSGNav](papers/2026-hsgnav.md)'s anchor-crop detection is the closest single-view idea.
- **Q-7. Frame filtering threshold.** Is the 0.3 m depth-disagreement threshold for filtering COLMAP iPhone frames (V6) in the ScanNet++ paper? The [ScanNet++ card](papers/2023-scannetpp.md) confirms the filtering but gives no threshold.
- **Q-8. `last_seen` semantics (D-14).** No card gives a standard. [DualMap](papers/2025-dualmap.md) stores a timestamp per observation, and [Khronos](papers/2024-khronos.md) reasons over first and last observation times. A frame index plus timestamp would cover both.
- **Q-9. Abstract-only or uncertain cards.** Do they hide anything decisive? Not checked beyond the abstract: [Qwen3-VL](papers/2025-qwen3-vl.md) (spatial/grounding ability), [tractor-dogs](papers/2026-tractor-dogs.md) (the sink-token fix), [3DSG survey](papers/2026-3dsg-survey.md) (evaluation taxonomy). [OVIP-SG](papers/2026-ovip-sg.md) was read through an extracted summary. Read these before relying on them.

The following points were raised in a completeness check of the review. Adding papers does not resolve them; they need a decision or an ablation in the project itself.

- **Q-10. Vocabulary mapping.** Open-vocabulary prompts and outputs must be mapped onto ScanNet++ semantic labels (long tail, synonyms, part vs whole). Without a fixed mapping table and a list of excluded classes, per-class P/R are not comparable across segmenters. [OpenLex3D](papers/2025-openlex3d.md) shows the problem; D-2's synonym map is where the project's answer goes.
- **Q-11. Small objects in the mesh.** Thin and small items can be missing or blobby in the laser-scan mesh, so mesh-rendered depth is not a clean upper bound exactly for the objects of interest (H-1). A per-object check of whether the object is present in the mesh (e.g. rendered-depth support inside its GT mask) would make the D-7 comparison fair.
- **Q-12. Operational definition of "small".** Pixel area in a 1920×1440 frame, metric bounding-box size, or a class list? Size-stratified results (R-8) need one fixed definition, set before evaluation.
- **Q-13. Peer-review status.** Many 2026 cards are unrefereed preprints (RelWitness, TrackGraph, OVIP-SG, MV3DIS, Cost of Omission, RelationVGGT, HSGNav, LiSoNav-COL, Mobile-LIO). Use them as ideas and priors, not as numeric targets; each card's `venue` field says "arXiv preprint" where that applies.
- **Q-14. A trivial relation baseline.** Learned predicate predictors (3DSSG, SceneGraphFusion, VL-SAT) are out of scope, so on/in accuracy has no external reference point. At minimum, report a trivial baseline such as "nearest anchor below the centroid, always *on*" next to the rule of R-6.
