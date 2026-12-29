# Search log

Literature sweep for Subproject C, run on 2026-12-13 as one multi-agent workflow (41 agents), plus manual checks by the researcher session. This is a shortened version of the log: it keeps the counts, the queries and the coverage limits. Card writers, finders and verifiers ran on Sonnet; triage, the completeness critic and the synthesis ran on Opus.

## Pipeline and numbers

| Step | What happened | Count |
|---|---|---|
| Discover | 10 independent finders (8 topics + citation graph + awesome-lists/surveys) | 313 raw candidates, 207 unique after dedupe by arXiv id and normalised title |
| Triage | one agent picked papers to card | 55 selected, 152 dropped |
| Cards, round 1 | writers in batches of 5, each followed by an adversarial verifier that re-opened the source | 55 written, 55 verified (0 dropped; most had small fixes: venue source, code URL, unconfirmed numbers removed or corrected) |
| Completeness critic | asked what is missing, confirmed each suggestion by opening it | 15 suggestions; 12 carded in round 2, 3 left out by the round-2 cap (below) |
| Cards, round 2 | same write + verify step | 12 written, 12 verified |
| Manual additions | researcher session, after the workflow | 1 card ([3D DSG](papers/2020-3d-dynamic-scene-graphs.md), abstract only), RelWitness lowered to relevance 1 |
| Removed before publication | one card that nothing cited | 1 card removed |
| Total | | **67 cards** |

## Spot check

After the workflow, the researcher session re-queried the arXiv API for the 2025-2026 arXiv ids among the cards (15 ids); all exist with the titles and first authors on the cards. Two cards have no arXiv id: NYUv2 support inference (ECCV 2012) and Fantastic Tractor-Dogs (ICLR 2026, OpenReview only).

## Search modes and queries per finder

Modes: `arxiv-api` = export.arxiv.org API via curl; `websearch` = web search; `webfetch` = direct page fetch (arxiv.org/abs, arxiv.org/html, project pages, GitHub); `semantic-scholar` = Semantic Scholar Graph API; `github` = a repository page. Queries are listed for nine of the ten finders; the tenth searched by author name for related work on evaluation methodology (14 candidates).

### T1-scene-graphs — 36 candidates; queries by mode: arxiv-api 5, semantic-scholar 1, websearch 12

- `arxiv-api`: all:"open-vocabulary 3D scene graph" (21 results)
- `arxiv-api`: all:"hierarchical 3D scene graph" (18 results)
- `arxiv-api`: all:"scene graph" AND all:"open-vocabulary" AND all:"RGB-D" (15 results)
- `arxiv-api`: ti:Hydra / ti:Khronos / ti:"Beyond Bare Queries" / ti:SceneGraphFusion / ti:OpenIN / ti:"Open Scene Graphs" / HOV-SG / scene change (0 results)
- `semantic-scholar`: `search?query=<seed titles>` (0 results)
- `arxiv-api`: `abs pages https://arxiv.org/abs/<id> for 44 candidate ids (title, first author, date metadata)` (44 results)
- `websearch`: Hydra real-time 3D scene graph construction Hughes arXiv (10 results)
- `websearch`: Khronos spatio-temporal metric-semantic SLAM arXiv Schmid (10 results)
- `websearch`: BBQ Beyond Bare Queries open-vocabulary object grounding 3D scene graphs arXiv (10 results)
- `websearch`: 3DSSG Learning 3D Semantic Scene Graphs from 3D Indoor Reconstructions Wald arXiv (10 results)
- `websearch`: Hydra-Multi collaborative online construction of 3D scene graphs arXiv (10 results)
- `websearch`: SceneGraphFusion incremental 3D scene graph prediction RGB-D arXiv (10 results)
- `websearch`: OpenIN open-vocabulary instance-oriented navigation dynamic domestic environments arXiv (10 results)
- `websearch`: Open Scene Graphs for Open-World Object-Goal Navigation arXiv (10 results)
- `websearch`: DovSG Dynamic Open-Vocabulary 3D Scene Graphs arXiv (10 results)
- `websearch`: 3D scene graph update changing indoor scene change detection 3RScan arXiv 2024 2025 (10 results)
- `websearch`: open-vocabulary 3D scene graph ScanNet++ small objects anchor support relation arXiv (10 results)
- `websearch`: SG-Nav OR KeySG OR ChangeSG OR SGAligner 3D scene graph arXiv (10 results)

