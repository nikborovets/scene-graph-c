# 15 — Precision–recall trade-off (post hoc experiment)

**Declared 2026-12-15, before any sweep run.**
- **Approval.** The author approved this experiment through the coordinator.
- **Status.** Post hoc and CPU only. It changes no frozen configuration; no new frozen configuration is made from it.
- **Fallback.** Report revision 3 is tagged `rev3-fallback` (83c3b18).

## Question

Each model is reported at one frozen point. Notebook 13 found two things:
- Loosening the thresholds raises recall but lowers F1 against the labels.
- Label precision is biased low, because 79–91 % of the large-set FPs are real objects. So a selection rule based on F1 against the labels leans towards strict settings.

This experiment asks:
- How much recall is available, and at what cost in label precision?
- Where available without new judging, what is that cost against what is in the room?

## Sweeps (fixed now)

- Stored detections are used, and the frozen downstream is unchanged except for the swept parameter.
- Every curve passes through the frozen point (*).

**SAM 3:**
- `segdet.min_score` ∈ {0.3, 0.4, 0.5, 0.6, 0.7\*, 0.8, 0.9}, at `min_support` 0.8;
- `support.min_support` ∈ {0 (off), 0.4, 0.5, 0.6, 0.7, 0.8\*, 0.9}, at `min_score` 0.7;
- both loosened together: (0.6, 0.7), (0.5, 0.6), (0.4, 0.5).

**Grounding DINO + SAM 2.1:**
- `segdet.min_score` ∈ {0.15, 0.2, 0.25, 0.3, 0.35, 0.4\*, 0.5, 0.6}, at `min_support` 0.2;
- `support.min_support` ∈ {0 (off), 0.1, 0.2\*, 0.3, 0.4, 0.5}, at `min_score` 0.4;
- both loosened together: (0.3, 0.1), (0.25, 0.1).

That is 16 SAM 3 settings and 15 Grounding DINO settings. Each runs with 3 seeds and is scored at τ = 0.25 m, class-aware.

## Scenes (fixed before either experiment runs; see notebook 14)

- **Development: the curve is built here and written down first.**
  - the 3 selection scenes: cc5237fd77, acd95847c5, f9f95681fd;
  - the 20 diagnosis-half scenes, positions 1–20 of `configs/held_out_b3.json`.
