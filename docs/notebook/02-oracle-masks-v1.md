# Oracle-mask pipeline, first end-to-end run (v1), exploratory

- commit: see the commit that adds this file (code as run: REVISION `08a5cc8ff6fa-dirty-4d4efb92b262`) · script: `scripts/run_pipeline.py` · config: `configs/benchmark.json` · raw: `$SGC_OUTPUTS/runs/` on the GPU server (not in git; layout in `docs/run_outputs.md`)
- scene: cc5237fd77 (development, all 583 COLMAP frames); extra checks on acd95847c5 and f9f95681fd; evaluation scenes not run · seeds 0, 1, 2 (7 of 28 things removed per seed) · wall-clock ≈ 6 s per run on CPU · GPU hours 0
- written by Sonnet agents, checked by an Opus agent that re-derived every number from the run files and ran a leakage test (it moved the removed things' mesh far away: `g_out` was byte-identical).

## Question
Where does the pipeline lose objects when segmentation is perfect? GT instance ids rendered from the mesh serve as masks (R-1, minimal form). This separates geometry, fusion and association errors from segmentation errors, gives the ceiling for both segmenters, and answers whether iPhone depth lags RGB.

## Hypothesis
Exploratory.

## Setup
- Masks are GT instance ids at 256×192 (D-20) for all small things, removed or not. The pipeline must recognise the remaining ones as already in G'.
- Lifting with iPhone depth (offset 0), then cleaning (4 m range gate, flying-pixel filter, 1 px erosion, MAD in depth), greedy fusion per class (2 cm voxel overlap ≥ 0.2, else the nearest same-class object within `fuse_dist`, keep ≥ k detections), association to G' by class + centroid gate g (Hungarian), the frozen D-32 rule with GT anchor planes, insertion, then scoring (D-3).
- Development parameters by one rule, max class-aware F1 at τ = 0.25 m on cc5237fd77: k ∈ {1, 2, 3}, g ∈ {0.15, 0.25, 0.4}. A `fuse_dist` axis ∈ {0.1, 0.2, 0.3, 0.5} was added after seeing the fragmentation. The pick, k = 3, g = 0.15, fuse_dist = 0.3, lies on the grid edge, 0.006 F1 above the next cell. The numbers are in-sample.
- Reproduce: `just server-run 0 sh -c "python /repo/scripts/run_pipeline.py --scene cc5237fd77 --depth iphone --fusion greedy --k 3 --gate 0.15 --fuse-dist 0.3"`.

## Result
Class-aware, τ = 0.25 m, mean over 3 seeds (21 removed things):

| variant | objects | P | R | F1 | anchor acc. (type-aware, over TP) | trivial baseline | centroid err. (m) |
|---|---|---|---|---|---|---|---|
| iPhone depth, greedy fusion | 59 | 0.14 | 0.86 | 0.25 | 0.91 | 0.28 | 0.118 |
| iPhone depth, oracle fusion (fusion ceiling) | 28 | 0.84 | 1.00 | 0.91 | 0.71 | 0.24 | 0.070 |
| mesh depth, greedy, fuse_dist 0.1 (GT-geometry reference) | 32 | 0.57 | 0.95 | 0.71 | 1.00 | 0.25 | 0.035 |
| acd95847c5, iPhone, greedy (dev parameters) | 123 | 0.09 | 0.96 | 0.16 | 0.46 | 0.50 | 0.032 |
| f9f95681fd, iPhone, greedy (dev parameters) | 22 | 0.50 | 0.80 | 0.62 | 0.67 | 0.08 | 0.031 |

- **Recall bound:** visibility is not the limit. Every removed thing is visible, has a detection and is in a kept object, in all three scenes.
- **Greedy fusion is the bottleneck.** It produces 3.4 objects per thing; 20 objects merge several things. FP origin over 3 seeds: 66 pieces of remaining things, 32 merged objects, 9 extra pieces of removed things. The scorer called none of them a duplicate, because its gate was tied to g = 0.15 m (fixed now, D-9).
- **Recall 0.86 is inflated:** 12 of 18 TPs come from objects that merge several books.
- **Object boxes are bloated.** With oracle fusion the predicted box is a median 3.3× the GT box (mesh depth: 0.94×). The cause is whole masks landing on the wrong surface: 7.2 % of oracle masks in cc5237fd77 (12.4 % in acd95847c5) have a median distance above 20 cm from their instance with iPhone depth, against 0 % with mesh depth. These are small, often dark objects such as boxes, power strips, keyboards and paper. A bloated box gives a wrong z_min and footprint, so the frozen rule picks the wrong anchor. With oracle fusion, anchor accuracy drops from 1.0 (mesh depth) to 0.71.
- **Depth lag:** none detectable. Over 14,707 oracle masks of three scenes, offsets −1 and +1 are slightly worse than 0.
- **Caveat (D-33):** oracle masks on bad-pose frames do not cover the object in the photo. This run used all frames, so the ceiling mixes pose error in. The next version reports it on frames kept by the evaluation-side rule as well.

## Verdict
The geometry and the scoring are correct, and the GT of the removed things does not leak. With perfect masks the pipeline finds every object, but it fragments and merges them. Fusion and per-object geometry are the weak stages, not detection or visibility.

## Decision
- Fusion v2: per-object view rejection and robust geometry (quantile box), a post-merge pass, and point-overlap matching.
- Run the development grid again with the pose policy of D-33.
- Duplicate gate fixed at 0.25 m, and FP origin and TP purity reported (D-9).
- Mesh-depth runs are labelled as a GT-geometry reference.