### T2-living-graphs — 33 candidates; queries by mode: arxiv-api 3, websearch 15, semantic-scholar 1

- `arxiv-api`: all:"Living Scenes" AND all:scene AND all:change (2 results)
- `arxiv-api`: all:3RScan AND all:scene AND all:graph AND all:change (8 results)
- `arxiv-api`: Khronos / DovSG / long-term object rearrangement / lifelong semantic mapping / change detection 3D scene graph / dynamic scene graph open-vocabulary update (0 results)
- `websearch`: Khronos spatio-temporal metric-semantic SLAM dynamic scene graph arXiv (10 results)
- `websearch`: DovSG dynamic open-vocabulary 3D scene graphs long-term language-guided mobile manipulation (10 results)
- `websearch`: 3D scene graph change detection object rearrangement update 2025 arXiv (10 results)
- `websearch`: RIO 3D Object Instance Re-Localization in Changing Indoor Environments Wald 3RScan arXiv (10 results)
- `websearch`: open-vocabulary 3D scene graph incremental update lifelong changing environments object removal insertion 2025 2026 (10 results)
- `websearch`: long-term semantic mapping multi-session object-level map semi-static objects change detection arXiv 2025 (10 results)
- `websearch`: scene change detection between scans 3D object-level changes 3RScan ScanNet++ benchmark 2025 arXiv (10 results)
- `websearch`: DynaMem online dynamic spatio-semantic memory open world mobile manipulation arXiv (10 results)
- `websearch`: 3D scene graph updating changing environments vision-language model object relocation detection embodied arXiv 2026 (10 results)
- `websearch`: RoboEXP action-conditioned scene graph; ReScene OR 4D scene graph rescan (10 results)
- `websearch`: Gaussian splatting object relocalization changing scenes multi-object rearrangement follow-up Living Scenes (10 results)
- `websearch`: Perpetua multi-hypothesis persistence modeling semi-static objects (10 results)
- `websearch`: ReScene4D temporally consistent 4D semantic instance segmentation 3RScan (10 results)
- `websearch`: 3D scene graph long-term multi-session localization changing environments 3RScan (10 results)
- `websearch`: Living Scenes project page code github (10 results)
- `semantic-scholar`: graph/v1/paper/batch with ARXIV ids for all candidates (title, year, venue, authors, externalIds) (50 results)

### T3-lifting-fusion — 34 candidates; queries by mode: arxiv-api 2, semantic-scholar 2, webfetch 3, websearch 27