- **Confirmation, run once afterwards.**
  - The 20 confirmation-half scenes, positions 21–40.
  - They have only ever been run at the frozen points: notebook 12 and the audit of notebook 13. No threshold variation has touched them.
  - *(Note, 15 Dec night: apart from notebook 13's bigger-object side experiment, which ran the frozen SAM 3 thresholds with another vocabulary and every 2nd frame on four of them: bde1e479ad, 21d970d8de, c4c04e6d6c and ac48a9b736.)*
  - The same sweep is run once, unchanged.
- **Experiment 14** uses only diagnosis-half scenes, so it cannot spend the confirmation half.

## Measures

For every setting:
- **Pooled recall and precision** against the labels, pooled over scenes and seeds, with 95 % intervals.
- **The D-6 criterion:** the mean over scenes of the seed-mean F1.
- Both on development and on confirmation.

**Room precision.** Only where it needs no new judging, and only on the large-set scenes; the selection scenes have no adjudication.
- An FP of a swept setting inherits the verdict of an adjudicated item of notebook 13 (Opus final) when it has:
  - the same scene, model, seed and predicted class;
  - a centroid within 5 cm of that item's member at the same seed.
- Other FPs are unjudged.
- Room precision is given as two bounds, with the unjudged FPs counted as not real, or as real. Coverage, the share of judged FPs, is reported with it.

## Outputs and decisions

- **Outputs:**
  - one figure: recall against precision per model, with development and confirmation curves and the frozen point marked;
  - a table of all points;
  - two or three sentences in an addendum section of the report.
- **No decision rule selects a new operating point.** The curve is descriptive; the frozen points stay the headline.

## Order and cut-off

- **Order.** The development sweep runs while the segmentation of notebook 14 runs. The confirmation sweep runs after the development curve and its sentences are committed.
- **Cut-off.** Results analysed and verified by 08:00 on 2026-12-16 go into the report addendum. Anything later is described as running or future work.

## Development results (written 2026-12-15 15:03, before the confirmation sweep)

**Run.**
- Code: `outputs/n15/sweep.py` (one scene and model, every declared setting), `run.py` (queue), `members.py` (member table of the adjudicated items), `analyse.py` (pooled measures). It builds on the what-if code of notebook 13 (`outputs/a13/fn/fnlib.py`).
- Each setting recomputes the detections from the stored masks at its `min_score`, fuses them with the frozen fusion, applies the frozen `k` and the support rule as `pipeline.apply_support` does (0 = off), then association, insertion and the scorer for 3 seeds.
- CPU only: one container, 12 processes, about 15 minutes for the 46 scene–model jobs. Output: `outputs/n15/out/<scene>_<model>.json` and `outputs/n15/result_dev.json`; the table below is generated from the latter.

**Checks.**
- The frozen setting reproduces the stored TP / FP / FN of every scene, model and seed (46 of 46 jobs, 3 seeds each).
- Two points equal earlier numbers of notebook 13: the SAM 3 frozen D-6 criterion (0.193), and SAM 3 at `min_support` 0.5 (recall 0.302, D-6 0.166).
- Room precision at the frozen points: every FP is matched to an adjudicated member (coverage 1.00). On these 20 diagnosis-half scenes it is 0.81 (SAM 3) and 0.69 (GDINO), close to the 40-scene values of notebook 13 (0.83 and 0.69).

**Table.** Corrected after verification (see Verification below): 16 cells across both tables (11 here) had been rounded twice; the stored values were right. A value in parentheses after the room bounds is the lower bound when each adjudicated member may pass its verdict to one FP only; it is printed whenever it differs at two decimals. Development set: 3 selection scenes + 20 diagnosis-half scenes. Recall and label precision are pooled over scenes and seeds; the intervals come from a scene bootstrap (2,000 resamples). Room precision is on the 20 diagnosis-half scenes only. The bounds count the unjudged FPs as not real (lower) or as real (upper).

| Model | min_score | min_support | Recall [95 %] | Precision [95 %] | D-6 mean scene F1 | Room precision, all unlabelled: bounds (lower bound, one-to-one) | Judged share of FPs |
|---|---|---|---|---|---|---|---|
| SAM 3 | 0.3 | 0.8 | 0.370 [0.306, 0.477] | 0.113 [0.081, 0.161] | 0.156 | 0.42–0.91 (0.41) | 0.44 |
| SAM 3 | 0.4 | 0.5 | 0.469 [0.394, 0.592] | 0.093 [0.067, 0.137] | 0.141 | 0.30–0.94 (0.29) | 0.29 |
| SAM 3 | 0.4 | 0.8 | 0.288 [0.172, 0.463] | 0.104 [0.084, 0.129] | 0.152 | 0.46–0.90 | 0.51 |
| SAM 3 | 0.5 | 0.6 | 0.342 [0.221, 0.529] | 0.099 [0.083, 0.122] | 0.153 | 0.40–0.92 (0.39) | 0.43 |
| SAM 3 | 0.5 | 0.8 | 0.275 [0.163, 0.442] | 0.122 [0.100, 0.153] | 0.173 | 0.57–0.87 (0.56) | 0.65 |
| SAM 3 | 0.6 | 0.7 | 0.287 [0.171, 0.465] | 0.125 [0.103, 0.155] | 0.175 | 0.57–0.88 (0.56) | 0.65 |
| SAM 3 | 0.6 | 0.8 | 0.252 [0.147, 0.409] | 0.136 [0.108, 0.174] | 0.180 | 0.67–0.85 (0.66) | 0.79 |
| SAM 3 | 0.7 | 0 (off) | 0.437 [0.320, 0.620] | 0.067 [0.053, 0.085] | 0.105 | 0.24–0.95 (0.23) | 0.23 |
| SAM 3 | 0.7 | 0.4 | 0.318 [0.194, 0.512] | 0.110 [0.092, 0.137] | 0.161 | 0.46–0.90 | 0.51 |
| SAM 3 | 0.7 | 0.5 | 0.302 [0.183, 0.486] | 0.119 [0.098, 0.147] | 0.166 | 0.51–0.89 | 0.57 |
| SAM 3 | 0.7 | 0.6 | 0.284 [0.169, 0.466] | 0.131 [0.109, 0.160] | 0.176 | 0.59–0.87 | 0.69 |
| SAM 3 | 0.7 | 0.7 | 0.255 [0.149, 0.419] | 0.141 [0.110, 0.176] | 0.179 | 0.68–0.84 | 0.82 |
| SAM 3 **(frozen)** | 0.7 | 0.8 | 0.232 [0.138, 0.374] | 0.160 [0.121, 0.208] | 0.193 | 0.81 | 1.00 |
| SAM 3 | 0.7 | 0.9 | 0.167 [0.099, 0.281] | 0.161 [0.123, 0.209] | 0.176 | 0.86 | 1.00 |
| SAM 3 | 0.8 | 0.8 | 0.172 [0.099, 0.291] | 0.169 [0.129, 0.212] | 0.175 | 0.84–0.86 | 0.98 |
| SAM 3 | 0.9 | 0.8 | 0.083 [0.038, 0.153] | 0.168 [0.106, 0.259] | 0.129 | 0.88 | 1.00 |
| GDINO | 0.15 | 0.2 | 0.376 [0.239, 0.592] | 0.062 [0.053, 0.073] | 0.106 | 0.11–0.97 (0.10) | 0.08 |
| GDINO | 0.2 | 0.2 | 0.344 [0.222, 0.549] | 0.093 [0.080, 0.108] | 0.146 | 0.16–0.96 | 0.12 |
| GDINO | 0.25 | 0.1 | 0.329 [0.210, 0.534] | 0.106 [0.093, 0.121] | 0.156 | 0.19–0.95 | 0.15 |
| GDINO | 0.25 | 0.2 | 0.302 [0.189, 0.499] | 0.132 [0.116, 0.149] | 0.171 | 0.24–0.93 | 0.21 |
| GDINO | 0.3 | 0.1 | 0.285 [0.169, 0.485] | 0.145 [0.126, 0.167] | 0.183 | 0.28–0.91 | 0.27 |
| GDINO | 0.3 | 0.2 | 0.264 [0.153, 0.458] | 0.183 [0.155, 0.211] | 0.205 | 0.37–0.88 | 0.39 |
| GDINO | 0.35 | 0.2 | 0.210 [0.118, 0.370] | 0.221 [0.174, 0.275] | 0.217 | 0.50–0.79 | 0.62 |
| GDINO | 0.4 | 0 (off) | 0.210 [0.121, 0.367] | 0.181 [0.147, 0.214] | 0.188 | 0.43–0.82 | 0.53 |
| GDINO | 0.4 | 0.1 | 0.192 [0.106, 0.343] | 0.219 [0.170, 0.274] | 0.214 | 0.55–0.76 | 0.74 |
| GDINO **(frozen)** | 0.4 | 0.2 | 0.170 [0.088, 0.321] | 0.251 [0.189, 0.322] | 0.217 | 0.69 | 1.00 |
| GDINO | 0.4 | 0.3 | 0.140 [0.072, 0.265] | 0.249 [0.176, 0.326] | 0.198 | 0.74 | 1.00 |
| GDINO | 0.4 | 0.4 | 0.121 [0.063, 0.230] | 0.281 [0.199, 0.377] | 0.192 | 0.79 | 1.00 |
| GDINO | 0.4 | 0.5 | 0.094 [0.048, 0.178] | 0.279 [0.201, 0.378] | 0.163 | 0.79 | 1.00 |
| GDINO | 0.5 | 0.2 | 0.069 [0.033, 0.140] | 0.249 [0.156, 0.363] | 0.129 | 0.73–0.83 | 0.87 |
| GDINO | 0.6 | 0.2 | 0.020 [0.006, 0.043] | 0.283 [0.115, 0.750] | 0.045 | 0.72–1.00 | 0.64 |

**What the development curve shows** (the sentences for the report, fixed before the confirmation sweep):
- **Recall is available, at a large label-precision cost.**
  - SAM 3: loosening raises pooled recall from 0.23 at the frozen point to 0.37 (`min_score` 0.3) and at most 0.47 (`min_score` 0.4 with `min_support` 0.5). Label precision falls from 0.16 to 0.11 and 0.09, and the D-6 criterion from 0.193 to 0.156 and 0.141.
  - Grounding DINO: recall rises from 0.17 to 0.26 at `min_score` 0.3 and to 0.38 at 0.15. Label precision falls from 0.25 to 0.18 and 0.06, and the D-6 criterion from 0.217 to 0.205 and 0.106.
- **Tightening buys little.** Label precision rises to at most 0.17 (SAM 3) and 0.28 (Grounding DINO), while recall drops.
- **Against what is in the room, only the frozen point and some stricter settings are pinned down.**
  - 98–100 % of the FPs are judged at the frozen points, at SAM 3's stricter settings and at Grounding DINO's stricter `min_support`. Room precision there is 0.81–0.88 (SAM 3) and 0.69–0.79 (Grounding DINO).
  - Elsewhere 8–87 % of the FPs were judged, so room precision is bounded only loosely. For example, SAM 3 at (0.4, 0.5) lies between 0.30 and 0.94. Pinning it down needs new judging, which this experiment does not do.
- **The intervals over scenes are wide.** For example, the SAM 3 frozen recall is 0.23 [0.14, 0.37].

## Confirmation results (written 2026-12-15 15:14; the sweep ran once, after commit f556083)

**Run and checks.**
- The 20 confirmation-half scenes ran once, with the same code and settings, in about 9 minutes.
- The frozen setting reproduces the stored TP / FP / FN of all 40 scene–model jobs and every seed.
- Room precision at the frozen points: every FP is matched (coverage 1.00). It is 0.85 (SAM 3) and 0.69 (GDINO).
- Output: `outputs/n15/result_conf.json`.
- Table as for development (single rounding; parentheses as there).

| Model | min_score | min_support | Recall [95 %] | Precision [95 %] | D-6 mean scene F1 | Room precision, all unlabelled: bounds (lower bound, one-to-one) | Judged share of FPs |
|---|---|---|---|---|---|---|---|
| SAM 3 | 0.3 | 0.8 | 0.453 [0.310, 0.635] | 0.068 [0.048, 0.096] | 0.149 | 0.37–0.94 (0.34) | 0.39 |
| SAM 3 | 0.4 | 0.5 | 0.543 [0.405, 0.695] | 0.051 [0.037, 0.071] | 0.119 | 0.25–0.96 (0.23) | 0.26 |
| SAM 3 | 0.4 | 0.8 | 0.438 [0.297, 0.615] | 0.078 [0.057, 0.109] | 0.156 | 0.44–0.93 (0.41) | 0.47 |
| SAM 3 | 0.5 | 0.6 | 0.519 [0.382, 0.670] | 0.068 [0.050, 0.098] | 0.142 | 0.35–0.94 (0.33) | 0.37 |
| SAM 3 | 0.5 | 0.8 | 0.422 [0.292, 0.584] | 0.087 [0.062, 0.121] | 0.155 | 0.51–0.91 (0.48) | 0.55 |
| SAM 3 | 0.6 | 0.7 | 0.457 [0.333, 0.609] | 0.094 [0.068, 0.133] | 0.168 | 0.51–0.91 (0.49) | 0.55 |
| SAM 3 | 0.6 | 0.8 | 0.419 [0.290, 0.576] | 0.110 [0.078, 0.156] | 0.175 | 0.62–0.89 (0.61) | 0.70 |
| SAM 3 | 0.7 | 0 (off) | 0.558 [0.425, 0.712] | 0.048 [0.036, 0.062] | 0.106 | 0.23–0.96 (0.22) | 0.23 |
| SAM 3 | 0.7 | 0.4 | 0.492 [0.337, 0.653] | 0.078 [0.056, 0.113] | 0.156 | 0.42–0.93 (0.40) | 0.44 |
| SAM 3 | 0.7 | 0.5 | 0.465 [0.317, 0.628] | 0.086 [0.061, 0.123] | 0.161 | 0.48–0.92 (0.46) | 0.51 |
| SAM 3 | 0.7 | 0.6 | 0.442 [0.294, 0.605] | 0.099 [0.071, 0.141] | 0.165 | 0.57–0.91 (0.56) | 0.63 |
| SAM 3 | 0.7 | 0.7 | 0.407 [0.272, 0.566] | 0.113 [0.080, 0.158] | 0.169 | 0.68–0.88 | 0.77 |
| SAM 3 **(frozen)** | 0.7 | 0.8 | 0.310 [0.184, 0.468] | 0.112 [0.077, 0.160] | 0.145 | 0.85 | 1.00 |
| SAM 3 | 0.7 | 0.9 | 0.271 [0.155, 0.419] | 0.129 [0.087, 0.184] | 0.157 | 0.86 | 1.00 |
| SAM 3 | 0.8 | 0.8 | 0.271 [0.160, 0.399] | 0.144 [0.102, 0.199] | 0.153 | 0.86–0.87 (0.85) | 0.99 |
| SAM 3 | 0.9 | 0.8 | 0.120 [0.056, 0.214] | 0.149 [0.084, 0.242] | 0.125 | 0.88 | 1.00 |
| GDINO | 0.15 | 0.2 | 0.473 [0.327, 0.629] | 0.048 [0.033, 0.067] | 0.110 | 0.10–0.97 (0.09) | 0.08 |
| GDINO | 0.2 | 0.2 | 0.434 [0.280, 0.596] | 0.074 [0.048, 0.107] | 0.142 | 0.16–0.95 (0.15) | 0.15 |
| GDINO | 0.25 | 0.1 | 0.407 [0.255, 0.571] | 0.085 [0.053, 0.127] | 0.160 | 0.18–0.94 | 0.17 |
| GDINO | 0.25 | 0.2 | 0.380 [0.228, 0.538] | 0.105 [0.065, 0.157] | 0.168 | 0.22–0.92 | 0.22 |
| GDINO | 0.3 | 0.1 | 0.337 [0.202, 0.502] | 0.106 [0.067, 0.154] | 0.151 | 0.25–0.91 | 0.26 |
| GDINO | 0.3 | 0.2 | 0.306 [0.176, 0.469] | 0.136 [0.090, 0.191] | 0.164 | 0.33–0.87 | 0.38 |
| GDINO | 0.35 | 0.2 | 0.267 [0.155, 0.411] | 0.190 [0.123, 0.275] | 0.195 | 0.50–0.79 | 0.65 |
| GDINO | 0.4 | 0 (off) | 0.275 [0.170, 0.409] | 0.161 [0.102, 0.242] | 0.200 | 0.44–0.82 | 0.54 |
| GDINO | 0.4 | 0.1 | 0.236 [0.148, 0.346] | 0.199 [0.139, 0.282] | 0.201 | 0.60–0.74 | 0.82 |
| GDINO **(frozen)** | 0.4 | 0.2 | 0.202 [0.119, 0.308] | 0.205 [0.143, 0.292] | 0.183 | 0.69 | 1.00 |
| GDINO | 0.4 | 0.3 | 0.167 [0.100, 0.250] | 0.209 [0.146, 0.295] | 0.167 | 0.70 | 1.00 |
| GDINO | 0.4 | 0.4 | 0.112 [0.059, 0.175] | 0.212 [0.143, 0.311] | 0.117 | 0.76 | 1.00 |
| GDINO | 0.4 | 0.5 | 0.093 [0.049, 0.143] | 0.205 [0.131, 0.329] | 0.108 | 0.79 | 1.00 |
| GDINO | 0.5 | 0.2 | 0.062 [0.027, 0.111] | 0.250 [0.123, 0.438] | 0.092 | 0.67–0.81 | 0.81 |
| GDINO | 0.6 | 0.2 | 0.008 [0.000, 0.029] | 0.143 [0.000, 0.571] | 0.022 | 1.00 | 1.00 |

**What the confirmation sweep shows.**
- **The shape holds.**
  - SAM 3: recall rises from 0.31 at the frozen point to 0.45 at `min_score` 0.3 and to 0.54 at (0.4, 0.5). Label precision falls from 0.11 to 0.07 and 0.05.
  - Grounding DINO: recall rises from 0.20 to 0.31 at `min_score` 0.3 and to 0.47 at 0.15. Label precision falls from 0.20 to 0.14 and 0.05.
  - Tightening again buys little precision: at most 0.15 (SAM 3) and 0.25 (Grounding DINO).
- **The ranking under the D-6 criterion does not hold.**
  - On development the frozen points rank 1st of 16 (SAM 3, 0.193) and 2nd of 15 (Grounding DINO, 0.217; 0.35/0.2 scores 0.2173). Under notebook 13's convention (below), Grounding DINO's frozen point ranks 1st (0.227).
  - On confirmation they rank 12th (SAM 3, 0.145) and 4th (Grounding DINO, 0.183). Moderately loosened settings score higher there: SAM 3 at (0.6, 0.8) 0.175 and at (0.7, 0.7) 0.169; Grounding DINO at (0.4, 0.1) 0.201.
  - So the criterion's optimum is not stable from one scene set to another. The frozen points are reasonable but not uniquely best. By the declaration no point is re-selected from this; the frozen points stay the headline.
- **Room precision** is again pinned down (at least 97 % of FPs judged) only at the frozen points and some stricter settings. It is 0.85–0.88 for SAM 3. For Grounding DINO it is 0.69–0.79, plus 1.00 at `min_score` 0.6, where almost nothing is inserted.

## Verification (2026-12-15 15:32)

Two independent Opus verifiers worked from the raw outputs. Neither re-used `analyse.py`. Their scripts and logs are in `outputs/n15/verify/`.

**Code faithfulness.**
- The verifier read the sweep stage by stage against the pipeline: support rule and support frames, k = 1 fusion then the k filter, empty oracle id maps, dummy parents, and the order of score threshold and NMS. It found no difference.
- It then ran the project's own `scripts/run_pipeline.py` as plain runs at six non-frozen points on the selection scenes:
  - f9f95681fd: SAM 3 at (0.5, 0.8) and (0.7, off); Grounding DINO at (0.4, 0.1);
  - cc5237fd77: SAM 3 at (0.4, 0.5); Grounding DINO at (0.15, 0.2) and (0.25, 0.1).
- All 18 seed-level TP / FP / FN counts, the object counts, and the FP label and centroid lists are identical to the sweep's.

**Numbers.**
- An independent recomputation matches every TP / FP / FN, pooled measure, D-6 value, room count and frozen-reproduction claim (46 + 40 jobs).
- Two kinds of error were found and corrected here:
  - 16 table cells were off by one in the last digit, because already-rounded values were rounded again. The tables were regenerated from unrounded values.
  - Grounding DINO's frozen label precision on confirmation is 0.20 (52 / 254), not 0.21.
- The bootstrap intervals agree within 0.02, except one cell within bootstrap noise (development Grounding DINO at `min_score` 0.6, upper precision bound).

**Conventions made explicit.**
- **D-6 with undefined scenes.** Three scenes have no removed things: 13c3e046d7 (development), and 5748ce6f01 and 7831862f02 (confirmation). When a setting inserts nothing there, F1 is undefined.
  - The declared convention, also used by `scripts/select_cells.py`, counts such a scene as 0. Notebook 13 left it out, which is why it gives 0.227 for Grounding DINO's frozen point on the development set, where this notebook gives 0.217. On confirmation the two conventions differ at 13 of 31 points, for example 0.183 against 0.193 for Grounding DINO's frozen point.
  - Under notebook 13's convention Grounding DINO's frozen point ranks 1st on development, not 2nd. The frozen points' other three ranks (SAM 3 1st on development; 12th and 4th on confirmation) are the same under either convention. Some non-frozen points move by one or a few places.
- **Room-precision tie-break.** When an FP lies within 5 cm of same-class members with different verdicts, it takes the nearest member's verdict. This affects 3 FPs per setting at most and moves a bound by at most 0.002.
- **Several FPs inheriting one verdict.** The declared rule lets several FPs of a loose setting inherit the same adjudicated member.
  - If each member may pass its verdict to one FP only (nearest first), the lower bounds drop by at most 0.012 on development and 0.029 on confirmation (SAM 3 at (0.4, 0.8): 0.44 → 0.41).
  - At the frozen points nothing changes (coverage 1.00). Confirmation SAM 3 at (0.8, 0.8) goes from 0.986 to 0.978 judged.
  - Both lower bounds are in the tables (the one-to-one value in parentheses).

