# Post hoc analysis scripts

The scripts behind sections 4.11, 4.12 and 4.13 of [the report](../../docs/report.md) and notebooks [13](../../docs/notebook/13-why-scores-are-low.md), [14](../../docs/notebook/14-wider-vocabulary.md) and [15](../../docs/notebook/15-precision-recall-curve.md). They are kept to show how those numbers were made. They are not part of the pipeline: no frozen configuration depends on them.

## What runs without the data set

Two scripts need only files of this repository:

```bash
uv run python scripts/posthoc/fp_table.py
```

```bash
uv run python scripts/posthoc/draw_check_sample.py
```

- `fp_table.py` recomputes the full false-positive adjudication of section 4.11 from `docs/tables/n13_verdicts.json` and `docs/tables/b3.json`: agreement of the judges, shares of the false positives with intervals, precision against the room, large boxes and commonest classes.
- `draw_check_sample.py` repeats the draw of the 40 items that a person checked.
- `tests/test_posthoc.py` compares both with the published numbers.

Everything else needs the outputs of the pipeline, and some scripts also the ScanNet++ frames. Run those in the container of this repository: the crop renderers use OpenCV, which only the container has.

## Paths

`paths.py` takes them from the environment. The defaults are the mounts of `docker/run.sh`.

| Variable | Holds | Default |
|---|---|---|
| `SGC_OUTPUTS` | outputs of the pipeline: runs, masks, GT graphs (only read) | `/outputs` |
| `SGC_DATA` | ScanNet++ root with `data/<scene>/` (only read) | `/data` |
| `SGC_POSTHOC` | results of these scripts: `a13/`, `n14/`, `n15/` | `SGC_OUTPUTS` |

`a13`, `n14` and `n15` are the folders of notebooks 13, 14 and 15. Each script names its inputs and outputs at the top.

## Section 4.11: why the scores are low

| Scripts, in order | What they make |
|---|---|
| `label_audit_prep.py`, `label_audit_rescore.py`, `label_audit_table.py` | Label audit of the removed things, and the stored predictions scored again on the corrected labels |
| `audit_lib.py`, `audit_run.py`, `audit_causes.py`, `audit_cause_details.py` | Cause of every missed object, recall ceilings, threshold what-ifs |
| `fp_sample.py`, `fp_sample_table.py` | Declared sample of 240 false positives: the draw, the crops for the judges and the numbers |
| `fp_items.py`, `fp_verdicts.py`, `fp_table.py` | Full adjudication: 2,336 false positives merged into 767 items, the published verdict table, and the numbers |
| `draw_check_sample.py` | The 40 items of the human check |
| `size_rule.py`, `size_rule_table.py` | Fix 1, the size rule on predictions, and the corrected stage table |
| `support_fix.py`, `support_fix_table.py`, `support_fix_details.py`, `support_fix_pipeline_check.py`, `support_fix.patch` | Fix 2, the occlusion-aware support |
| `oracle_rooms.py` | Oracle masks on four more rooms |
| `side_gt_sizes.py`, `side_half_frames.py`, `side_table.py`, `side_failures.py` | Side experiment with bigger objects |

## Section 4.12: the precision–recall trade-off

| Scripts, in order | What they make |
|---|---|
| `sweep.py`, `sweep_run.py` | Every swept point, per scene and seed, from the stored masks |
| `sweep_members.py` | The judged false-positive nodes of the frozen runs, with class, centroid and verdict |
| `sweep_table.py` | One result file for the first half of the scenes (`dev`) and one for the second (`conf`), with the false positives of each point matched to the judged nodes. `docs/tables/n15_pr.json` is these two files under the keys `dev` and `conf`, plus a note |

## Section 4.13: a wider vocabulary

| Scripts, in order | What they make |
|---|---|
| `scripts/n14_seg_pool.sh`, `vocab_queue.sh`, `vocab_merge.py` | Segmentation with the 32 added prompts, merged with the stored masks, and the pipeline on the result |
| `vocab_score.py`, `vocab_aggregate.py` | Old and new runs scored on the same units, with the scene bootstrap |
| `vocab_diag.py`, `vocab_nms_check.py` | Why units of the 24 base classes change |
| `vocab_table.py` | `docs/tables/n14_vocab.json` |

## What cannot be repeated from this repository alone

- **Judgements.** The label audit and the false-positive verdicts were given by language-model agents that looked at rendered crops. The scripts count the verdicts, and `fp_sample.py` and `fp_items.py` also render the crops. The judging itself is not a script, and the script that rendered the crops of the label audit is not here. Published are the verdicts of the full adjudication (`docs/tables/n13_verdicts.json`). The verdicts of the declared sample and of the label audit are not, and neither are the crops, which show ScanNet++ content.
- **Fix 2** needs an option that was never merged. `support_fix.patch` holds it.
- **The bigger-objects experiment** ran on a separate copy with its own vocabulary and segmentation run. Only its analysis is here.
- **The wider vocabulary** ran on a copy with four changes, listed at the top of `vocab_queue.sh`.

## Checked against the stored results

Each script was copied from the version that made the published numbers; only paths, form and wording changed. The copies were then run on the stored inputs and compared with the stored outputs.

- **Equal:** every value compared, apart from run times, recorded paths and rounding noise below 1e-15 in `sweep_table.py`. Summaries were compared whole. Scripts that work scene by scene were compared on at least 3 scenes each: 20 of 100 jobs for the causes of misses, 14 of 86 for the sweep.
- **Not run:** `vocab_queue.sh`, which starts the pipeline; it was only tried with a stand-in for `docker/run.sh`.
- **One stored file differs from its own script.** The stored `a13/fix_size/results.json` gives the stage shares with 4 decimals instead of 3 and has one more key. The original script gives the same file as the copy.
- **One check looks worse than it is.** `audit_causes.py` prints a largest support-ratio difference of 0.56. The check finds objects by their frames alone, so it can compare two objects that were seen in the same frames. Compared with the class as well, the ratios are equal in all 17 jobs that show a difference.
- **Written later:** `fp_table.py`, `fp_verdicts.py` and the `report` block of `fp_sample_table.py` were put together from commands that had not been stored as files.

## Names in the notebooks

The notebooks name some of these scripts by where they first ran:

| Name there | Here |
|---|---|
| `outputs/a13/fn/fnlib.py`, `extra.py` | `audit_lib.py`, `audit_cause_details.py` |
| `outputs/n14/merge.py`, `n14_score.py`, `n14_agg.py` | `vocab_merge.py`, `vocab_score.py`, `vocab_aggregate.py` |
| `outputs/n14/diag.py`, `verify_b/mech.py`, `build_table.py` | `vocab_diag.py`, `vocab_nms_check.py`, `vocab_table.py` |
| `outputs/n15/sweep.py`, `run.py`, `members.py`, `analyse.py` | `sweep.py`, `sweep_run.py`, `sweep_members.py`, `sweep_table.py` |
