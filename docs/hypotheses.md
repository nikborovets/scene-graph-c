# Hypotheses

Written before the experiments. Each has a metric and a refutation threshold. Results are appended under each hypothesis with a link to the notebook entry; the original text is not edited.

The entries below cover the comparisons the task requires (D-4) and one association question. The author confirmed the wording of H-1 to H-3 on 2026-12-13 (literature review); H-4 kept its draft wording. The text was frozen before the first evaluation run of 2026-12-14; the last change to it is the "Reporting (D-33)" sentence of H-1, added on 2026-12-14 before that run. All four hypotheses have been run; the verdicts are appended below.

## Pre-registered hypotheses and results

**H-1 Mesh-rendered depth gives higher recall than iPhone depth.** With everything else fixed (SAM 3, COLMAP poses, the same frames), running the benchmark on mesh-rendered depth gives higher recall at τ = 0.25 m than iPhone depth, averaged over the evaluation scenes and seeds. *Basis:* iPhone LiDAR depth at 256×192 is noisy and has holes on dark, shiny and thin objects. (Rendered depth is a reference, not a guaranteed bound; see D-7.) *Refuted if:* the mean paired recall difference (rendered − iPhone) over evaluation scenes and seeds is ≤ 0. *Supported* only if its paired-bootstrap 95 % interval excludes 0; otherwise inconclusive. *Reporting (D-33):* computed on frames kept by the evaluation-side pose rule and, separately, on all frames, because rendered depth hides pose error.

> **Result (2026-12-14, notebook 08): not supported.** SAM 3, evaluation scenes, mean paired recall difference (rendered − iPhone) at τ 0.25:
> - all frames: +0.014, 95 % CI [−0.022, +0.056], **inconclusive**;
> - frames kept by the pose rule: −0.001 [−0.029, +0.034], **refuted**.
>
> The two labels rest on 5 and 3 discordant things. Grounding DINO + SAM 2.1 shows no recall change at all (secondary).

**H-2 Sensor depth mainly costs centroid accuracy, not detection.** Moving from rendered to iPhone depth raises the median centroid error of true positives at τ = 0.5 m, computed on things matched in both depth conditions (paired), by at least 2 cm, with the lower end of its paired-bootstrap 95 % interval over things and seeds (D-26) above 0, while recall at τ = 0.5 m drops by less than 5 points. *Basis:* the objects are still detected in 2D; the depth error shifts where they land in 3D. *Refuted if:* the paired median increase is below 2 cm, or recall drops by 5 points or more. *Inconclusive if:* the increase is at least 2 cm but its interval includes 0. The 2 cm value may be changed before the first evaluation run, using only the per-pixel depth error measured on the development scene, not centroid results.

> **Result (2026-12-14, notebook 08): refuted** in both frame policies. SAM 3, evaluation scenes, τ 0.5:
> - paired median centroid-error increase (iPhone − rendered): 1.16 cm (CI [0.92, 2.50] all frames; [0.92, 2.09] pose rule), below 2 cm;
> - recall drop: 4.3 and 2.8 points, below 5.
>
> iPhone depth costs about 1 cm, and recall is lost elsewhere.

**H-3 SAM 3 beats Grounding DINO + SAM 2.1 on recall at equal precision.** On the same vocabulary, frames and downstream pipeline, with each model's score threshold fixed on the development scene by the D-6 rule, SAM 3 reaches higher recall at τ = 0.25 m, while its precision stays no more than 5 points below the two-stage pipeline. *Basis:* one model with a presence score, no separate box threshold. *Refuted if:* SAM 3 recall is not higher, or its precision is more than 5 points lower.

> **Result (2026-12-14, from the frozen runs; notebooks 07, 08): refuted.** Each model ran with its own frozen downstream (D-6 picked the downstream per model), not one shared downstream, so this is a deviation from "the same downstream".
> - Evaluation scenes, pooled: SAM 3 R 0.200, P 0.175; GDINO + SAM 2.1 R 0.105, P 0.314. SAM 3 has the higher recall, but its precision is 14 points lower.
> - Selection scenes: R 0.492 vs 0.413, P 0.214 vs 0.313.
>
> *Note (2026-12-24):* the declared rule uses point estimates. On the two evaluation scenes the precision intervals overlap (21 of 120 against 11 of 35), so these scenes alone do not resolve the difference; the 40 large-set scenes point the same way (SAM 3 minus Grounding DINO precision −0.091 [−0.135, −0.049], post hoc, report §4.10). The two frozen points are not at equal precision, so this does not test the wording of H-3 directly (report §4.12).

**H-4 The visual embedding reduces duplicate insertions.** Adding the CLIP crop embedding to association [6] lowers the number of inserted nodes that duplicate a node remaining in G' by at least 25 %, without lowering recall at τ = 0.25 m. *Basis:* class + distance alone cannot separate two nearby objects of the same class. *Refuted if:* duplicates fall by less than 25 % or recall drops.

> **Result (2026-12-14, notebook 09): refuted for SAM 3, not testable for Grounding DINO + SAM 2.1.**
> - The embedding term was added after the freeze as a declared analysis variant.
> - On the evaluation scenes, SAM 3's duplicates stay at 5 and its recall at 0.200. Grounding DINO + SAM 2.1 has no duplicates there to remove.
> - On the selection scenes, tightening the veto only adds duplicates.
> - **Reason:** same-class pairs within the gate are almost always the same object, and mean CLIP crop embeddings do not separate the rest (cosines 0.89–0.99 for both).

## Deferred (stretch)

**H-5 One view per object (harder case).** Not drafted yet.
