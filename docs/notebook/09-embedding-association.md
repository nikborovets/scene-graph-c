# Association with the visual embedding (D-9, R-5, H-4)

## Pre-declaration (2026-12-14)

This section is written and committed before any run with the embedding term. It lists every run, the grid, the selection rule and every reported number.

**What stays:**
- The frozen main results (notebooks 06–08) stand.
- No frozen file changes.
- This is one time-boxed round, requested by the coordinator. The task lists "data association by class, position and visual embedding" as an objective, and the embedding term was never wired in before the freeze.
- If one round is not enough, the report says the term was implemented and evaluated only as far as this round goes.

### What is added (as D-9 and R-5 describe it)

- **Fused-object embedding:** the L2-normalised mean of the stored CLIP ViT-L/14 crop embeddings of the object's kept views.
  - The crop is the detection box padded by 20 px (`scripts/embed_crops.py`, computed blind overnight for all 10 scenes).
  - Every kept detection has one: the crop embeddings were stored for score ≥ 0.1, below both frozen thresholds (0.7 and 0.4).
- **G′ node embedding:** the L2-normalised mean over the node's 3 most visible frames.
  - The frames are those with the most pixels of its instance in the rendered GT id map; ties go to the earlier frame.
  - The crop is the box of that GT mask, scaled to RGB resolution and padded by 20 px (`scripts/embed_nodes.py`).
  - This stands in for the embedding that a node of an earlier graph would carry from its last observation.
  - Only nodes that remain in G′ are read, so a removed thing never contributes an embedding.
- **Association cost:**
  - A pair with both embeddings costs `d/g + w·(1 − cos)` and is vetoed if `cos < c_min`.
  - A pair where either side has no embedding keeps the class-and-position cost and is never vetoed.
  - The class gate and the centroid gate g stay as frozen. The embedding can only veto or re-rank pairs that class and position already allow.
  - The solver is unchanged: most pairs first, then the lowest cost.
- **Code:** `association.EmbeddingTerm`, `pipeline.EmbeddingSettings` (off by default), `pipeline.object_embeddings`.
  - With the term off, the config dict and the hashes are unchanged (d6dcbbcf, 3c2bf3a5; a test checks this).

### Where it can matter and where it cannot (stated before the runs)

- **It acts only on same-class pairs within the gate** (0.25 m for SAM 3, 0.15 m for Grounding DINO + SAM 2.1).
  - **The veto can turn a match into an insert:**
    - it recovers a removed thing that the plain rule absorbed into a nearby remaining node of the same class;
    - or it creates a duplicate when the match was right.
  - **The weight can change which node an object updates.**
- **It cannot change:**
  - detection, cleaning or fusion, so it cannot move recall lost before association;
  - the label of an inserted object, so the class confusions on 9071e139d9 (book / paper / picture) stay; *corrected after the runs: the confusions are cup/mug, paper and picture/poster (report verifier)*;
  - insertions far from every same-class node: fragments and duplicates beyond the gate.
- **Upper bound for recall:** the main runs' recall decomposition gives the number of removed things lost in association. That number is the most the term can recover. It is reported next to the result.
- **Class-confusion diagnostic** (no run): the number of class-aware FPs on 9071e139d9 that lie within the gate of a remaining node of another class. That is the most a class-relaxed, embedding-based match could absorb. It is future work, not run here.

### Runs

Seeds 0–2. Each segmenter keeps its own frozen downstream. Code at one commit.

| Id | What | Scenes | Runs |
|---|---|---|---|
| E0 | `embed_nodes.py`: G′ node embeddings | all 5 | 5, GPU 0, once (an input, not a result) |
| E1 | grid on top of each frozen file (`run_pipeline.py --grid-base configs/frozen/<model>.json`): `embedding.weight` ∈ {0, 1} × `embedding.min_cos` ∈ {−1 (off), 0.6, 0.7, 0.8, 0.85, 0.9}, weight the slower axis | 3 selection | 2 models × 3 scenes × 12 cells |
| E2 | the picked cell of each model as a declared analysis variant (`configs/frozen/analysis/<model>_emb.json`), run once with `--evaluation-run` | 2 evaluation | 2 × 2 |

- **Cell 0** (weight 0, `min_cos` −1) is the frozen operating point. Its runs must have the frozen config hash and the same scores as notebook 06; this is a reproduction check.
- **Pick:** the D-6 three-scene rule (`scripts/select_cells.py`):
  - highest mean class-aware F1 at τ 0.25;
  - within 0.01 of it, the smallest worst-case shortfall from each scene's best cell;
  - then the earlier cell.
  - The baseline comes first, so ties favour no embedding.
- **If the rule picks cell 0 for a model:** the best cell with the term on, under the same rule restricted to those cells, is run in E2 instead. It is reported as "not selected". So the evaluation scenes always see the term once, and the pick is still reported as the baseline.
- **No further grid and no second evaluation run.**
- **Bug clause:** if the code review finds a bug that changes results, E1 and E2 are re-run once after the fix, and the reason is recorded here.

