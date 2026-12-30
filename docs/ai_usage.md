# AI assistant usage and run costs

This project was a task of DTL (Digital Talent Lab). The task asks where AI assistants were used and roughly what the runs cost.

## What the author did

- **Task and setup.** Chose the subproject, provided access to the GPU server and to ScanNet++, and set the GPU and Docker rules and the code conventions (D-10, D-23, D-31). Approved the data, weights and VLM plans and added the laser point clouds to the download (D-28 to D-30).
- **Way of working.** Split the work between separate agent sessions for planning, coding, literature and explanations, asked for stronger models to check the work of cheaper ones, and asked for a visual dashboard to follow the results.
- **Decisions.** Chose *in* for things on shelves (D-32), accepted the wording of hypotheses H-1 to H-3 and nine changes from the literature review (D-2, D-3, D-6, D-7, D-9, D-26, D-32), and approved the single evaluation run and the later experiments.
- **Camera pose errors.** Noticed on the dashboard that a ground-truth mask missed its object in the photo, and asked whether the labels or the pose were wrong. Agents traced it to wrong camera poses; this led to [notebook 01](notebook/01-pose-quality.md) and the frame rule D-33.
- **More rooms and bigger objects.** Asked whether the pipeline does better there ([notebook 11](notebook/11-extended-held-out.md), side experiment in [notebook 13](notebook/13-why-scores-are-low.md)).
- **Audit of the low scores.** Questioned the low recall and precision and asked for a full audit. In it, AI judges found that most "false positives" are real objects, many of them without a label (notebook 13).
- **After the talk.** Reopened the project and pointed to the public code collection in which the detector of [notebook 17](notebook/17-class-agnostic-detector.md) was found. Approved fuller labels for 35 rooms and had agents make and cross-check them. Asked for a search for improvements to the pipeline, which led to version 2: mean F1 0.222 → 0.298 on 20 further scenes (post hoc, on labels completed by agents, so not comparable with the main results).
- **Lens distortion.** Asked whether using all camera parameters would improve lifting. Tested on 47 held-out scenes: it does not (D-22).
- **Checks by hand.** Judged 40 false positives (report §4.11) and 40 added labels (notebook 17).

The agents wrote and ran the code, drafted the texts, made the added labels and the audit verdicts, and checked each other's numbers. They also proposed most of the technical details, such as the scenes, the fusion rules, the thresholds and the test protocols; the author left the remaining technical choices to them. [decisions.md](decisions.md) marks which decisions the author accepted.

## Summary

**GPU:** about 45 A40-hours in total: about 9.4 for the main results and parts B1–B2, 20.8 (measured) for the blind segmentation of the 40 large-set scenes of part B3, 1.1 (measured) for the bigger-object side experiment of notebook 13, 10.4 (measured) for the wider-vocabulary experiment of notebook 14, and about 3.5 for notebook 17.

| Item | A40-hours | Source |
|---|---|---|
| One-time segmentation of every COLMAP frame of 10 scenes (7,353 frames): SAM 3 5.03, Grounding DINO + SAM 2.1 2.22 | 7.25 | `gpu_seconds_total` in the manifests |
| CLIP crop embeddings | 0.9 | wall-clock of the runs |
| Grounding DINO prompt tests and the A/B with its check | about 1.1 | notebooks 05 (0.5) and 06 (0.6) |
| Early smoke and projection checks, node embeddings (notebook 09) | under 0.2 | wall-clock of the runs (estimate) |
| Part B3: segmentation of the 40 large-set scenes (26,531 frames): SAM 3 15.45, Grounding DINO + SAM 2.1 5.36 | 20.8 | `gpu_seconds_total` in the manifests |
| Notebook 13: bigger-object side experiment (SAM 3, every 2nd frame of 7 scenes) | 1.1 | `gpu_seconds_total` in the manifests |
| Notebook 14: 32 added SAM 3 prompts on every COLMAP frame of 12 scenes (8,652 frames) | 10.4 | `gpu_seconds_total` in the manifests |
| Notebook 17: CuTR, names from Qwen3.8-27B, SAM 2.1 outlines for 35 scenes | about 3.5 | run costs below |

