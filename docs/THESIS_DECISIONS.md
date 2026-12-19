# Thesis Research Decisions

Working decisions agreed during the research-definition discussion. This is a
living scope document for the thesis-focused rebuild, not a production
specification.

## Research Model

- Use a two-stage pipeline:
  1. Calculate reusable, investor-independent sentiment and importance at chunk level.
  2. Aggregate it and apply the investor's Investment Thesis with deterministic rules.
- Represent sentiment with both:
  - a polarity score from `0.0` (strongly negative) to `1.0` (strongly positive), with `0.5` neutral;
  - a derived `NEGATIVE`, `NEUTRAL`, or `POSITIVE` label.
- Use initial label thresholds: `< 0.4` negative, `0.4..0.6` neutral, `> 0.6` positive.
- Store model confidence separately from polarity.
- Calculate sentiment at `chunk -> document -> company/time-window` granularity.
- Aggregate scores with an importance- and recency-weighted mean.
- Use company sentiment lookback windows of 30, 90, and 365 days.
- Use `aggregation-personalization-v1` from
  `decisions/0005-aggregation-and-personalization-rules.md` as the initial
  deterministic rule version.

## Investment Thesis

- Store an Investment Thesis per company or company group.
- Use structured fields for the deterministic algorithm: risk tolerance, investment horizon, investment style, and company/group assignment.
- Keep optional free-text thesis descriptions for explanation and documentation only; do not interpret them automatically in the core algorithm.
- Use an explicit rule-based personalization algorithm:
  - investment horizon selects relevant sentiment windows;
  - risk tolerance changes decision thresholds;
  - investment style changes short- versus long-term weighting.
- Define rules before evaluation and run sensitivity analysis rather than tuning them against final results.

## Data Scope

- Use five years of historical source data and a two-year held-out evaluation period.
- The operational ingestion universe is the author-approved registry specified
  in `FEATURES.yaml` under `FEAT-018`.
- The current thesis evaluation universe is `META`, `CRM`, `V`, `DIS`, `WHR`,
  and `T`, replacing the original sample under
  `decisions/0014-transcript-research-universe-and-historical-cache.md`.
  Broader ingestion records are excluded from evaluation unless a new decision
  and manifest expand the sample.
- Text sources:
  - SEC EDGAR `10-K`, `10-Q`, and relevant `8-K` filings;
  - official company investor-relations earnings releases and full earnings-call
    transcripts, retained as distinct document types.
- The historical acquisition cache covers each company's full available IR span;
  it is a superset from which the five-year research corpus is selected.
- Decision `0015-corpus-contract-corrections.md` freezes 363 current-cache source
  records for 2021-08-27–2026-08-27; development ends 2024-08-27 and the first
  held-out publication is 2024-08-28. Sector assignments use actual downloaded
  profiles with a separate assistant review and explicit vocabulary normalization.
  Operational ingestion retains AMAT and out-of-window cached documents;
   evaluation reads only the immutable research-manifest scope.
- Decision `0017-operational-history-and-source-derivations.md` makes SEC history
  manifests part of normal operational ingestion and preserves original PDF byte
  hashes independently of extracted text. Stable source revisions, immutable
  cleaning/chunking derivations and separate manifest memberships support
  populated-database upgrades without changing historical evidence.
- Use cached, provenance-recorded historical prices for market evaluation, not as LLM text context. Provider-specific acquisition may change without changing the provider-neutral CSV reader.
- Decision `0018-frozen-market-snapshot-and-evaluation-coverage.md` freezes the
  eleven-symbol Nasdaq snapshot `nasdaq_2026_10_18_research_v2`, original JSON
  responses and provider-reported `Close` CSVs through 2026-10-16, linked to the
  unchanged corrected corpus by `thesis-v2-current-cache-sec-form-aware-v2-market-v1`.
- Do not ingest investor-relations email. The development fixture endpoint
  accepts synthetic company communication payloads; the research corpus uses
  public SEC and investor-relations documents.
- Keep raw and cleaned document representations and compare them experimentally.
- Cleaning should remove clearly irrelevant boilerplate, navigation text, duplicated legal language, and formatting noise without discarding the raw source.

## RAG And Scoring

- Assign each chunk both polarity and a general importance/relevance score from `0.0` to `1.0`.
- Generate importance with the LLM during the corpus batch; embeddings may narrow candidates but are not the authoritative importance value.
- Exclude chunks below `0.05` after three consecutive low-importance batch scores.
- Use soft exclusion rather than physical deletion so historical evidence remains auditable.
- Order scoring executions by start time and use only completed prior runs for
  the exclusion streak. The latest relevant run must be completed and have the
  exact-date snapshots required by the thesis; otherwise prediction generation
  is unavailable, with no older-run fallback. See
  `decisions/0019-run-chronology-and-prediction-availability.md`.
