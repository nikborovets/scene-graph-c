# Required comparisons after the evaluation run: depth source, oracle ceilings, reporting breakdowns

## Pre-declaration (2026-12-14)

This section is written and committed before any run below. It lists every run and every statistic. Nothing is selected among them: no operating point, threshold or frame policy is chosen from these results. The frozen configs (`configs/frozen/sam3.json`, `configs/frozen/gdino_sam2.json`) stay as they are, and the evaluation results of notebook 07 stand. The coordinator asked for this list (2026-12-14) as the last experiments before the write-up. Anything beyond it is future work.

### Mechanism

- Each changed config is a declared **analysis variant**: a file under `configs/frozen/analysis/` with these fields:
  - its base frozen file and that file's sha1;
  - the declared changes;
  - the full resulting config;
  - the vocabulary sha1.
- **The guard admits a variant on an evaluation scene only if all of these hold:**
  - the base file is unchanged;
  - the stored config equals the base config with exactly the declared changes;
  - the changes touch only `depth_source`, `frames_policy_eval` and `segmenter` (to `oracle`).
- Recorded in D-6.
- **Frame filter for the analysis runs:** `frames_policy_eval = pose_rule` (D-33, the mesh-based evaluation-side frame filter) is allowed for real segmenters here as well. It is never part of an operating point.

### Runs

One commit, seeds 0–2, frozen downstream settings throughout, on five scenes:
- selection: cc5237fd77, acd95847c5, f9f95681fd;
- evaluation: 0d2ee665be, 9071e139d9.

| Id | Config | Scenes | New runs |
|---|---|---|---|
| R0 | frozen `sam3` and `gdino_sam2` as they are (iPhone depth, all frames) | 3 selection | 6; a reproduction check: must be byte-identical to the notebook 06 final runs. The evaluation-scene runs of notebook 07 are reused, not repeated. |
| A1-m | depth `mesh`, frames `all` | 5 | 10 |
| A1-p | depth `iphone`, frames `pose_rule` | 5 | 10 |
| A1-mp | depth `mesh`, frames `pose_rule` | 5 | 10 |
| A2 | segmenter `oracle` (rendered GT masks), the downstream of each frozen config, iPhone depth, frames `all` | 5 | 10 |

- **Variants:** A1-m, A1-p and A1-mp are each applied to both frozen configs (6 variant files). A2 is applied with each config's downstream: 2 variant files, `oracle_sam3dn` and `oracle_gdinodn`.
- **Total:** 46 runs, CPU (mesh rendering on GPU 0), about 1–2 h.
- **A2 on the selection scenes:** these were added so that the selection numbers also have a ceiling next to them. They are cheap and declared here.

### Statistics

**H-1 verdict** (`docs/hypotheses.md`, as declared):
- SAM 3, the two evaluation scenes, seeds 0–2.
- Recall at τ = 0.25, class-aware.
- Paired difference rendered − iPhone per (scene, seed), averaged over the 6 pairs.
- 95 % paired bootstrap:
  - 10,000 resamples, numpy seed 0;
  - removed things resampled with replacement within each (scene, seed);
  - the same resample applied to both depth conditions.
- **Verdict:**
  - refuted if the mean ≤ 0;
  - supported if the interval excludes 0 and the mean > 0;
  - otherwise inconclusive.
- **Frame policies:** computed twice, on `pose_rule` frames (A1-p vs A1-mp) and on all frames (R0/notebook 07 vs A1-m), as D-33 requires. Both verdicts are stated. If they differ, both are reported and neither is preferred.

**H-2 verdict:**
- SAM 3, evaluation scenes, τ = 0.5, class-aware.
- **Centroid error:**
  - things matched (TP) in both depth conditions in the same seed;
  - per thing, centroid error iPhone − rendered;
  - the statistic is the median of these paired differences.
