# Lab notebook

One file per experiment: `NN-short-title.md`, numbered in order. An entry is written when the experiment is run, with numbers taken from the run's output files; nothing is reconstructed from memory.

About the entries:

- Commit hashes and `rev*` tags refer to the private development history, which is not part of this repository. Statements that a run was declared before it ran can be checked only in that history.
- Raw run outputs (`results/`, `outputs/`) are not in the repository. The scripts of the post hoc analyses (notebooks 13 to 15), which entries cite by their path under `outputs/`, are in `scripts/posthoc/`; helper scripts of the verifiers are not included. The stored results are in `docs/tables/`: `n13_verdicts.json` (the false-positive verdicts; the label-audit verdicts are not published), `n14_vocab.json`, `n15_pr.json` and `n16_loso.json` (notebook 16). For notebook 17 neither the scripts, nor the labels made by AI agents, nor stored results are included.
- "The author" is the owner of this project; executor, coordinator and the other roles are Claude Code sessions ([ai_usage.md](../ai_usage.md)).
- Where an entry speaks of a "hand" check or correction of the ground-truth edges, AI agents made it by looking at rendered crops (D-3).

Template:

```markdown
# H-<n> <title>   (or: <title>, exploratory)

- commit: <short hash> · script: `<path>` · params: `<run spec json>` · raw: `results/<run>/` (gitignored)
- seeds: <…> · wall-clock: <…> · GPU hours: <…> (also logged in docs/ai_usage.md)

## Question
What we want to know and why it matters for the task.

## Hypothesis
H-<n>: "<verbatim text from hypotheses.md>". Refuted if <…>. Or: Exploratory.

## Setup
Scenes, frames, depth source, segmenter, parameters, seeds, command to reproduce. Flaws of earlier versions.

## Result
| variant | P | R | F1 | anchor acc | centroid err median / p90 |
|---|---|---|---|---|---|

## Verdict
Supported / refuted / inconclusive, with the numbers against the threshold.

## Decision
What changes or stays (link D-n), or "no change".
```
