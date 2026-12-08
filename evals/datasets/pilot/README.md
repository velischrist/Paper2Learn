# Shared three-paper pilot

This directory contains the team's versioned input definitions. It is **not ignored by Git**. Commit it together with `evals/pilot.py` and the dependency lockfile so teammates can reproduce the same inputs.

From the repository root:

```sh
uv sync --project backend --group eval
uv run --project backend --group eval python -m evals.pilot
```

This downloads missing PDFs into `evals/datasets/local/pdfs/`, checks their SHA-256 hashes, extracts every page into `evals/datasets/local/pilot/`, and validates the six cases in `cases.json`. Existing downloads are reused. The command makes **no model calls**, requires no API key, and does not run Harbor or modify the budget ledger.

| Paper | Pinned arXiv version | Pages | Objectives |
| --- | --- | ---: | --- |
| [Attention Is All You Need](https://arxiv.org/abs/1706.03762v7), Vaswani et al. | 1706.03762v7 | 15 | Scaled/multi-head attention; position information and masking |
| [GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning](https://arxiv.org/abs/2507.19457v2), Agrawal et al. | 2507.19457v2 | 96 | Reflective prompt improvement; Pareto selection and merging |
| [ReAct: Synergizing Reasoning and Acting in Language Models](https://arxiv.org/abs/2210.03629v3), Yao et al. | 2210.03629v3 | 33 | Reason/action/observation loop; evidence and retrieval failure modes |

The same six cases feed both evals and both systems. Backgrounds and objectives are in `cases.json`; no annotations or human evaluation are required. Full extracted text, including appendices, is used. The offline preparation command allows 100 pages for this dataset; the app's 30-page upload limit is unchanged. The existing 20 MB and input-token limits still apply.

All model roles use Claude Sonnet 5.5 by default. The full-text pilot was estimated at approximately $5.39 in new charges before repairs/fallbacks; this is an estimate, not a guaranteed maximum. The shared cumulative cap also includes prior charges and unresolved reservations, and each request needs conservative reservation headroom. Agree on an adequate cumulative cap before starting paid jobs; preparation and export do not raise it.

`sources.json` pins download URLs, PDF checksums, page counts, license links, and extracted-passage checksums. If a download or extraction differs, preparation fails instead of silently changing the benchmark. Use the locked backend environment. To regenerate an extraction, remove only its directory under `evals/datasets/local/pilot/`, then rerun preparation; do not delete the app budget ledger.

PDF text extraction is not a transcription of the figures. In particular, some labels in ReAct's embedded diagrams extract poorly; the surrounding prose describing the selected objectives is readable. The original PDFs are retained for inspection. GEPA's long appendices also make its full-text calls substantially larger; the budget guard may block a run that cannot fit the remaining allowance.

## Why download instead of committing every PDF?

The former local-only dataset approach did not give teammates a reproducible setup. The shared manifest, cases, and setup command now do. Raw downloads and extracted full text remain local; results and credentials remain ignored too.

The arXiv listings for Attention and GEPA link to the [arXiv non-exclusive distribution license](https://arxiv.org/licenses/nonexclusive-distrib/1.0/), which grants distribution rights to arXiv rather than a general redistribution license. ReAct is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). A uniform download step avoids republishing the first two papers while still giving everyone identical source bytes. Downloaded PDFs are unchanged; extracted text is a derived local representation. The paper authors retain their rights; the repository's code license does not relicense these papers.

## When ready to run paid evaluations

Preparation is already sufficient to inspect or validate the cases. Later, configure the backend model credentials and export Harbor tasks (export itself makes no model calls):

```sh
uv run --project backend --group eval python -m evals export \
  --dataset evals/datasets/pilot/cases.json --out evals/results/pilot
```

The paid run commands are in the main `evals/README.md`. They are intentionally not part of preparation.