- **Interval:** 95 % bootstrap over (scene, seed, thing) units, 10,000 resamples, seed 0.
- **Recall drop:** rendered − iPhone recall at τ = 0.5, mean over the 6 (scene, seed) pairs, in points.
- **Verdict:**
  - refuted if the median increase < 2 cm or the recall drop ≥ 5 points;
  - inconclusive if ≥ 2 cm but the interval includes 0;
  - supported otherwise.
- **Frame policies:** both, as for H-1.

**Secondary** (reported, no verdict): the same statistics for GDINO + SAM 2.1, and for both models on the three selection scenes.

**A2 ceilings:** for each run of R0 and notebook 07, the oracle run with the same downstream on the same scene. Reported side by side:
- F1, recall and in-vocabulary recall at τ = 0.25, class-aware;
- anchor accuracy over the removed things.

**A3 reporting breakdowns** (from existing run files only; no new pipeline runs). For the R0 and notebook 07 runs:
- τ = 0.1 / 0.25 / 0.5;
- class-aware vs class-agnostic;
- all removed things vs in-vocabulary removed things, always as separate columns;
- R-8 size groups (terciles fixed in `configs/benchmark.json`), recall per group;
- **recall vs frames visible**, for each removed thing:
  - frames visible = the stored frames of that model in which the thing covers ≥ 50 depth-resolution pixels of the GT id map;
  - matched or not at τ = 0.25, class-aware;
  - pooled per model over the five scenes and also per scene;
  - bins 0, 1–2, 3–5, 6–10, 11–25, 26–50, > 50.

## Results

To be appended below after the runs; the section above is not edited.

### Run record (2026-12-14)

- **Runs:** all 46 declared runs exited 0, in 3 CPU containers on the shared GPU server, about 35 min wall time.
- **Outputs:**
  - runs: `outputs/a8/o/runs/` on the server (not published);
  - launcher and logs: `outputs/a8/`.
- **Analysis:** `scripts/analyse_comparisons.py` (e973883) wrote `outputs/a8/comparisons.json`; a copy is in `docs/tables/comparisons.json`.
- **Tables:** `docs/tables/tables.md`, generated from that file by `scripts/make_report_tables.py`. No number below is typed by hand except in the prose, and the prose quotes the tables.
- **Revision:** every run records `a6629e932242-dirty-5ebc9ceab78e`.
  - The dirt is uncommitted files of a local dashboard, which is not part of this repository.
  - The Opus verifier checked that the server's `pipeline.py`, `run_pipeline.py`, `configs/frozen/**` and `vocabulary.json` match the commit and predate the first run.
- **R0 reproduction:** byte-identical. In all 6 selection-scene runs of the frozen configs, every file except `manifest.json` (`detections.npz` included) equals the notebook 06 re-runs.
- **Guard:** an adversarial Opus review of the new variant guard found loopholes, none of them used. The guard was hardened afterwards (5e800d3, D-6), and the 10 frozen files pass the hardened guard (`test_the_committed_frozen_files_pass_the_guard`). The hardening changes validation only, not computation, so nothing was re-run.
- **Statistics:** an independent Opus verifier recomputed every statistic below from the raw run files with its own code. It confirmed all numbers and verdicts and found no discrepancy. One wording fix was needed: the "16 lost in fusion" counts (seed, thing) units, not distinct things.

### Findings

**H-1 (declared: SAM 3, evaluation scenes): not supported.** Mesh-rendered depth does not measurably raise recall.
- **All frames:** mean paired recall difference (rendered − iPhone) at τ 0.25 is +0.014, 95 % CI [−0.022, +0.056]. Verdict: inconclusive.
- **Pose-rule frames:** −0.001 [−0.029, +0.034]. Verdict: refuted.
- **Fragility:** the two labels rest on very few things.
  - All frames: 5 discordant (seed, thing) pairs, 3 matched only with mesh and 2 only with iPhone.
  - Pose-rule frames: 3 discordant pairs.
  - One more mesh-only match would make the pose-rule verdict "inconclusive" too.
  - So the two frame policies do not differ in substance. Both say that the depth source is not where recall is lost.