- `arxiv-api`: ti:OpenMask3D (and 11 other ti: seed title queries) (1 results)
- `arxiv-api`: all:Open3DIS, all:SAI3D, all:MaskClustering, all:OVIR-3D, all:ConceptFusion, all:Open-YOLO+3D, all:SAM2Object, all:Any3DIS, all:PoVo, all:OpenTrack3D (0 results)
- `semantic-scholar`: search: Open3DIS open-vocabulary 3D instance segmentation (0 results)
- `semantic-scholar`: arXiv:2411.16183 citations (0 results)
- `webfetch`: `curl https://arxiv.org/abs/<id> for 41 ids (all candidates)` (41 results)
- `websearch`: Open3DIS open-vocabulary 3D instance segmentation arXiv (10 results)
- `websearch`: MaskClustering view consensus mask graph open-vocabulary 3D instance segmentation arXiv (10 results)
- `websearch`: Open-YOLO 3D efficient open-vocabulary 3D instance segmentation 2D object detection arXiv (10 results)
- `websearch`: Any3DIS class-agnostic 3D instance segmentation 2D mask tracking arXiv (10 results)
- `websearch`: open-vocabulary 3D instance segmentation small objects recall ScanNet++ 2025 arXiv (10 results)
- `websearch`: SAI3D Segment Any Instance in 3D Scenes arXiv (10 results)
- `websearch`: OVIR-3D open-vocabulary 3D instance retrieval without training on 3D data arXiv (10 results)
- `websearch`: ConceptFusion open-set multimodal 3D mapping arXiv (10 results)
- `websearch`: SAM3D Segment Anything in 3D scenes Yang 2023 arXiv (10 results)
- `websearch`: SAM2Object consolidating view consistency via SAM2 ... arXiv (10 results)
- `websearch`: PoVo open-vocabulary 3D instance segmentation arXiv 2025 (10 results)
- `websearch`: OpenScene 3D scene understanding with open vocabularies arXiv (10 results)
- `websearch`: MV3DIS multi-view mask matching ... 2604.08916 (10 results)
- `websearch`: 3D instance segmentation small objects ScanNet++ long-tail tiny objects open-vocabulary lifting 2D masks (10 results)
- `websearch`: training-free 2D-to-3D instance fusion SAM 2 open-vocabulary 3D instance segmentation 2025 arXiv RGB-D multi-view (10 results)
- `websearch`: Gaussian Grouping OpenGaussian open-vocabulary 3D instance segmentation Gaussian splatting arXiv (10 results)
- `websearch`: ConceptGraphs open-vocabulary 3D scene graphs perception and planning arXiv (10 results)
- `websearch`: MaskClustering improved successor ... 2025 (10 results)
- `websearch`: SceneFun3D fine-grained functionality affordance 3D scenes small objects handles arXiv (10 results)
- `websearch`: OpenIns3D snap and lookup 3D open-vocabulary instance segmentation arXiv (10 results)
- `websearch`: online incremental open-vocabulary 3D instance mapping RGB-D object-level mapping fusion SAM CLIP 2024 2025 arXiv (10 results)
- `websearch`: SAM 3 Segment Anything with concepts open-vocabulary 3D instance segmentation lifting (10 results)
- `websearch`: SAM 3 text prompts 3D instance segmentation point cloud lifting multi-view ScanNet++ 2026 arXiv (10 results)
- `websearch`: zero-shot 3D instance segmentation view-consistent mask lifting small objects depth noise occlusion ... iPhone depth (10 results)
- `websearch`: open-vocabulary 3D instance segmentation 2026 arXiv Grounding DINO SAM training-free benchmark ScanNet++ small objects improvement (10 results)
- `websearch`: Open-Vocabulary 3D object detection small objects 3D scene graph ScanNet++ lifting 2D detections object fusion arXiv 2025 (10 results)
- `websearch`: arXiv 2026 open-vocabulary 3D instance segmentation outperforms Open3DIS Any3DIS MaskClustering ... (10 results)
- `webfetch`: https://arxiv.org/abs/2512.03532 (1 results)
- `webfetch`: https://arxiv.org/abs/2604.20395 (1 results)

### T4-2d-frontend — 32 candidates; queries by mode: arxiv-api 4, websearch 10, webfetch 3, semantic-scholar 1