- All pipeline, grid, evaluation and analysis runs were CPU-only, in Docker on a shared GPU server (4× A40).
- **Cost:** no paid API calls and no cloud compute.

**Assistant use.** Claude Code was used as a coding agent for implementation, experiments and drafting.

- **Tool:** Claude Code, under a subscription. It is not metered per run.
- **Sessions:** one executor session and its subagents wrote and ran the code. Other sessions coordinated the plan and reviewed diffs (coordinator), answered questions about the project (tutor), reviewed the literature (researcher) and built a local dashboard and presentation materials (visualizer).
- **Subagents:** the sessions launched Sonnet subagents for implementation and searches, and Opus subagents as verifiers. The metered use listed below adds up to about 156 M tokens, about 112 M of them for notebook 17; four subagent rows were not (fully) metered, and the row on talk materials and publication is not in this total.
- **Estimate:** the main sessions themselves are not metered here, so the real total is higher than the sum above.
- **Decisions:** The author accepted or approved the decisions marked so in `docs/decisions.md`; the others are executor or coordinator proposals, as marked there.
- **Verification.** The verifiers named here and in the table are AI agents, separate from the ones that did the work. Checks by a person are named as the author's, for example the author's check of 40 of the 767 false-positive items (report §4.11).
  - The numbers of notebooks 04–12 were re-derived by separate AI verifier agents (for the post-hoc parts of notebooks 11 and 12, a recount).
  - Report revision 2 (B3) was checked by one Opus verifier on the B3 numbers and one on the whole report; their 12 and 24 findings were fixed.
  - Report revision 1 (part B) was checked by three Opus verifiers; their 34 findings were fixed.
  - The report draft was checked by three AI verifier agents, and its rewrite by one.

## Run costs