- **Secondary (no verdict):**
  - SAM 3 on the selection scenes: −0.028 and −0.012.
  - GDINO + SAM 2.1: exactly 0 in every group. Its matched sets are identical per seed, although every centroid moves, because its losses happen before lifting.

**H-2 (declared: SAM 3, evaluation scenes): refuted.**
- **Centroid error:** the paired median increase at τ 0.5 (iPhone − rendered) is 1.16 cm in both frame policies, below the declared 2 cm.
  - CI [0.92, 2.50] cm with all frames, [0.92, 2.09] cm with pose-rule frames.
  - It rests on 22 and 24 (seed, thing) units, from 16 and 18 distinct things. The declared bootstrap treats them as independent, so the CI is narrow; the verdict does not depend on it.
- **Recall drop at τ 0.5:** +4.3 points (all frames) and +2.8 points (pose-rule frames). Both are below 5 points, so recall alone would not refute.
- **Interpretation:** iPhone depth costs about a centimetre of centroid accuracy, not the 2 cm hypothesised. Recall is limited elsewhere. On 9071e139d9 the SAM 3 centroid median at τ 0.5 is larger (16.9 cm iPhone vs 9.9 cm mesh), over few matches.

**Pose rule.** It drops 81 / 7 / 3 / 2 / 19 frames on cc5 / acd / f9f / 0d2 / 9071 and changes little.
- **cc5237fd77, SAM 3:** F1 0.298 → 0.200 (FP 36 → 60), the largest change. That scene has the bad-pose clusters (D-33), and dropping them changes which fragments pass fusion.
- **Rendered depth hides pose error (D-33).** The pose-rule column is therefore the fairer comparison, and its H-1 verdict is "refuted".

**Oracle-mask ceilings with the frozen downstream:**
- **SAM 3 downstream:**
  - With perfect masks, F1 is 0.875–1.000 on four scenes.
  - On 9071e139d9 it reaches only 0.691 (recall 0.667). There, 16 of 69 (seed, thing) units are lost in fusion even with GT masks: 11 by the k / support filter and 5 merged into another instance.
  - So the frozen min_support 0.8 and k 3 are themselves a ceiling on few-view scenes, not only the segmenter.
- **GDINO downstream** (support 0.2, gate 0.15):
  - Oracle recall is ≥ 0.96 everywhere.
  - F1 is only 0.52–0.91, because the permissive filter lets duplicates and fragments of remaining things through.
- **Anchor accuracy with oracle masks:** 0.65–1.00 over removed things. That is the relation stage's ceiling; given a match, it is rarely the bottleneck.

**Frames visible explain the held-out drop.**

*Note (2026-12-24, report revision 8): this heading claims too much. Leaving out the units seen in 25 frames or fewer closes only 27 % (SAM 3) and 37 % (Grounding DINO) of the pooled-recall gap between the selection and the evaluation scenes; things seen in more frames are still recalled about half as often. Report §4.2 now says "explain part of". The text below is as first written.*

- **Selection scenes:** every removed thing is visible (≥ 50 depth pixels) in more than 25 stored frames; the minimum is 33.
- **Evaluation scenes:** 55 of the 105 (seed, thing) units are visible in ≤ 25 frames.
  - SAM 3 matches 7 of these 55 and 14 of the other 50.
  - GDINO + SAM 2.1 matches 0 of the 55.
- **Pooled over the five scenes:** recall is 40/89 (SAM 3) and 34/89 (GDINO) above 50 frames. From 1 to 25 frames it is 3/35 (SAM 3) and 0/35 (GDINO).
- **The 0 bin:** four SAM 3 matches fall there. They are tiny 9071 things with a maximum coverage of 44–47 px, just under the 50 px cut.
- **Size** points the same way: the selection scenes' removed things are mostly large (44 of 63), while the evaluation scenes' are mostly small or medium (75 of 105).

