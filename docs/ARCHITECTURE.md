# Personalized Financial Sentiment System

Thesis-focused architecture for applying LLMs and RAG to heterogeneous company
information. The system produces reusable company sentiment first, then applies
an investor's Investment Thesis with transparent deterministic rules.

This document describes the thesis implementation in `src/sentiment_system/`
and identifies planned work. The baseline for the thesis description is
`main` commit `d996f7e` (2026-12-13). `poc/` is the legacy prototype.

## Scope

### Goals

- Ingest historical company information from multiple sources.
- Extract auditable chunk-level sentiment and importance signals.
- Aggregate signals into company sentiment for explicit time windows.
- Apply company- or group-specific investor theses without another LLM call.
- Preserve the evidence, configuration, and model output behind every result.
- Evaluate sentiment usefulness against subsequent market behavior.

### Non-goals

- Predicting an exact stock price or investment value.
- Full user-role authorization and production identity management.
- Ingestion of private investor-relations emails.
- Hosting a model as part of the application deployment; the app can use a
  configured Cyfronet or Ollama endpoint.

## Requirements

### Functional

- Store investor accounts and company/group-specific Investment Theses.
- Ingest and normalize cached SEC filings and public investor-relations releases
  and full earnings-call transcripts. The frozen sample is META/CRM/V/DIS/WHR/T.
- Use cached Nasdaq historical stock and benchmark ETF closes for evaluation.
- Calculate sentiment and importance for individual document chunks.
- Produce 30-, 90-, and 365-day company sentiment snapshots.
- Return both general sentiment and personalized Investment Thesis results.
- Return explanations and the crucial source chunks used by each result.
- Store prediction history and complete experiment provenance.
- Recompute data and scores in a manually triggered batch. Recurring scheduling
  is planned.

### Research and evaluation

- Use five years of historical source data and a two-year evaluation period.
- Evaluate forward market outcomes over 1-, 5-, 20-, and 60-trading-day horizons;
  a 252-trading-day horizon is optional.
- Compare the system with a deterministic keyword baseline and a no-signal market
  benchmark.
- Use forward excess return against a sector benchmark, with the S&P 500 as a
  fallback; report S&P 500 sensitivity results.
- Use only documents published before the prediction's `as_of` date. Evaluate
  from the first trading day strictly after `as_of`.

## Architecture

The system is a modular monolith. Components communicate through explicit
Python interfaces and database contracts; they do not need to be independent
network services for the thesis.

The operator starts a batch through the API. The batch reads the SEC and
public investor-relations cache, prepares chunks, indexes them in Qdrant,
and saves scores and company snapshots in PostgreSQL. The investor path
reads the required snapshots and Investment Thesis, applies deterministic
personalization, and persists the prediction and its evidence. Evaluation
takes supplied predictions and the Nasdaq price snapshot as separate inputs.

### Components

| Component | Responsibility |
|---|---|
| API | Account, Investment Thesis, prediction, history, and ingestion contracts |
| Batch | Coordinates ingestion, indexing, scoring, aggregation, and exclusion updates |
| Data Ingest | Loads cached sources, parses metadata, and normalizes documents |
| Processing and RAG | Creates chunks, embeddings, retrieval context, and contextual-RAG variants |
| Base Scoring | Uses the LLM to score chunk polarity and general importance independently of users |
| Sentiment Aggregator | Produces company/window scores from weighted chunk scores |
| Investment Thesis Engine | Applies deterministic, documented personalization rules |
| Evaluation | Joins signals with future cached market data and calculates research metrics |
| PostgreSQL | Stores users, theses, documents, scores, predictions, runs, and provenance |
| Qdrant | Stores persistent embeddings and searchable chunk payloads |
| Prometheus/Grafana | Optional Compose services; application metric instrumentation is outside this baseline |

## Data Flow

1. Ingest SEC `10-K`, `10-Q`, relevant `8-K`, and official investor-relations earnings releases and call transcripts.
2. Preserve the raw document and create a separately cleaned representation.
3. Parse source, company, publication date, document type, and content metadata.
4. Split documents into chunks and generate real local semantic embeddings.
5. Generate chunk polarity and importance scores with the LLM, independently of users.
6. Store chunks, scores, embeddings, prompts, raw responses, and model metadata.
7. Aggregate chunks into 30-, 90-, and 365-day company snapshots using
   importance, recency, and confidence weights for polarity.
8. Retrieve the relevant snapshots for an Investment Thesis.
9. Apply deterministic thesis rules to produce the personalized score and label.
10. Persist the result with source evidence, configuration, and experiment run ID.
11. Evaluate supplied predictions separately against forward benchmark-adjusted
    returns from the cached Nasdaq snapshot.

### Chunking, Context, and Evidence Ordering

[Decision 0021](../decisions/0021-structure-aware-contextual-retrieval.md)
records the RAG design and evaluation plan.

[`bootstrap/chunking.py`](../src/sentiment_system/bootstrap/chunking.py)
selects `native` structure-aware chunking with semantic boundaries by default.
`structure` disables semantic boundaries; `baseline` retains three-sentence
chunking. These choices apply to both standalone ingestion and the batch.