- `arxiv-api`: id_list: 2303.05499,2401.14159,2401.10891,2401.17270,2405.10300,2408.00714,2304.02643,2511.16719,... (seed check) (16 results)
- `arxiv-api`: all:"open-vocabulary" AND all:"small object" AND all:detection (12 results)
- `arxiv-api`: all:"open-vocabulary" AND all:tiny AND all:"object detection" (0 results)
- `arxiv-api`: SAHI slicing; hallucination open-vocabulary detection; Grounding DINO small objects; SAM 3 open-vocabulary; false positives absent; Segment Anything small objects evaluation (0 results)
- `websearch`: Slicing Aided Hyper Inference SAHI small object detection arXiv (10 results)
- `websearch`: SAM 3 vs Grounding DINO small objects open-vocabulary evaluation indoor failure hallucination arXiv 2026 (10 results)
- `websearch`: open-vocabulary object detection small objects benchmark Grounding DINO OWLv2 YOLO-World performance drop tiny objects (10 results)
- `websearch`: OVDEval benchmark open-vocabulary detection fine-grained negative prompts Grounding DINO fails arXiv (10 results)
- `websearch`: SAM 3 evaluation small objects zero-shot text prompt segmentation benchmark failure cases arXiv 2026 (10 results)
- `websearch`: DINO-X unified vision model open-world detection arXiv; MM-Grounding-DINO; LLMDet; T-Rex2 (10 results)
- `websearch`: SAM 2 small object segmentation degraded performance tiny objects video segmentation analysis arXiv (10 results)
- `websearch`: Grounded-SAM-2 github IDEA-Research Grounding DINO 1.6 Pro small objects (10 results)
- `websearch`: open-vocabulary detection hallucination absent object prompt false positive Grounding DINO benchmark negative queries (10 results)
- `websearch`: "Fantastic Tractor-Dogs and How Not to Find Them With Open-Vocabulary Detectors" arxiv (10 results)
- `webfetch`: `https://arxiv.org/abs/<id> metadata for about 45 ids (curl, citation_* meta tags)` (45 results)
- `webfetch`: https://iclr.cc/virtual/2026/poster/10007873 (1 results)
- `webfetch`: https://arxiv.org/abs/2608.17633 and https://arxiv.org/abs/2610.27479 (abstract summaries) (2 results)
- `semantic-scholar`: POST /graph/v1/paper/batch for about 20 arXiv ids (0 results)

### T5-relations — 38 candidates; queries by mode: arxiv-api 4, semantic-scholar 1, websearch 8, webfetch 1

- `arxiv-api`: all:"scene graph" AND all:"open-vocabulary" AND all:3D (date-sorted) (30 results)
- `arxiv-api`: all:3DSSG AND all:"scene graph" (15 results)
- `arxiv-api`: open-vocabulary scene graph relationship 3D (15 results)
- `arxiv-api`: several VLM spatial benchmark, SpatialVLM, SpatialRGPT, 3D-LLM, support relation queries (0 results)
- `semantic-scholar`: SpatialVLM, SpatialRGPT, SGPN, 3D-LLM search (0 results)
- `websearch`: SpatialVLM arXiv (10 results)
- `websearch`: SpatialRGPT arXiv (10 results)
- `websearch`: SGFN / SceneGraphFusion / SGPN / 3DSSG (10 results)
- `websearch`: 3D-LLM arXiv (10 results)
- `websearch`: VLM fail spatial relations benchmark 3D scene (10 results)
- `websearch`: VLM verify spatial relations 3D scene graph (10 results)
- `websearch`: 3DSRBench; VSI-Bench; SPAR/SpatialScore; Qwen3-VL (30 results)
- `websearch`: Open3DSG follow-ups, LLM scene graph support/containment (20 results)
- `webfetch`: `curl https://arxiv.org/abs/<id> for 45 ids, parsing citation_title, author, date` (45 results)

### T6-association — 31 candidates; queries by mode: arxiv-api 2, semantic-scholar 1, websearch 10, webfetch 1