**τ and class-agnostic.**
- Class-agnostic scoring raises SAM 3's F1 on 9071 from 0.188 to 0.316 at τ 0.25: many SAM 3 detections there are in the right place under the wrong class. *Corrected 2026-12-14 by the report verifier:* the 8 extra class-agnostic matches are 3 cups (GT label mug), 3 papers and 2 pictures (GT label poster), not books.
- Elsewhere the class-aware and class-agnostic numbers differ by ≤ 0.06 at τ 0.25.
- Recall over all removed things and over in-vocabulary things are reported separately: in-vocabulary recall on 0d2 is about twice the all-things recall.

## Conclusion

- **Depth source:** for small objects in this pipeline the depth source is not what limits recall.
  - **H-1 is not supported:** inconclusive with all frames, refuted with pose-rule frames.
  - **H-2 is refuted:** the cost is about 1 cm of centroid error, not 2.
- **Where the losses are:**
  - The binding constraints are the number of frames in which a small thing is visible (the support filter) and, for Grounding DINO, detection scores.
  - The held-out drop follows directly from the evaluation scenes having many few-view things. *(Note, 2026-12-24: only 27 % (SAM 3) and 37 % (Grounding DINO) of it; see the note under "Frames visible" above.)*
  - Even perfect masks would not recover those things under SAM 3's frozen support filter.
- **No selection was made among these runs.** The frozen configs and the notebook 07 numbers stand.

## Tables (generated)

#### Main results (frozen configs, iPhone depth, τ 0.25 class-aware)

| Model | Scene | F1 (seed mean) | P pooled [95 % CI] | R pooled [95 % CI] | In-vocab R pooled [95 % CI] | TP/FP/FN pooled |
|---|---|---|---|---|---|---|
| SAM 3 | cc5237fd77 (selection) | 0.298 | 0.22 [0.12–0.36] | 0.48 [0.28–0.68] | 0.48 [0.28–0.68] | 10/36/11 |
| SAM 3 | acd95847c5 (selection) | 0.380 | 0.38 [0.23–0.56] | 0.41 [0.25–0.59] | 0.52 [0.32–0.72] | 11/18/16 |
| SAM 3 | f9f95681fd (selection) | 0.233 | 0.14 [0.08–0.24] | 0.67 [0.42–0.85] | 1.00 [0.72–1.00] | 10/60/5 |
| SAM 3 | 0d2ee665be (evaluation) | 0.181 | 0.14 [0.08–0.25] | 0.25 [0.14–0.41] | 0.50 [0.29–0.71] | 9/54/27 |
| SAM 3 | 9071e139d9 (evaluation) | 0.188 | 0.21 [0.12–0.33] | 0.17 [0.10–0.28] | 0.20 [0.12–0.32] | 12/45/57 |
| SAM 3 | **mean: selection / evaluation** | **0.304 / 0.184** |  |  |  |  |
| GDINO + SAM 2.1 | cc5237fd77 (selection) | 0.498 | 0.53 [0.32–0.73] | 0.48 [0.28–0.68] | 0.48 [0.28–0.68] | 10/9/11 |
| GDINO + SAM 2.1 | acd95847c5 (selection) | 0.441 | 0.44 [0.28–0.63] | 0.44 [0.28–0.63] | 0.57 [0.37–0.76] | 12/15/15 |
| GDINO + SAM 2.1 | f9f95681fd (selection) | 0.153 | 0.11 [0.04–0.25] | 0.27 [0.11–0.52] | 0.40 [0.17–0.69] | 4/33/11 |
| GDINO + SAM 2.1 | 0d2ee665be (evaluation) | 0.226 | 0.28 [0.14–0.48] | 0.19 [0.10–0.35] | 0.39 [0.20–0.61] | 7/18/29 |
| GDINO + SAM 2.1 | 9071e139d9 (evaluation) | 0.101 | 0.40 [0.17–0.69] | 0.06 [0.02–0.14] | 0.07 [0.03–0.16] | 4/6/65 |
| GDINO + SAM 2.1 | **mean: selection / evaluation** | **0.364 / 0.163** |  |  |  |  |