| Date | Run | Where | GPU hours | Other cost |
|---|---|---|---|---|
| 2026-11-16 | Unit tests | Laptop (CPU) | 0 | none |
| 2026-12-13 | ScanNet++ size measurement (about 2,300 HEAD / Range requests, about 25 MB) | Laptop (CPU) | 0 | none |
| 2026-12-13 | ScanNet++ download, 50 scenes (≈ 74 GB), and weights (≈ 2.6 GB) | server (CPU, network) | 0 | none |
| 2026-12-13 | Projection check, scene statistics, 10-frame segmentation test | server, GPU 0 | < 0.2 | none |
| 2026-12-14 | Pose quality and pose flags, 5 scenes | server, CPU | 0 | none |
| 2026-12-14 | Oracle-mask runs and grids, depth-lag test, GT-check renders | server, CPU | 0 | none |
| 2026-12-14 | Fusion v2 and v3 grids and final runs, verifier re-runs (about 4 h) | server, CPU | 0 | none |
| 2026-12-14 | Overnight blind segmentation of 10 scenes, plus CLIP crop embeddings | server, GPUs 0–2 | 8.1 | none |
| 2026-12-14 | v4 regrid (about 1.5 h, 4 containers) and Grounding DINO prompt tests | server, CPU; GPU 0 | ≈ 0.5 | none |
| 2026-12-14 | v5 final regrid and final runs (about 1.5 h), prompt A/B and its check | server, CPU; GPU 0 | ≈ 0.6 | none |
| 2026-12-14 | One-shot evaluation runs and a best-score diagnostic (about 15 min) | server, CPU | 0 | none |
| 2026-12-14 | Notebook 08: 46 analysis runs (about 12 min of runs, 3 containers; about 35 min with the analysis) and analysis | server, CPU | 0 | none |
| 2026-12-14 | Notebook 09: node embeddings (GPU 0, about 2 min), 72 grid cells and 4 evaluation runs (about 6 min, 2 containers) | server, GPU 0; CPU | < 0.05 | none |
| 2026-12-14 | Notebook 10: 10 ARKit-pose runs and pose residuals (stored masks, no segmentation) | server, CPU | 0 | none |
| 2026-12-14 | Notebook 11: 10 frozen runs on the extended held-out scenes (about 3 min, 5 containers) and the post-hoc analysis | server, CPU | 0 | none |
| 2026-12-14 → 15 | Notebook 12: blind segmentation of the 40 B3 scenes (11.2 h on two cards) and the CPU queue (1.1 h) | server, GPUs 0 and 2; CPU | 20.8 | none |
| 2026-12-15 | Notebook 13: CPU analyses (rescoring, re-fusion what-ifs, oracle runs on 4 scenes, renders) and the bigger-object side experiment (SAM 3 on every 2nd frame of 7 scenes: the 6 chosen ones plus 1 sensitivity scene) | server, CPU; GPUs 0 and 2 | 1.1 | none |
| 2026-12-15 | Notebook 15: precision–recall sweep from the stored masks (86 scene–model jobs, about 25 min, 12 processes) and its verification | server, CPU | 0 | none |
| 2026-12-15 | Notebook 14: SAM 3 with 32 added prompts on 12 scenes (3.7 h of wall clock on three cards), merge and frozen CPU runs (about 30 min in all, including one refused first run), scoring and diagnostics | server, GPUs 0, 2 and 3; CPU | 10.4 | none |
| 2026-12-24 | Notebook 16: leave-one-scene-out check from the stored grid files | CPU | 0 | none |
| 2026-12-25 | Notebook 17: CuTR on 3,844 frames of 4 scenes, scoring on CPU | server, GPU 0; CPU | 0.3 | none |
| 2026-12-25 | Notebook 17, follow-up: CuTR on 10,543 frames of 16 scenes; names for 1,227 requests with Qwen3.8-27B | server, GPUs 0 and 1; CPU | 1.1 | none |
| 2026-12-25 | Notebook 17, second follow-up: SAM 2.1 outlines for five rooms (service, mostly idle) | server, GPU 0; CPU | 0.5 | none |
| 2026-12-25 | Notebook 17, third follow-up: SAM 2.1 outlines for ten rooms (service, mostly idle); scoring on CPU | server, GPU 0; CPU | 0.6 | none |
| 2026-12-29 | Notebook 17, fourth follow-up: SAM 2.1 outlines for 20 scenes (service, mostly idle); scoring and parity runs on CPU | server, GPU 0; CPU | 1.0 | none |
| 2026-12-30 | Lens-distortion test (D-22) from the stored masks | server, CPU | 0 | none |
| **Total** | | | **≈ 45.1** | **none** |

## Where AI assistants were used