- `arxiv-api`: all:ConceptGraphs / all:SGAligner / all:"SG-Reg" / all:Fusion++ volumetric object-level SLAM (5 results)
- `arxiv-api`: seven follow-up queries (open-vocabulary object SLAM association; scene graph updating/registration/change detection; object re-identification CLIP) (0 results)
- `semantic-scholar`: batch metadata POST for 18 arXiv ids (0 results)
- `websearch`: OVO-SLAM open-vocabulary online 3D semantic SLAM arXiv (10 results)
- `websearch`: open-vocabulary 3D scene graph data association object re-identification CLIP embedding incremental mapping arXiv 2025 (10 results)
- `websearch`: 3D scene graph update changing environment object relocalization re-insertion arXiv 2024 2025 (10 results)
- `websearch`: EmbodiedSAM online 3D instance segmentation; OnlineAnySeg; MaskClustering view consensus instance merging arXiv (10 results)
- `websearch`: Khronos spatio-temporal metric-semantic SLAM change detection; Hydra-Multi; object-level change detection scene graph arXiv (10 results)
- `websearch`: scene graph localization matching object nodes SceneGraphLoc / graph matching object-level relocalization arXiv 2024 2025 (10 results)
- `websearch`: object-level SLAM data association Hungarian CLIP DINOv2 open-vocabulary object map 2025 arXiv (10 results)
- `websearch`: MaskClustering view consensus 3D instance segmentation open-vocabulary CVPR 2024 arXiv (10 results)
- `websearch`: Clip-Loc OR Clip-Clique OR object-level relocalization open-vocabulary scene graph registration SG-Reg follow-up (10 results)
- `websearch`: semi-static scene graph object persistence re-identification moved objects open-vocabulary mapping arXiv 2025 2026 (10 results)
- `webfetch`: `curl arxiv.org/abs/<id> for 40 ids to confirm title, author, date, comments` (40 results)

### T7-datasets-metrics — 32 candidates; queries by mode: arxiv-api 5, semantic-scholar 2, websearch 7, webfetch 1

- `arxiv-api`: all:"ScanNet++" (15 results)
- `arxiv-api`: all:3RScan AND all:scene graph (10 results)
- `arxiv-api`: id_list of 15 guessed ids (ScanNet200, RIO, 3DSSG, Replica, OpenMask3D, ConceptGraphs plus 9 wrong guesses) (15 results)
- `arxiv-api`: `id_list: 2312.10671 etc. verified via abs pages (curl arxiv.org/abs/<id>) for 25 ids` (25 results)
- `arxiv-api`: 4 further title/keyword queries (open-vocab 3D instance seg, scene graph change, iPhone LiDAR depth, depth completion) (0 results)
- `semantic-scholar`: Open3DIS open-vocabulary 3D instance segmentation 2D masks (5 results)
- `semantic-scholar`: 3 other queries (open-vocab 3D inst seg ScanNet200, scene graph change relocalization, iPhone LiDAR depth) (0 results)
- `websearch`: open-vocabulary 3D instance segmentation ScanNet200 head common tail AP benchmark 2025 (10 results)
- `websearch`: 3D scene graph change detection object relocalization changing indoor scenes benchmark (10 results)
- `websearch`: iPhone LiDAR depth accuracy indoor evaluation ARKit depth small objects (10 results)
- `websearch`: ScanNet++ v2 iPhone RGB-D benchmark open-vocabulary small objects (10 results)
- `websearch`: open-vocabulary 3D scene graph evaluation ScanNet++ Replica object recall relation recall (10 results)
- `websearch`: ScanNet++ iPhone depth LiDAR noise vs laser scan, depth completion mobile RGB-D (10 results)
- `websearch`: dynamic 3D scene graph update object insertion removal Hydra Khronos HOV-SG (10 results)
- `webfetch`: HTTP HEAD-style check of https://scannetpp.mlsg.cit.tum.de/scannetpp/ (curl status 200) (1 results)

### X-citations — 30 candidates; queries by mode: semantic-scholar 7, arxiv-api 1