#### Oracle-mask ceilings with the same downstream

| Downstream | Scene | F1 model | F1 oracle masks | R model | R oracle | Anchor acc. model | Anchor acc. baseline | Anchor acc. oracle |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.298 | 0.875 | 0.48 | 1.00 | 0.48 | 0.00 | 1.00 |
| SAM 3 | acd | 0.380 | 1.000 | 0.41 | 1.00 | 0.41 | 0.19 | 0.93 |
| SAM 3 | f9f | 0.233 | 1.000 | 0.67 | 1.00 | 0.47 | 0.00 | 0.80 |
| SAM 3 | 0d2 | 0.181 | 0.986 | 0.25 | 0.97 | 0.14 | 0.14 | 0.86 |
| SAM 3 | 9071 | 0.188 | 0.691 | 0.17 | 0.67 | 0.17 | 0.06 | 0.65 |
| GDINO + SAM 2.1 | cc5 | 0.498 | 0.618 | 0.48 | 1.00 | 0.48 | 0.05 | 1.00 |
| GDINO + SAM 2.1 | acd | 0.441 | 0.667 | 0.44 | 1.00 | 0.44 | 0.26 | 0.93 |
| GDINO + SAM 2.1 | f9f | 0.153 | 0.909 | 0.27 | 1.00 | 0.27 | 0.00 | 0.80 |
| GDINO + SAM 2.1 | 0d2 | 0.226 | 0.745 | 0.19 | 0.97 | 0.19 | 0.11 | 0.86 |
| GDINO + SAM 2.1 | 9071 | 0.101 | 0.522 | 0.06 | 0.96 | 0.06 | 0.06 | 0.94 |

#### Stage loss of removed things (pooled over seeds)

| Model | Scene | Removed (3 seeds) | Never segmented | Lost in lifting | Lost in fusion | Lost in association | Matched |
|---|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 21 | 1 | 0 | 9 | 1 | 10 |
| SAM 3 | acd | 27 | 1 | 0 | 14 | 1 | 11 |
| SAM 3 | f9f | 15 | 1 | 0 | 4 | 0 | 10 |
| SAM 3 | 0d2 | 36 | 12 | 0 | 13 | 2 | 9 |
| SAM 3 | 9071 | 69 | 25 | 0 | 28 | 4 | 12 |
| GDINO + SAM 2.1 | cc5 | 21 | 6 | 0 | 5 | 0 | 10 |
| GDINO + SAM 2.1 | acd | 27 | 10 | 0 | 5 | 0 | 12 |
| GDINO + SAM 2.1 | f9f | 15 | 9 | 0 | 1 | 1 | 4 |
| GDINO + SAM 2.1 | 0d2 | 36 | 23 | 0 | 6 | 0 | 7 |
| GDINO + SAM 2.1 | 9071 | 69 | 65 | 0 | 0 | 0 | 4 |

#### Depth source