### Reported numbers

1. **E1 table:** per model, cell and selection scene: F1, P, R and duplicate FPs at τ 0.25, the mean, the worst shortfall and the pick.
2. **E2 vs the frozen main runs** of notebook 07, per evaluation scene (seed means and pooled counts):
   - F1, P, R and in-vocabulary R at τ 0.25;
   - duplicate FPs;
   - anchor accuracy.
3. **Decisions changed by the term** in E2 (from `associations.json`), each with its outcome:
   - matched → inserted, inserted → matched, node changed;
   - outcome: a removed thing turned into a TP, a new FP (duplicate or other), or no change to the score.
   - Also: pairs allowed and pairs vetoed, and the cosine distribution of allowed pairs.
   - Split by whether the pair is the same GT instance (diagnostic instance ids, never an input), to show how well CLIP separates them.
4. **The two bounds above:** association losses in the main runs; FPs within the gate of a node of another class.

### H-4

- **H-4 (`docs/hypotheses.md`):** the embedding lowers duplicate insertions by ≥ 25 % without lowering recall at τ 0.25. It is evaluated on the E2 runs against the frozen main runs, pooled over the two evaluation scenes and three seeds, per model:
  - **supported:** duplicates fall by ≥ 25 % and pooled recall does not fall;
  - **refuted:** otherwise.
- **Testability caveat:** the main runs have only 5 (SAM 3) and 0 (Grounding DINO + SAM 2.1) duplicate FPs on the evaluation scenes, pooled over seeds. These counts come from the notebook 07 score files, which are already reported.
  - A model with fewer than 4 pooled duplicates in its main runs gets "not testable on these scenes" for the duplicate part. Its recall change is still reported.
- **Selection scenes:** the same comparison is reported there too, labelled "chosen on these scenes" (12 and 3 duplicates in the main runs; corrected after the runs, the pre-declaration said 17, which wrongly added the 5 evaluation-scene duplicates).

## Results (2026-12-14)

