# Shared eight-paper artifact benchmark

The benchmark contains **five CS papers and three biology papers**, with two broad learning objectives per paper: sixteen cases per task, thirty-two outputs per task across two systems, sixty-four outputs for quizzes and visuals together. The original Attention, GEPA, and ReAct cases are preserved. The five additions were selected on December 8, 2026 from publications in the preceding twenty years, for subject diversity, influential contributions, accessible primary-source PDFs, and usable extraction—not to favor either system.

| Paper | Domain | Publication / pinned version | Pages |
| --- | --- | --- | ---: |
| [Attention Is All You Need](https://arxiv.org/abs/1706.03762v7) | computer science | 1706.03762v7 | 15 |
| [GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning](https://arxiv.org/abs/2507.19457v2) | computer science | 2507.19457v2 | 96 |
| [ReAct: Synergizing Reasoning and Acting in Language Models](https://arxiv.org/abs/2210.03629v3) | computer science | 2210.03629v3 | 33 |
| [Deep Residual Learning for Image Recognition](https://openaccess.thecvf.com/content_cvpr_2016/html/He_Deep_Residual_Learning_CVPR_2016_paper.html) | computer science | 2016 | 9 |
| [In Search of an Understandable Consensus Algorithm](https://www.usenix.org/conference/atc14/technical-sessions/presentation/ongaro) | computer science | 2014 | 18 |
| [RNA-programmed genome editing in human cells](https://elifesciences.org/articles/00471) | biology | 2013 | 9 |
| [Historical contingency and the evolution of a key innovation in an experimental population of Escherichia coli](https://doi.org/10.1073/pnas.0803151105) | biology | 2008 | 8 |
| [Highly accurate protein structure prediction with AlphaFold](https://www.nature.com/articles/s41586-021-03819-2) | biology | 2021 | 12 |

ResNet adds visual recognition and optimization; Raft adds distributed systems and safety reasoning. The biology additions span experimental genome editing, experimental evolution, and structural/computational biology. Backgrounds specify relevant undergraduate prerequisites for each paper; biology cases do not assume CS knowledge. Requests remain broad rather than detailed teaching checklists.

## Reproduce the inputs

```sh
uv sync --project backend --group eval
uv run --project backend --group eval python -m evals.pilot
```

Preparation downloads missing PDFs into `evals/datasets/local/pdfs/`, verifies SHA-256 pins, extracts all pages into `evals/datasets/local/pilot/`, verifies extracted-passage hashes, and validates all sixteen cases. It makes no model calls and does not change the budget. Cached downloads are reused. A changed source or extraction fails verification; do not silently replace pinned files. Use the locked backend dependencies.

`sources.json` and `cases.json` are versioned; PDFs and extracted text remain ignored local inputs. The source manifest records versions, source/download URLs, publication metadata for additions, licensing references, selection rationale, and extraction limitations. Access does not imply redistribution permission; do not commit downloaded PDFs. The offline 100-page allowance does not change the application's upload limit or the existing PDF parsing safeguards.

## Versions and extraction limitations

- Raft uses the clean **author extended version**, pinned to a 2016 repository revision, of the 2014 USENIX paper. The proceedings PDF was rejected because of corrupted text extraction.
- AlphaFold includes the publisher article, Methods, and Extended Data. Separately hosted supplementary information is not bundled, as with other separately hosted supplements.
- LTEE's main prose is readable, but some phenotype/math glyphs extract as font codes. The retained PDF is the diagnostic reference; cases target contingency and experimental reasoning rather than symbolic calculation. ReAct also has imperfect extraction of embedded diagram labels. Missing evidence should lead the judge to abstain, not invent a score.
- Accessible Jinek 2013 was selected instead of the inaccessible 2012 PDF. LTEE was selected instead of Tabula Muris/Drop-seq PDFs that exceeded the existing parser safeguards.

## Export and evaluation

```sh
uv run --project backend --group eval python -m evals export \
  --dataset evals/datasets/pilot/cases.json --out evals/results/expanded
```

Export is free. The paid Harbor commands are in `evals/README.md`; all roles default to Claude Sonnet 5.5 and share the existing cumulative ledger. The older three-paper cost estimate is **not** an estimate for this expanded benchmark. Preserve historical charges and reservations, and assess available allowance before a full paid run. Preparation/export does not run the newly added cases or produce quality scores.

See `evals/EVALUATION.md` for matched-case comparisons, domain and paper-level reporting, repeated runs, held-out cases, judge variability, and uncertainty. Eight papers improve coverage but do not alone establish statistical significance. Do not combine historical three-paper results with new generator/evaluator versions as if they were one homogeneous run. The human-study paper selection is unchanged.