| Date | Tool | Used for | Check (by AI agents or tests unless the author is named) |
|---|---|---|---|
| 2026-11-15/16 | Claude Code | Translation of the task text and planning notes (kept outside this repository). | Read by the author. |
| 2026-11-16 | Claude Code | Project scaffold, `lifting.py` and `graph.py` with tests, first decisions and README. | Coordinator session review on 2026-11-16 (lifting formulas read, tests green); unit and property tests. |
| 2026-11-16 | Claude Code, 5 Sonnet subagents | Code and documentation conventions, and draft hypotheses H-1 to H-4. | Wording of H-1 to H-3 confirmed by the author on 2026-12-13. |
| 2026-12-13 | Claude Code, 4 subagents (≈ 0.35 M tokens) | ScanNet++ data budget and size measurement (D-28). | Key claims re-checked by the executor; sizes confirmed by the full download (D-28). |
| 2026-12-13 | Claude Code, 3 Sonnet subagents | Read-only search of the server for existing data and model weights (D-29). | Checked by the executor. |
| 2026-12-13 | Claude Code | Download, verify and weight-fetch scripts, and the approved downloads (D-28, D-29). | All 50 scenes checked against the measured sizes by `scripts/scannetpp_verify.py`; model files checked by size and SHA-256 (D-29). |
| 2026-12-13 | Claude Code, 7 Opus subagents (≈ 0.57 M tokens) | Review of the Docker setup and smoke test (D-31). | Smoke test 9/9 after fixes. |
| 2026-12-13 | Claude Code, 4 Sonnet + 1 Opus (≈ 0.48 M tokens) | Review of the literature synthesis against the decisions. | Accepted by the author. |
| 2026-12-13 | Claude Code, 4 Sonnet + 1 Opus (≈ 0.57 M tokens) | ScanNet++ loaders, scene statistics, mesh rendering and segmentation runners. | Geometry verified on data. |
| 2026-12-13 | Claude Code, 3+2 Sonnet + 1 Opus, two rounds (≈ 0.88 M tokens) | GT scene graph with the on/in rule, benchmark scorer and visibility statistics. | Two adversarial checks; the scorer was verified, the GT rule was later audited by agents (notebook 05). |
| 2026-12-14 | Claude Code, 2 Sonnet + 1 Opus (≈ 0.53 M tokens) | Pose-quality measurement, PnP reproduction and the GT-free pose flag (D-33). | Opus re-derived the numbers. |
| 2026-12-14 | Claude Code, 4 Sonnet + 2 Opus (≈ 1.05 M tokens) | Oracle-mask pipeline, depth-lag test and GT corrections by agents (D-3). | Opus re-derived the run numbers and checked for leakage. |
| 2026-12-14 | Claude Code, 3 Sonnet + 2 Opus (≈ 0.86 M tokens) | Fusion v2, pipeline reporting, frame policy and development grid. | Opus reproduced every number. |
| 2026-12-14 | Claude Code, 4 Sonnet + 2 Opus (≈ 1.29 M tokens) | Fusion v3, support ratio, real-segmenter adapter, evaluation guard and three-scene grids. | Two Opus verifiers ran leakage and guard probes. |
| 2026-12-14 | Claude Code, 4 Sonnet + 2 Opus (≈ 1.13 M tokens) | v4: containment NMS, faster fusion, Grounding DINO and anchor diagnoses, and the regrid. | Opus re-derived selection, identity and leakage. |
| 2026-12-14 | Claude Code, 4 Sonnet + 1 Opus (≈ 0.80 M tokens) | v5: prompt A/B, cup/mug merge, synonym audit, final regrid and frozen configs. | Opus re-ran every check before the freeze. |
| 2026-12-14 | Claude Code, 2 Opus (≈ 0.27 M tokens) | Notebook 08: recomputation of the depth-source statistics, and review of the analysis-variant guard. | All numbers confirmed; guard loopholes fixed. |
| 2026-12-14 | Claude Code, 3 Opus (≈ 0.58 M tokens) | Report draft, figures and README, with numbers generated from the run files. | The verifiers found 13 wrong and about 40 misleading or unsupported claims, all fixed in the rewrite except the gallery placeholder, which was resolved in a third round. |
| 2026-12-14 | Claude Code, 1 Opus (≈ 0.20 M tokens) | Notebook 09: embedding term in association, its selection grid and evaluation runs. | An adversarial review found no bug that changes results. |
| 2026-12-14 | Claude Code, 1 Opus (≈ 0.19 M tokens) | Review of the ARKit pose-source path and the Part B analysis scripts. | No result-changing bug in the pose path; one always-null field in the B2 script fixed before use. |
| 2026-12-14 | Claude Code, 14 Opus (≈ 1.70 M tokens) | Visual GT audit of the five extended held-out scenes (13 judges, 1 verifier). | The verifier agreed with all 31 sampled verdicts; corrections recorded before the runs. |
| 2026-12-14 | Claude Code, 1 Sonnet | Read-only check of the repository before publication. | Findings checked by the executor; nothing changed in history. |
| 2026-12-14 | Claude Code, 1 Sonnet (≈ 0.14 M tokens) | `scripts/report_facts.py`: report numbers that no other script wrote (tutor cross-check). | Every claimed value reproduced; one definition sharpened in the report. |
| 2026-12-14 | Claude Code, 4 Sonnet + 1 Opus (≈ 0.67 M tokens) | B2 post-hoc analysis after the record: failure causes, classes, sizes, cases. | Opus recount: 24 of 26 claims confirmed, 2 case details corrected. |
| 2026-12-14 | Claude Code, 3 Opus (≈ 0.48 M tokens) | Verification of report revision 1 (B1, B2, whole-report consistency). | 34 findings, all fixed; no headline number changed. |
| 2026-12-15 | Claude Code, 3 Sonnet (≈ 0.36 M tokens) | B3 analysis: independent recount of `b3.json`, comparison with the earlier blocks, scene spread and cost. | The recount reproduced every count and interval of `b3.json`. |
| 2026-12-15 | Claude Code, 2 Opus (≈ 0.27 M tokens) | Verification of report revision 2: the B3 numbers, and the whole report after parts B1–B3. | Every B3 number reproduced; 36 wording, provenance and consistency findings fixed. |
| 2026-12-15 | Claude Code, 3 Sonnet + 1 Opus (≈ 0.34 M tokens for the final round; the first, stopped round not metered) | README for outside readers and preparation of a public copy. | An Opus review of the copy for private strings and tokens; its findings were applied. |
| 2026-12-15 | Claude Code, about 100 Sonnet + 70 Opus subagents in four workflows and three agents (≈ 14 M tokens metered) | Notebook 13 audit: label audit of 674 things (Sonnet and Opus judges), FP sample by eye, per-unit miss causes, bug hunt, oracle runs, fixes, literature, bigger-object side experiment. | An independent Opus verifier checked report revision 3 (17 findings, all fixed). |
| 2026-12-15 | Claude Code, about 50 Sonnet + 46 Opus subagents in three workflows (≈ 10.1 M tokens) | Notebook 13 amendment 1: full adjudication of all 767 merged FPs by a Sonnet judge, a second Sonnet judge on every 5th batch and an Opus judge on every item. | An Opus recount reproduced every number; an Opus refutation check upheld 38 of 40 sampled verdicts. |
| 2026-12-15 | Claude Code, 3 Opus verifier subagents in two workflows (≈ 0.53 M tokens) | Notebook 15: independent recomputation of the precision–recall sweep and a code-faithfulness review that re-ran six points with the pipeline's own runner. | The executor fixed the two kinds of rounding error they found (16 table cells, one value in the text) and stated the conventions they raised; a third Opus check of the report text led to wording fixes. |
| 2026-12-15 | Claude Code, 4 Opus verifier subagents in two workflows (≈ 0.78 M tokens) | Notebook 14: independent recomputation of every number and the bootstrap, a code review with a direct test of the cross-class NMS mechanism on all 12 scenes, a text-against-declaration review, and a final check of the corrected text. | The executor fixed the attribution of the bottle units, the cost and recall wording and the bootstrap's Monte-Carlo noise (200,000 resamples), and added the verifier's mechanism test as evidence. |
| 2026-12-15 | Claude Code, 2 Opus verifier subagents (≈ 0.25 M tokens) | Report revision 6: recount of the author's 40-item check of the FP verdicts from the raw answers, and a review of the §4.11 bullet and the notebook 13 note. | Every count reproduced; the executor added the page change after card 1, the two answers changed after the reveal and the label-status limit, and fixed §4.12's opening sentence. |
| 2026-12-15 | Claude Code, 1 Opus + 5 Sonnet checkers and 2 Opus verifiers in one workflow (≈ 1.54 M tokens) | Final self-check before the freeze: a cold read of the whole report against the tables, number, cross-file, reference, clean-clone and declared-before-run checks, then adversarial verification of the findings. | 31 of 37 findings confirmed; wording, provenance and stale-text fixes applied; four that change a number or a conclusion went to the coordinator first. |
| 2026-12-15 | Claude Code, 2 Opus subagents (≈ 0.44 M tokens) | Re-check of the self-check fixes against the sources, and a review of the public copy for private strings in everything added since revision 2. | 8 wording slips in the fixes corrected; the review passed, and its text findings were applied to the copy. |
| 2026-12-15 to 2026-12-24 | Claude Code sessions with Sonnet and Opus subagents (not metered here) | Presentation materials and their check, review of the talk after it, the leave-one-scene-out check (notebook 16), and preparation of this public repository: an audit, editing of the documents and new front pages. | Audit findings checked by verifier agents. |
| 2026-12-24/25 | Claude Code, 5 Sonnet and 3 Opus subagents (≈ 1.58 M tokens) | Copying the post hoc scripts of report §4.11–§4.13 into `scripts/posthoc/` and comparing them with the stored outputs. | Opus reviewers reran other scenes than the subagents that copied the scripts; 13 findings, on wording and descriptions except one output name. No number changed. |
| 2026-12-25 | Claude Code, 8 Sonnet and 4 Opus subagents in two workflows (≈ 1.77 M tokens) | Notebook 17: a search of one public code collection for a useful detector, then the check of the probe: an independent recount and two blind picture judges. | The recount reproduced the numbers at s = 0.70 to 0.80 and showed how close the verdict is; its sensitivities are in the notebook. |
| 2026-12-25 | Claude Code, 4 Opus and 1 Sonnet subagents in two workflows (≈ 0.59 M tokens) | Notebook 17, follow-up: a code review before the run, an independent recount, and two blind picture judges. | The review found a class that would have been dropped because of its spelling; fixed before any name was asked for. The recount reproduced every number. |
| 2026-12-25 | Claude Code, 95 Sonnet and 6 Opus subagents: nine workflows and one recount (≈ 11.9 M tokens) | Notebook 17, second follow-up: labels for the unlabelled small objects in five rooms, cross-checked, and a recount of the comparison. | No human checked these labels. The recount reproduced every number. It also found that the test adds only 10 objects, and that two label rules had been made precise after labelling began; both are stated in the text. |
| 2026-12-25 | Claude Code, 246 Sonnet and 26 Opus subagents in seven workflows (≈ 32.4 M tokens) | Notebook 17, third follow-up: labels for the unlabelled small objects in ten more rooms, cross-checked; a search for improvements of the pipeline, with a sceptic for each view; two recounts. | No human checked these labels. The recounts confirmed every verdict; two of the five changes differ by up to 0.003 because the written rule left a detail open. They also added the control with random tracks. |
| 2026-12-29 | Claude Code, 545 Sonnet and 26 Opus subagents in ten workflows (≈ 65.3 M tokens) | Notebook 17, fourth follow-up: labels for the unlabelled small objects in the 20 other scenes, cross-checked; a recount of the test and an attack on it; version 2 as an option in the code, with a review. | The author checked 40 random added labels: 39 are real small things, 38 names are right or acceptable. The recount gave the same numbers. The attack found that an earlier sweep on these scenes had already pointed to a looser support filter; this is now stated as a limit. The review found gaps in the tests, now closed. |
| 2026-12-29 | Claude Code, 5 Opus subagents in two workflows (≈ 1.0 M tokens) | Audit of the texts before publication (numbers, a first-time reader, private data) and the corrections. | It found no wrong result number, but stale totals, test counts and dates, now corrected. |
| 2026-12-30 | Claude Code, executor session and 3 Opus subagents (≈ 0.6 M tokens; the session itself is not metered) | Test of lens distortion in lifting (D-22); the section on what the author did and the review list of open decisions. | An independent recount of the distortion test gave the same numbers. The section and the list were checked against the project records; overstated claims were corrected. |
| 2026-12-30 | Claude Code, visualizer session with subagents (tokens not metered) | The 3D room on the project page: two viewers for one ARKitScenes room, chosen and tried on a phone by the author. | The files, the photos inside the Rerun recording and the licence notes were checked before publication. The room is a demonstration and not part of the results. |