**Run record:**
- E0 (node embeddings): commit 7b7730d-dirty (the term's code before commit). 48/48 things embedded on 0d2ee665be and 90/91 on 9071e139d9.
- E1 (grid): commit e5c443a. 72 cell runs (2 models × 3 selection scenes × 12 cells), all exit 0.
- E2 (evaluation runs): commit 94caf58. 4 runs with `--evaluation-run` from `configs/frozen/analysis/{sam3,gdino_sam2}_emb.json` (hashes 3297d592, f97007e4).
- Analysis: `scripts/analyse_embedding.py` → `outputs/a9/embedding.json`. It ran with a one-line fix to its own class-map call, committed with this entry.
- **Reproduction check:** cell 0 of E1 has the frozen hashes (d6dcbbcf, 3c2bf3a5) and the notebook 06 scores.
- **Deviation:** the E1 cell with `min_cos` 0.6 has hash 1b328e06 / 61d1bcb0, not that of the variant file. The grid JSON gave the weight as the integer 0 and the variant file has 0.0. The settings are otherwise identical.
- The E2 code adds only a diagnostic list (`allowed_pairs`) to `associations.json`. The decisions are unchanged (tests). So E1 and E2 ran at two commits, not one as declared, and the E1 runs lack the per-pair list.
- **Adversarial review (Opus) of e5c443a:** no bug that changes results.
  - The stored-detection indices, kept views and embedding rows were checked on 331 real masks. Every kept view of every E1/E2 run found its embedding.
  - Cell 0 reproduces the frozen associations in every seed.
  - Small fixes after the runs, with no effect on them: an empty-input reshape and the manifest's label for the node count. D-9 now says "detection box"; the box differs little from the mask box (median IoU 0.91–0.95).
- **E2 equals the frozen runs by construction:** the fallback cell (`min_cos` 0.6) vetoed nothing in any E1 run, and every allowed pair in E2 is above 0.88.
- **Caveat:** node and object embeddings come from the same scan, often the same frames. Same-instance cosines are therefore higher than they would be against an earlier graph.

### E1: the selection grid

Pooled over the three selection scenes and three seeds at τ 0.25, class-aware. "Mean F1" is the D-6 mean of the per-scene seed-mean F1.

| Model | weight | min_cos | Mean F1 | Worst shortfall | TP | FP | of which duplicates |
|---|---|---|---|---|---|---|---|
| SAM 3 | 0 | off (−1), 0.6, 0.7 | 0.304 | 0 | 31 | 114 | 12 |
| SAM 3 | 0 | 0.8 | 0.290 | 0.028 | 31 | 122 | 20 |
| SAM 3 | 0 | 0.85 | 0.278 | 0.039 | 31 | 131 | 29 |
| SAM 3 | 0 | 0.9 | 0.271 | 0.044 | 31 | 138 | 36 |
| GDINO + SAM 2.1 | 0 | off, 0.6, 0.7, 0.8 | 0.364 | 0 | 26 | 57 | 3 |
| GDINO + SAM 2.1 | 0 | 0.85 | 0.352 | 0.035 | 26 | 60 | 6 |
| GDINO + SAM 2.1 | 0 | 0.9 | 0.330 | 0.060 | 26 | 72 | 18 |

- **Weight 1:** the rows with weight 1 are identical to weight 0 in every column, for both models. Within the gate there is rarely more than one same-class candidate, so a re-ranking has nothing to choose between.
- **Pick:** the rule picks cell 0, the baseline, for both models.
- **E2 cell:** by the declared fallback, E2 ran the best cell with the term on: `min_cos` 0.6, weight 0, the first of the tied cells.
- **What a tighter veto does:** it never adds a TP. It only turns correct matches of remaining things into duplicate insertions.

### E2: the evaluation scenes

**Scores:** the E2 runs score exactly as the frozen main runs on both evaluation scenes, for both models: the same TP, FP and duplicates, and the same anchor accuracy.

| Model | Scene | Main TP / FP / dup | E2 TP / FP / dup | Allowed pairs | Vetoed |
|---|---|---|---|---|---|
| SAM 3 | 0d2ee665be | 9 / 54 / 3 | 9 / 54 / 3 | 27 | 0 |
| SAM 3 | 9071e139d9 | 12 / 45 / 2 | 12 / 45 / 2 | 96 | 0 |
| GDINO + SAM 2.1 | 0d2ee665be | 7 / 18 / 0 | 7 / 18 / 0 | 11 | 0 |
| GDINO + SAM 2.1 | 9071e139d9 | 4 / 6 / 0 | 4 / 6 / 0 | 9 | 0 |

- **No decision changed:** no matched → inserted, inserted → matched or node change. Every object and every node had an embedding.
- **Cosines of the allowed pairs**, split by whether the object's majority diagnostic instance is the node (pooled over seeds):

| Model | Scene | Same instance: n, min, median, max | Other instance: n, min, median, max |
|---|---|---|---|
| SAM 3 | 0d2ee665be | 27, 0.924, 0.961, 0.975 | 0 |
| SAM 3 | 9071e139d9 | 54, 0.930, 0.975, 0.993 | 42, 0.890, 0.942, 0.973 |
| GDINO + SAM 2.1 | 0d2ee665be | 11, 0.950, 0.959, 0.982 | 0 |
| GDINO + SAM 2.1 | 9071e139d9 | 4, 0.922, 0.922, 0.951 | 5, 0.929, 0.929, 0.965 |

- **Separability:** the two distributions overlap. Every allowed pair is above 0.88, and same-class crops of different instances (books, papers, mugs on 9071e139d9) reach 0.97.
  - A veto that removes most different-instance pairs also removes most same-instance ones. That is what E1 shows on the selection scenes.
  - Mean CLIP crop embeddings do not tell these same-class instances apart.

### Bounds (main runs, pooled over seeds)

- **Removed things lost in association**, the most the term could recover: SAM 3 2 (0d2) + 4 (9071) = 6 of 105 evaluation units; Grounding DINO + SAM 2.1: 0.
- **Class-aware FPs within the gate of a remaining node of another class**, the most a class-relaxed embedding match could absorb (not run):
  - SAM 3: 5 (0d2) + 11 (9071) evaluation FPs, out of 99;
  - Grounding DINO + SAM 2.1: 0 of 24.

### H-4

- **SAM 3: refuted** on the evaluation scenes. Duplicates are 5 → 5 (not 25 % fewer) and pooled recall is unchanged (0.200 → 0.200).
- **Grounding DINO + SAM 2.1: not testable** on these scenes, since its main runs have no duplicates there. Recall is unchanged (0.105).
- **Selection scenes** (where the cell was chosen): with the term on, duplicates never fall. They rise from 12 to 36 (SAM 3) and from 3 to 18 (Grounding DINO) as `min_cos` tightens.

## Conclusion

- **The embedding term is implemented as D-9 describes and evaluated in one round. It has no effect:**
  - the declared rule keeps the baseline for both models;
  - the best cell with the term on leaves every decision on the evaluation scenes unchanged;
  - any veto strict enough to act removes correct matches and adds duplicates.
- **Why:**
  - Association has almost nothing to fix: at most 6 of 105 evaluation units are lost there.
  - Mean CLIP crop embeddings do not separate same-class instances: cosines are 0.89–0.99 for both same and different instances.
- **Where an embedding could matter** is the class gate. A class-relaxed match could absorb up to 16 of SAM 3's 99 evaluation FPs. That is future work, not run here.
- The frozen results are unchanged. No second round was run.