| Model | Scene | R@0.25 iPhone / mesh, all frames | same, pose-rule frames | F1@0.25 iPhone / mesh | R@0.5 iPhone / mesh | Centroid median @0.5 (cm) iPhone / mesh |
|---|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.48 / 0.43 | 0.43 / 0.43 | 0.298 / 0.261 | 0.52 / 0.48 | 8.6 / 5.8 |
| SAM 3 | acd | 0.41 / 0.37 | 0.41 / 0.37 | 0.380 / 0.376 | 0.41 / 0.37 | 4.1 / 3.1 |
| SAM 3 | f9f | 0.67 / 0.67 | 0.67 / 0.67 | 0.233 / 0.261 | 0.67 / 0.67 | 1.8 / 1.2 |
| SAM 3 | 0d2 | 0.25 / 0.28 | 0.25 / 0.28 | 0.181 / 0.205 | 0.25 / 0.28 | 3.2 / 1.8 |
| SAM 3 | 9071 | 0.17 / 0.17 | 0.20 / 0.17 | 0.188 / 0.188 | 0.20 / 0.26 | 16.9 / 9.9 |
| GDINO + SAM 2.1 | cc5 | 0.48 / 0.48 | 0.48 / 0.48 | 0.498 / 0.498 | 0.48 / 0.48 | 5.9 / 4.4 |
| GDINO + SAM 2.1 | acd | 0.44 / 0.44 | 0.44 / 0.44 | 0.441 / 0.467 | 0.44 / 0.44 | 3.3 / 2.9 |
| GDINO + SAM 2.1 | f9f | 0.27 / 0.27 | 0.27 / 0.27 | 0.153 / 0.153 | 0.27 / 0.27 | 1.3 / 1.0 |
| GDINO + SAM 2.1 | 0d2 | 0.19 / 0.19 | 0.19 / 0.19 | 0.226 / 0.237 | 0.19 / 0.19 | 3.2 / 1.5 |
| GDINO + SAM 2.1 | 9071 | 0.06 / 0.06 | 0.06 / 0.06 | 0.101 / 0.101 | 0.06 / 0.06 | 1.0 / 1.2 |

#### H-1 / H-2