[`bootstrap/context.py`](../src/sentiment_system/bootstrap/context.py)
defaults to `RAG_VARIANT=standard`. `contextual` generates a separate
description for each chunk and uses it with the original passage in indexing
and scoring. The API exposes generated context apart from the source excerpt.
See the [FEAT-031 delivery record](FEAT_031_DELIVERY.md).

At the cutoff, prediction requires the latest eligible run to be completed
and to supply the required exact-date snapshots. Evidence is ordered by
importance, publication date, and chunk identifier. Financial
cross-encoder reranking and independent assessment of the variants are separate
from the pinned implementation. See
[`generate_prediction.py`](../src/sentiment_system/application/use_cases/generate_prediction.py)
and [`predictions.py`](../src/sentiment_system/domain/predictions.py).

Current `main` includes [FEAT-033](FEAT_033_DELIVERY.md): it searches compatible
vectors against a versioned financial objective, verifies membership in the
completed run's evidence, and reranks original passages with a pinned local
cross-encoder before removing exact duplicate passages. Prediction metadata
retains the content-addressed ranking artifact or fallback. This changes
displayed evidence only; independent evaluation remains FEAT-042.

## Core Contracts

### Sentiment

```json
{
  "score": 0.0,
  "label": "NEGATIVE",
  "confidence": 0.0
}
```

- `score` is polarity: `0.0` strongly negative, `0.5` neutral, `1.0` strongly positive.
- Initial label mapping is `<0.4` negative, `0.4..0.6` neutral, `>0.6` positive.
- `confidence` is separate from polarity.

### Prediction evidence

```json
{
  "chunk_id": "chunk-id",
  "published_at": "2025-01-30",
  "sentiment": {"score": 0.72, "label": "POSITIVE", "confidence": 0.81},
  "importance_score": 0.91,
  "excerpt": "...",
  "context_id": null,
  "generated_context": null
}
```

Importance is general evidence value, not investor-specific relevance. Chunks
below `0.05` for three consecutive batch scores are softly excluded from
retrieval but never physically deleted.

### Investment Thesis

```json
{
  "thesis_id": "uuid",
  "user_id": "uuid",
  "companies": ["AAPL"],
  "risk_tolerance": "medium",
  "investment_horizon": "long_term",
  "investment_style": "passive",
  "description": "Optional explanatory text"
}
```

The description is explanatory only. Structured fields drive the deterministic
personalization algorithm.

### Prediction (selected response fields)

```json
{
  "company": "AAPL",
  "as_of": "2025-01-30",
  "lookback_days": 365,
  "forecast_horizon_days": 20,
  "base_sentiment": {"score": 0.72, "label": "POSITIVE", "confidence": 0.81},
  "personalized_sentiment": {"score": 0.68, "label": "POSITIVE", "confidence": 0.81},
  "confidence": 0.81,
  "reasoning": "...",
  "evidence": [
    {
      "chunk_id": "chunk-id",
      "published_at": "2025-01-29",
      "importance_score": 0.91,
      "excerpt": "..."
    }
  ],
  "run_id": "uuid"
}
```

## API Surface

The API uses account keys for Investment Thesis, prediction, and history
operations. The AWS deployment adds a separate service-level access boundary.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/user/account` | Create an investor account |
| POST | `/user/strategy` | Create an Investment Thesis for companies/groups |
| PUT | `/user/strategy/{thesis_id}` | Update an Investment Thesis |
| GET | `/user/strategy` | List a user's company/group theses |
| GET | `/user/strategy/{companyID}` | Get the thesis for a company |
| GET | `/companies/{companyID}/prediction` | Get personalized prediction and evidence |
| GET | `/user/history/{userID}` | Get stored prediction history |
| POST | `/companies/{companyID}` | Accept a development fixture for a company |
| POST | `/companies/{companyID}/ingest` | Prepare one company's cached documents and reuse compatible embeddings |
| POST | `/batch/run` | Trigger an experiment or refresh batch |
| GET | `/evaluation/reports/{report_id}` | Read a saved evaluation report |

LLM and storage operations are internal component interfaces, not public user
endpoints.

## Deployment And Observability

Docker Compose is the local integration boundary:

- Application service
- PostgreSQL
- Persistent Qdrant
- Prometheus
- Grafana

Batch stage timestamps and counts are recorded with the run. Prometheus and
Grafana are defined in Compose, but the application metrics adapter and the
recurring scheduler are placeholders at the cutoff. Current `main` adds
Prometheus HTTP metrics and a Grafana dashboard. The AWS override adds a Caddy
proxy and the deployment workflow uses GitHub Actions with AWS OIDC and Systems
Manager. API keys and other secrets must remain outside experiment artifacts
and version control.

## Implementation Status

- The legacy `poc/` is retained as a prototype. The thesis implementation uses
  reusable batch scores and deterministic personalization.
- The code includes switchable Ollama and Cyfronet scoring endpoints, PostgreSQL,
  Qdrant, and the same-origin browser workbench.
- Automatic overnight triggering, resumable scoring, and a complete held-out
  performance run are separate from the delivered baseline.