- `semantic-scholar`: paper/arXiv:{2309.16650,2403.17846,2306.13631,2401.07745,2312.10671} metadata (id verification) (5 results)
- `semantic-scholar`: citations of arXiv:2309.16650 (ConceptGraphs), limit 1000 (839 results)
- `semantic-scholar`: citations of arXiv:2312.10671 (Open3DIS), limit 1000 (196 results)
- `semantic-scholar`: citations of arXiv:2306.13631 (OpenMask3D), limit 1000 (0 results)
- `semantic-scholar`: citations of arXiv:2401.07745 (MaskClustering), limit 1000 (0 results)
- `semantic-scholar`: citations of arXiv:2403.17846 (HOV-SG), limit 1000 (0 results)
- `semantic-scholar`: POST paper/batch for 34 and 7 candidate ids (title, year, venue, authors) (41 results)
- `arxiv-api`: id_list batch of 34 ids (0 results)

### X-lists — 33 candidates; queries by mode: websearch 5, github 1, webfetch 2, arxiv-api 1, semantic-scholar 1

- `websearch`: awesome 3D scene graph github list papers (15 results)
- `websearch`: awesome open-vocabulary 3D scene understanding github (10 results)
- `websearch`: awesome open vocabulary 3D scene graph robot semantic mapping papers list github 2025 (10 results)
- `websearch`: survey open-vocabulary 3D scene understanding foundation models 2025 arXiv (10 results)
- `websearch`: 3D scene graph ScanNet++ iPhone RGB-D open-vocabulary small objects update scene graph benchmark (10 results)
- `github`: https://github.com/DennisRotondi/awesome-3D-scene-graphs (WebFetch, both text halves) (200 results)
- `webfetch`: https://3dscenegraphs.com (0 results)
- `arxiv-api`: all:scene graph AND all:survey AND all:3D (0 results)
- `semantic-scholar`: POST /graph/v1/paper/batch for 34 arXiv ids (0 results)
- `webfetch`: `https://arxiv.org/abs/<id> for ~45 ids (metadata via citation_* meta tags)` (45 results)

## Coverage limits

- The corpus is a **selection**, not a systematic review: 207 unique candidates were found and 68 carded (67 are kept). Triage targeted 45-55 papers, and some candidates were dropped for budget only. The list of dropped candidates is not included.
- Year emphasis: 2024-2026, with classics kept where the pipeline depends on them. No hard year cut-off.
- The arXiv API and Semantic Scholar rate-limited the queries (HTTP 429), so many returned nothing; web search carried most of the discovery, which favours papers with good web visibility.
- Most candidates were judged from abstract-page metadata and search snippets; each card states how much was read (`read_depth`).
- Round-2 cap: at most 12 critic suggestions were carded. Left out by the cap: 3D Dynamic Scene Graphs: Actionable Spatial Perception with Places, Objects, and Humans; Towards Large-Scale Small Object Detection: Survey and Benchmarks (SODA); Cross-Visibility-Gap Identity Persistence for 4D Scene Graphs (CVG-SGM). The first was then carded manually; SODA (a remote-sensing/driving small-object survey) and CVG-SGM (a 2026 4D scene-graph preprint) were not.
- Gaps the triage noted (no dedicated paper found):
  - Point-cloud cleaning for iPhone LiDAR: flying pixels at mask edges, depth-RGB resolution mismatch (256x192 vs 1920x1440), DBSCAN/statistical outlier parameter choice; no dedicated paper found.
  - Sensor depth vs mesh-rendered depth for lifting accuracy: only Has Anything Changed touches render-and-compare.
  - Independent evaluation of SAM 3 vs Grounding DINO + SAM 2 on indoor small objects: no study found.
  - Embedding choice for re-identifying small objects (CLIP vs DINOv2 vs SigLIP) in node matching: no comparison paper.
  - Geometric heuristics for on/in support and containment beyond RelWitness/3DSSG; no ScanNet++ thing-anchor GT source identified.
  - Single-image insertion with ARKit pose drift: little direct work.
  - Metrics for controlled remove/re-insert benchmarks (matching thresholds by class and 3D distance) are not standardized; protocol must be assembled from DovSG, DynamicGSG and Lost & Found.