*Correction (2026-12-14, after the tutor's cross-check): the secondary rows below said "refuted". Secondary rows carry no verdict (see above and `docs/tables/tables.md`); their verdict cells now read "– (no verdict)". The numbers are unchanged.*

| Model | Scenes | Frames | Role | H-1: ΔR@0.25 rendered − iPhone [95 % CI] | H-1 | H-2: paired things | H-2: median Δcentroid iPhone − rendered, cm [95 % CI] | R@0.5 drop, points | H-2 |
|---|---|---|---|---|---|---|---|---|---|
| SAM 3 | evaluation | all | **declared** | +0.014 [-0.022, +0.056] | inconclusive | 22 | +1.16 [+0.92, +2.50] | +4.3 | refuted |
| SAM 3 | evaluation | pose_rule | **declared** | -0.001 [-0.029, +0.034] | refuted | 24 | +1.16 [+0.92, +2.09] | +2.8 | refuted |
| SAM 3 | selection | all | secondary | -0.028 [-0.072, +0.000] | – (no verdict) | 30 | +0.53 [-0.26, +0.98] | -2.8 | – (no verdict) |
| SAM 3 | selection | pose_rule | secondary | -0.012 [-0.037, +0.000] | – (no verdict) | 31 | +0.58 [-0.07, +1.01] | -1.2 | – (no verdict) |
| GDINO + SAM 2.1 | evaluation | all | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 11 | +0.22 [+0.20, +1.82] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | evaluation | pose_rule | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 11 | +0.22 [+0.20, +1.82] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | selection | all | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 26 | +0.94 [+0.56, +2.17] | +0.0 | – (no verdict) |
| GDINO + SAM 2.1 | selection | pose_rule | secondary | +0.000 [+0.000, +0.000] | – (no verdict) | 26 | +0.76 [+0.36, +1.74] | +0.0 | – (no verdict) |

#### Recall vs frames visible (matched / removed, pooled over seeds)

| Model | Scenes | 0 frames | 1-2 frames | 3-5 frames | 6-10 frames | 11-25 frames | 26-50 frames | >50 frames |
|---|---|---|---|---|---|---|---|---|
| SAM 3 | 5 scenes | 4/20 | 1/3 | 1/9 | 0/14 | 1/9 | 5/24 | 40/89 |
| SAM 3 | selection | – | – | – | – | – | 2/4 | 29/59 |
| SAM 3 | evaluation | 4/20 | 1/3 | 1/9 | 0/14 | 1/9 | 3/20 | 11/30 |
| SAM 3 | cc5 | – | – | – | – | – | – | 10/21 |
| SAM 3 | acd | – | – | – | – | – | 0/2 | 11/25 |
| SAM 3 | f9f | – | – | – | – | – | 2/2 | 8/13 |
| SAM 3 | 0d2 | – | 0/1 | 0/1 | – | – | 2/14 | 7/20 |
| SAM 3 | 9071 | 4/20 | 1/2 | 1/8 | 0/14 | 1/9 | 1/6 | 4/10 |
| GDINO + SAM 2.1 | 5 scenes | 0/20 | 0/3 | 0/9 | 0/14 | 0/9 | 3/24 | 34/89 |
| GDINO + SAM 2.1 | selection | – | – | – | – | – | 1/4 | 25/59 |
| GDINO + SAM 2.1 | evaluation | 0/20 | 0/3 | 0/9 | 0/14 | 0/9 | 2/20 | 9/30 |
| GDINO + SAM 2.1 | cc5 | – | – | – | – | – | – | 10/21 |
| GDINO + SAM 2.1 | acd | – | – | – | – | – | 0/2 | 12/25 |
| GDINO + SAM 2.1 | f9f | – | – | – | – | – | 1/2 | 3/13 |
| GDINO + SAM 2.1 | 0d2 | – | 0/1 | 0/1 | – | – | 2/14 | 5/20 |
| GDINO + SAM 2.1 | 9071 | 0/20 | 0/2 | 0/8 | 0/14 | 0/9 | 0/6 | 4/10 |

#### Recall by size group (R-8 terciles; matched / removed)

| Model | Scenes | small | medium | large |
|---|---|---|---|---|
| SAM 3 | selection | 4/8 | 5/11 | 22/44 |
| SAM 3 | evaluation | 11/40 | 1/35 | 9/30 |
| GDINO + SAM 2.1 | selection | 4/8 | 4/11 | 18/44 |
| GDINO + SAM 2.1 | evaluation | 2/40 | 0/35 | 9/30 |

#### τ and class-aware vs class-agnostic

| Model | Scene | F1 τ 0.1 aware / agnostic | F1 τ 0.25 | F1 τ 0.5 | R@0.25 all / in-vocab |
|---|---|---|---|---|---|
| SAM 3 | cc5 | 0.150 / 0.179 | 0.298 / 0.327 | 0.328 / 0.357 | 0.48 / 0.48 |
| SAM 3 | acd | 0.309 / 0.348 | 0.380 / 0.419 | 0.380 / 0.495 | 0.41 / 0.50 |
| SAM 3 | f9f | 0.233 / 0.233 | 0.233 / 0.233 | 0.233 / 0.233 | 0.67 / 1.00 |
| SAM 3 | 0d2 | 0.181 / 0.202 | 0.181 / 0.202 | 0.181 / 0.241 | 0.25 / 0.49 |
| SAM 3 | 9071 | 0.141 / 0.173 | 0.188 / 0.316 | 0.219 / 0.411 | 0.17 / 0.20 |
| GDINO + SAM 2.1 | cc5 | 0.451 / 0.451 | 0.498 / 0.498 | 0.498 / 0.549 | 0.48 / 0.48 |
| GDINO + SAM 2.1 | acd | 0.367 / 0.367 | 0.441 / 0.441 | 0.441 / 0.553 | 0.44 / 0.57 |
| GDINO + SAM 2.1 | f9f | 0.153 / 0.192 | 0.153 / 0.192 | 0.153 / 0.270 | 0.27 / 0.42 |
| GDINO + SAM 2.1 | 0d2 | 0.226 / 0.226 | 0.226 / 0.226 | 0.226 / 0.226 | 0.19 / 0.38 |
| GDINO + SAM 2.1 | 9071 | 0.101 / 0.101 | 0.101 / 0.101 | 0.101 / 0.101 | 0.06 / 0.07 |
