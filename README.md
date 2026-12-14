# Personalized Financial Sentiment System

Bachelor thesis implementation of a modular monolith using RAG, LLM-based
chunk scoring, and deterministic Investment Thesis personalization.

## Project Status

- Target implementation: `src/sentiment_system/`
- Legacy reference POC: `poc/`
- Architecture: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Research decisions: [`docs/THESIS_DECISIONS.md`](docs/THESIS_DECISIONS.md)
- Supervisor reference: [`docs/Inżynierka_arch.docx`](docs/Inżynierka_arch.docx)

The thesis package implements cached public-document ingestion, batch scoring,
company snapshots, deterministic personalization, and prediction history. The
legacy POC is preserved for comparison and sample data.

The application reads public SEC filings and investor-relations releases and
transcripts from the cache. It does not ingest investor-relations email.
Historical stock and ETF prices come from a separate Nasdaq snapshot used for
evaluation.

## Thesis Repository

The LaTeX source for the written thesis lives in the separate
[`sentimentAI-thesis` Overleaf project](https://www.overleaf.com/project/69a55c8a6d40d46875fad34c).
The local Git checkout is `../sentimentAI-thesis/`, alongside this repository
and `../sentimentAI-data/`.

## Development Setup

```bash
uv sync
cp .env.example .env
```

This project uses Python 3.13, pinned by `.python-version`. If the local `uv`
configuration points to an unavailable private package index, the project
configuration uses public PyPI and an alternate-index strategy so normal
`uv sync`, `uv build`, and `uv run` commands can continue without private-index
credentials.

## Research Data Repository

Research inputs live in the separate `sentimentAI-data` repository rather than
in the application repository. `SENTIMENT_DATA_ROOT` is required before running
the SEC acquisition tools:

```bash
export SENTIMENT_DATA_ROOT=/path/to/sentimentAI-data
```

The acquisition tools fail fast when this variable is not set, preventing
research data from being written into the application repository by accident.

### Final Corpus Acquisition

The current research sample is **META, CRM, V, DIS, WHR, T**. Full historical
SEC acquisition and IR transcript curation use the reproducible workflow in
[`docs/RESEARCH_HISTORY_ACQUISITION.md`](docs/RESEARCH_HISTORY_ACQUISITION.md).
The external data repository's `data/research_history/README.md` and
`inventory.json` report actual files, date ranges, form counts, and gaps.
The historical cache is the acquisition superset for final corpus selection.
The frozen source selection is `thesis-v2-current-cache`: 363 eligible records from
2021-08-27 through 2026-08-27, with held-out publications starting 2024-08-28.
See decision [0015](decisions/0015-corpus-contract-corrections.md) for the derived
split, downloaded/reviewed sector evidence and operational/evaluation separation.
The active cleaned materialization is **`thesis-v2-current-cache-sec-form-aware-v2`**;
[decision 0016](decisions/0016-reviewed-cleaned-corpus-publication.md) retains the
original materialization, re-cleans all 243 SEC filings with the reviewed
implementation, and preserves all 120 transcript artifacts unchanged.
Operational ingestion also reads the full SEC history manifests. Stable original
byte revisions and immutable cleaned/chunk derivations are separated under
[decision 0017](decisions/0017-operational-history-and-source-derivations.md),
including PDF hash preservation and populated-database migration 0011.
The completed market/evaluation bundle is
**`thesis-v2-current-cache-sec-form-aware-v2-market-v1`**, linking the unchanged
corpus to eleven Nasdaq stock/ETF series through 2026-10-16, saved raw responses,
hash-pinned provenance and all five horizons' complete/unavailable coverage.
See [decision 0018](decisions/0018-frozen-market-snapshot-and-evaluation-coverage.md).

Publish the cleaning revision from the existing frozen selection, predecessor
corpus and saved extraction reviews (entirely offline):

```bash
export SENTIMENT_DATA_ROOT=/path/to/sentimentAI-data
uv run python -m scripts.acquire_corpus
uv run python -m scripts.freeze_evaluation_manifest --verify
```

See [`docs/FINAL_CORPUS_ACQUISITION.md`](docs/FINAL_CORPUS_ACQUISITION.md) for
the sector download/review workflow and immutable corpus layout. Never commit `.env`, its
`SEC_USER_AGENT` value, or acquired source material.

The exact data Git revision is pinned in `research-data.lock.json`. See
[`docs/FEAT_015_DELIVERY.md`](docs/FEAT_015_DELIVERY.md) for artifact identities,
verification results, infrastructure checks, and publication status.

The manual pipeline accepts `source_scope=operational` (the default broad cache)
or `source_scope=frozen` (the approved immutable corpus). Both use documents
published strictly before the requested `as_of`. See the
[cached-corpus runbook](docs/LOCAL_CACHED_CORPUS_RUNBOOK.md#explicit-frozen-corpus-batch)
for requests, research startup requirements, run/failure evidence, and verification.

Use `POST /companies/{company}/ingest` to prepare one company's cached documents
without scoring. It supports operational/frozen scope, returns total and
embedded/reused chunk counts with a fresh audit run, and avoids repeat embedding
calls for compatible points. See the
[standalone ingestion workflow](docs/LOCAL_CACHED_CORPUS_RUNBOOK.md#prepare-one-company-without-scoring).

### Reviewed chunking

`CHUNKING_VARIANT=native` is the default source-structure-first chunker with native
semantic boundaries. `structure` disables semantic boundary embeddings;
`baseline` selects the historical `processing-v2` three-sentence implementation.
The author accepts this general-purpose, best-effort refinement under
[decision 0022](decisions/0022-best-effort-chunking-acceptance.md): occasional
structural recognition mistakes are documented limitations.
Both company ingestion and batch runs use the same selection. Source excerpts,
structural references, omitted-page-noise spans, tokenizer/model identities and
processing fingerprints are persisted without replacing historical evidence.

The reviewed variants count complete excerpt-plus-structural-context inputs
against both real model tokenizers (512 embedding tokens by default and at most
2,000 scoring tokens). Installed Ollama BERT/WordPiece and Llama-3 tokenizers are
restored from GGUF metadata. For Cyfronet or another scoring tokenizer, configure
`CHUNKING_SCORING_TOKENIZER` with the exact model's local `tokenizer.json`; in
Compose this must be available under the `/data` mount. Missing/unsupported
tokenizers fail the audited ingestion attempt, without estimating token counts.
Baseline replay retains its historical behavior, including whitespace counting.

Known limitations include incomplete speaker recognition in a word-per-line CRM
transcript and an AT&T table whose required context exceeds the configured budget.
The latter remains an explicit processing failure and can fail a company
ingestion/batch attempt; required financial information is not silently truncated.

See [FEAT-041 delivery](docs/FEAT_041_DELIVERY.md) for migration, review evidence,
configuration and reproducible verification.

`RAG_VARIANT=standard` is the default. `RAG_VARIANT=contextual` generates a
separate description for each chunk and uses it for both indexing and scoring
without changing the original quotation. The interactive prediction route
applies the Investment Thesis to saved snapshots. At the thesis cutoff
(`d996f7e`), evidence was sorted by importance and publication date. Current
`main` can rerank displayed evidence with a local cross-encoder and falls back
to the original ordering when reranking is unavailable. See the
[FEAT-033 delivery record](docs/FEAT_033_DELIVERY.md),
[`bootstrap/context.py`](src/sentiment_system/bootstrap/context.py) and
[`generate_prediction.py`](src/sentiment_system/application/use_cases/generate_prediction.py).

The data repository contains raw source snapshots, market-price inputs, CIK
metadata, and acquisition manifests. Do not commit credentials or private
documents there.

## Development And Test Contract

The normal implementation loop is intentionally Docker-free. Run formatting,
linting, typing, tests, builds, and dependency audits directly through `uv`:

```bash
make test
make check
```

These commands must not start containers, build Docker images, or require a
running Docker daemon. Unit tests, local API tests, in-memory batch tests, and
cached-data tests use local or fake adapters. PostgreSQL, Qdrant, and full
Compose checks are separate infrastructure/e2e checks run in CI or explicitly
when validating a deployment.

## Local Services

Start the local integration environment with:

```bash
docker compose up --build
```

The API health check is at `http://localhost:8000/health`, and the workbench is
at `http://localhost:8000/ui/`. The metrics adapter was a placeholder at the
thesis cutoff; current `main` exposes HTTP metrics to Prometheus and ships a
Grafana dashboard.

The AWS EC2 deployment setup is described in
[`infra/deploy/README.md`](infra/deploy/README.md). Scoring is started manually
through the batch endpoint or the workbench. Recurring scoring is planned.

Open the UI after `make deploy` to create a local account, manage an Investment
Thesis, run a cached-corpus batch for the available research companies, and
inspect a prediction without composing curl requests. The API key is retained
only in the current browser session. See
[`docs/LOCAL_CACHED_CORPUS_RUNBOOK.md`](docs/LOCAL_CACHED_CORPUS_RUNBOOK.md) for
the browser workflow.

## Make Commands

Common development commands are available through the `Makefile`:

```bash
make sync
make test
make check
make compose-config
make deploy
make status
make logs
make down
```

`make deploy` starts the local Docker Compose integration stack in the
background. It is not a production deployment command.

`make compose-config` is an explicit Compose validation command and is not part
of the fast local `make check` loop. Use `make deploy` for the long-lived human
demo or local server.

## Checks

```bash
uv run black src tests
uv run isort src tests
uv run black --check src tests
uv run isort --check-only src tests
uv run ruff check src tests
uv run mypy
uv run pytest
uv build
uv run pip-audit
```

GitHub Actions additionally starts PostgreSQL and Qdrant and performs the
containerized integration checks and Compose validation. Those Docker steps are
CI/e2e checks, not part of the normal local implementation loop.

## Architecture

The implementation uses a small hexagonal core:

```text
domain -> application use cases -> ports -> adapters
```

The research pipeline is:

```text
ingest -> normalize -> chunk -> embed -> score -> aggregate
       -> apply Investment Thesis -> evaluate
```

Docker Compose wires the application to PostgreSQL and Qdrant. The evaluation
use case consumes predictions and the pinned Nasdaq data separately from the
interactive workbench.
