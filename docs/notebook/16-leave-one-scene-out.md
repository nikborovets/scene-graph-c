# 16 — Leave-one-scene-out check of the operating points (post hoc, after the talk)

**Declared 2026-12-24, before anything was computed,** and after the talk of 2026-12-16. The aim is to see how far the settings depend on the three selection scenes. The author approved this check.

- **Status.** Post hoc. It changes no frozen configuration, no reported result and no operating point, whatever it shows.
- **Compute.** CPU only, on stored grid files. No new segmentation and no pipeline run.

## Question

The frozen operating points were picked by the D-6 rule on three scenes together: cc5237fd77, acd95847c5 and f9f95681fd (notebook 06). If the same rule sees only two of them, does it pick a similar cell, and how does that cell do on the third scene?

## Hypothesis

Exploratory; no hypothesis and no pass mark.

## Setup (fixed now)

- **Input.** The grid files of the final regrid (v5, notebook 06), as listed under `grid_files` in `configs/frozen/sam3.json` and `configs/frozen/gdino_sam2.json`: 1,440 cells per scene for SAM 3 and 1,200 for Grounding DINO + SAM 2.1.
- **Score of a cell on a scene.** As in D-6: the mean over removal seeds 0–2 of class-aware F1 at τ = 0.25 m. An undefined F1 counts as 0.
- **Cell order.** The declared order of the regrid: min_score, containment (off, larger, higher_score), fuse_overlap, min_support, k, gate.
- **Rule for a fold.** The D-6 rule, unchanged, applied to the two remaining scenes (`scripts/select_cells.py`):
  1. take the highest mean F1 over the two scenes;
  2. among cells within 0.01 of it, take the smallest worst-case shortfall from each of the two scenes' own best cell;
  3. remaining ties go to the earlier cell.
- **Folds.** Three per model, each leaving out one scene; both models.
- **Check before any fold is read.** The same code on all three scenes must return the two frozen cells and the per-scene F1 of notebook 06. If it does not, the work stops there and the difference is reported.

**Reported per fold:**
- the chosen cell, and which of its six values differ from the frozen cell;
- its mean F1 on the two scenes it was picked on;
- its F1 on the left-out scene;
- the frozen cell's F1 on the left-out scene;
- the best F1 of any cell on the left-out scene.

Then the mean of each F1 over the three folds, per model.

**Outputs.** `scripts/leave_one_scene_out.py`, `docs/tables/n16_loso.json` and this entry. The JSON also stores the F1 of every cell on every scene, so the check can be repeated without the server.

## What this can and cannot show

- **Three folds show only how stable the choice is.** They do not give an error bar. Each scene has 15–27 removed units pooled over three seeds, so one unit more or less moves F1 visibly.
- **The frozen cell has an advantage on every left-out scene,** because that scene took part in choosing it. The best cell of the left-out scene is picked with that scene's own labels, so it is a ceiling and not an achievable result.
- **Only the six grid values are left out.** These were decided after looking at all three scenes, and the check does not measure them:
  - the vocabulary scoring (cup and mug as one class) and the Grounding DINO prompt layout;
  - the fusion, support and relation design, and the anchor fix;
  - the grid axes and their ranges;
  - the inference frame policy, chosen at the frozen cell and held at `all` here.
- **It is not a held-out result.** Those are in notebooks 07, 11 and 12.

**Known when this was written:** the frozen cells, their per-scene F1, and the top three-scene mean of each grid (notebook 06). The per-cell scores of the single scenes were not looked at for this check, and the server that holds the grid files was not reachable at the time of writing.

## Results (written 2026-12-24, after the declaration was committed as 2b68eec)

- Script: `scripts/leave_one_scene_out.py` · table: `docs/tables/n16_loso.json` · raw: the 90 grid files `v5_scratch/r4/o_g_*/runs/*_grid_g.json` under the outputs root on the server, read only.
- Repeat it from the stored F1 values, without the server: `python scripts/leave_one_scene_out.py --check docs/tables/n16_loso.json`.
- **Check first:** on all three scenes the code returns both frozen cells, with the per-scene F1 of notebook 06.

Cells are written as (min_score, containment, fuse_overlap, min_support, k, gate).

**SAM 3** — frozen cell (0.7, off, 0.1, 0.8, 3, 0.25)