- Preserve the current three-sentence/plain baseline and compare it with a
  structure-aware chunking variant selected through cached-document experiments
  and agent-inspected source/output review (FEAT-040/041).
- Contextual RAG now means generating a short **chunk-specific description**,
  storing it separately from the original passage, and using description plus
  passage for contextual embeddings and scoring. This replaces the earlier
  shared-document-summary proposal in FEAT-031.
- Ground context only in the same source document and verified metadata; retain
  selected source spans, generated outputs and cache/encoding identities.
- Enforce a 15,000-token complete input ceiling and actual provider/tokenizer
  limits for LLM requests, plus the embedding model's own input limit. Record
  bounded input selection, omissions and truncation explicitly.
- Retrieve and cross-encoder-rerank **displayed evidence** against a versioned
  investor-independent financial objective (FEAT-033). Retrieval relevance does
  not replace LLM importance or select the scoring/aggregation subset.
  At the 2026-12-13 thesis cutoff (`d996f7e`), the prediction path orders
  evidence by importance, publication date, and chunk identifier. The
  cross-encoder path is outside that baseline.
- Evaluate chunking, contextualization and reranking separately on source-linked
  development queries with an independent confirmation set (FEAT-042). The
  method/library/model choices and review protocol are specified in
  [decision 0021](../decisions/0021-structure-aware-contextual-retrieval.md).

## Evaluation

- Use a separate batch to prepare the scores, with overnight scheduling as the
  intended cadence. At the thesis cutoff, the manual trigger is implemented and
  the scheduler is a placeholder.
- For predictions, use sources published strictly before `as_of` and align
  evaluation to the first trading day strictly after that date. Coverage
  records use publication dates as reference dates without sampling predictions.
- Evaluate multiple forward horizons: 1, 5, 20, 60, and optionally 252 trading days.
- Measure market usefulness with forward excess return against a sector benchmark, using the S&P 500 as fallback.
- Report sensitivity against the S&P 500 benchmark.
- Use rank/Spearman correlation as the primary market metric and directional hit rate as a secondary metric.
- Use the reproducible corpus, split, benchmark, and runtime contracts in
  `decisions/0006-reproducible-research-and-runtime-contract.md`.
- The frozen bundle retains all 1,815 source/horizon availability entries,
  including 735 held-out entries. There are 15 unavailable 60-day and 72
  unavailable 252-day outcomes, all retained with explicit reasons. Coverage
  is not a prediction-sampling schedule or a thesis performance result. Missing
  future prices never change the source cutoff or split. Exact per-company
  boundaries and benchmark routing are in the versioned manifest/coverage files.
- Use the existing deterministic keyword heuristic as the text baseline.
- Use a no-signal/market benchmark for return evaluation.
- Use a small manual review as a secondary sanity check, not as unquestionable financial ground truth.
- Do not use an LLM judge as the sole ground truth.

## Runtime And Architecture

- Keep orchestration, ingestion, chunk processing, scoring, personalization,
  and evaluation behind application and adapter boundaries.
- Use the configured Ollama or Cyfronet OpenAI-compatible endpoint for real
  scoring; deterministic scoring is for development. The Groq adapter is a
  placeholder at the thesis cutoff.
- Require real local semantic embeddings for thesis results; mock hash embeddings are development-only.
- Persist full audit artifacts: source dates and IDs, chunk scores, model/provider configuration, prompts, raw LLM responses, parsed results, strategy parameters, and run IDs. Never store secrets.
- Rebuild the core draft API endpoints for accounts, company/group Investment Thesis CRUD, predictions, prediction history, and fixture-based company communication ingestion.
- Prediction responses should expose base and personalized scores/labels, dates and horizons, confidence, explanation, source excerpts/IDs, importance scores, and run metadata.
- The same-origin browser workbench covers thesis editing, loading a prepared
  result, inspecting evidence, and manually starting the batch.
- Account keys scope protected account operations. A separate administrator
  role and production identity management are outside the thesis scope.
- Compose defines the application, Qdrant, PostgreSQL, Prometheus, and Grafana.
  Persisted stage counts and timestamps provide batch audit evidence at the
  cutoff; application metrics remain separate work.

## Open Decisions

- Evaluation run sampling, model configuration, and reporting protocol for the
  held-out comparison.