| Left out | Chosen on the other two | F1 on those two | F1 left out | Frozen cell there | Best cell there |
|---|---|---|---|---|---|
| cc5237fd77 | (**0.9**, off, 0.1, **0.3**, 3, 0.25) | 0.315 | **0.044** | 0.298 | 0.312 |
| acd95847c5 | the frozen cell | 0.266 | 0.380 | 0.380 | 0.446 |
| f9f95681fd | the frozen cell | 0.339 | 0.233 | 0.233 | 0.295 |
| **Mean** | | 0.307 | **0.219** | 0.304 | 0.351 |

**Grounding DINO + SAM 2.1** — frozen cell (0.4, off, 0.1, 0.2, 3, 0.15)

| Left out | Chosen on the other two | F1 on those two | F1 left out | Frozen cell there | Best cell there |
|---|---|---|---|---|---|
| cc5237fd77 | (**0.2**, **larger**, **0.25**, **0.4**, **6**, **0.25**) | 0.313 | **0.247** | 0.498 | 0.545 |
| acd95847c5 | (0.4, off, 0.1, 0.2, **2**, **0.25**) | 0.325 | 0.378 | 0.441 | 0.467 |
| f9f95681fd | (0.4, off, 0.1, 0.2, **6**, 0.15) | 0.483 | 0.153 | 0.153 | 0.213 |
| **Mean** | | 0.374 | **0.259** | 0.364 | 0.408 |

Bold values differ from the frozen cell.

**What happens on cc5237fd77.** TP/FP/FN summed over the three seeds:

| Model | Chosen without the scene | Frozen cell |
|---|---|---|
| SAM 3 | 1 / 21 / 20 | 10 / 36 / 11 |
| Grounding DINO + SAM 2.1 | 12 / 64 / 9 | 10 / 9 / 11 |

- SAM 3: a score threshold of 0.9 is slightly better than the frozen 0.7 on acd95847c5 (0.397 against 0.380) and equal on f9f95681fd, but it removes almost everything useful here.
- Grounding DINO: a threshold of 0.2 finds two units more and adds 55 false positives.

**Added after the folds were read, to explain them: the cells within 0.01 of the top mean.** The rule chooses among these. This is their F1 on the left-out scene:

| Model | Left out | Cells | Lowest | Median | Highest | Chosen |
|---|---|---|---|---|---|---|
| SAM 3 | cc5237fd77 | 120 | 0.044 | 0.058 | 0.230 | 0.044 |
| SAM 3 | acd95847c5 | 30 | 0.370 | 0.380 | 0.380 | 0.380 |
| SAM 3 | f9f95681fd | 30 | 0.233 | 0.233 | 0.233 | 0.233 |
| Grounding DINO + SAM 2.1 | cc5237fd77 | 23 | 0.224 | 0.455 | 0.498 | 0.247 |
| Grounding DINO + SAM 2.1 | acd95847c5 | 48 | 0.342 | 0.415 | 0.467 | 0.378 |
| Grounding DINO + SAM 2.1 | f9f95681fd | 12 | 0.000 | 0.076 | 0.153 | 0.153 |

- For SAM 3 without cc5237fd77, every near-top cell is worse there than the frozen cell. The tie-break is not the cause.
- For Grounding DINO without cc5237fd77, the near-top cells score anything from 0.224 to 0.498 there. Two scenes cannot tell them apart, and the rule took one of the weak ones.

## Verdict

- **The choice depends on cc5237fd77.** With that scene in, SAM 3 gets the frozen cell in both folds. Grounding DINO keeps its threshold, containment, fusion overlap and support, and changes only k and the gate. Without it, both models get another score threshold and lose much of their F1 on that scene.
- **The mean F1 on the left-out scene is lower than the frozen cell's:** by 0.084 for SAM 3 (0.219 against 0.304) and by 0.105 for Grounding DINO (0.259 against 0.364). All of the SAM 3 gap and four fifths of the Grounding DINO gap come from the cc5237fd77 fold. Part of the gap is the frozen cell's advantage of having been chosen with that scene.
- **So the selection-scene F1 of the frozen points is optimistic,** and three scenes are too few to fix these six values firmly. This agrees with the two held-out scenes of notebook 07, where the frozen points score 0.184 (SAM 3) and 0.163 (Grounding DINO). The held-out runs of notebooks 07, 11 and 12 remain the measure of how the frozen points do on new scenes.
- **Limits.** Three folds show how stable the choice is and nothing finer. The vocabulary and the design choices were made on all three scenes, so this check does not measure them.

## Decision

No change. The frozen operating points and all reported results stay as they are.
