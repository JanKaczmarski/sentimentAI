# Redacted Read-Only Queries & Commands Used for Export

All commands below were executed strictly read-only on `2026-12-15T07:52Z` against the deployed AWS EC2 stack (`<EC2_HOST>` redacted; no credentials, API keys, or PII exported).

## 1. Deployment Metadata Inspection (Read-Only)

```bash
ssh ubuntu@<EC2_HOST> '
  cd /opt/sentiment-system
  git rev-parse HEAD
  git branch --show-current
  docker inspect --format "app_image={{.Image}} created={{.Created}}" sentiment-system-app-1
  docker inspect --format "prom_image={{.Config.Image}}" sentiment-system-prometheus-1
  docker inspect --format "grafana_image={{.Config.Image}}" sentiment-system-grafana-1
'
```

## 2. PostgreSQL Read-Only Queries

All PostgreSQL queries ran inside a single `BEGIN TRANSACTION READ ONLY; ... COMMIT;` block via `psycopg` inside `sentiment-system-app-1` using `DATABASE_URL` (no writes, no `user_accounts` access, no excerpt/prompt/raw-response columns exported).

### 2.1 `batch_runs.csv` and `batch_stages.csv`

```sql
BEGIN TRANSACTION READ ONLY;

SELECT
    r.run_id,
    r.run_type,
    r.status,
    r.started_at,
    r.completed_at,
    r.configuration,
    p.input_source,
    p.input_version,
    p.model_provider,
    p.model_name
FROM experiment_runs r
LEFT JOIN experiment_provenance p ON p.run_id = r.run_id
ORDER BY r.started_at ASC, r.run_id ASC;
```

Unpacked fields:
- `configuration->'stages'` → `batch_stages.csv` (1 row per stage)
- `configuration->'embedding'` → `embedding_backend`, `embedding_model`, `embedding_dimensions`
- `configuration->'chunking'` → `chunking_variant`, `chunking_policy_version`, `chunking_embedding_limit`, `chunking_scoring_limit`, `chunking_threshold`, `chunking_minimum_semantic_tokens`, tokenizer SHA-256 digests
- `configuration->'contextualization'` → `rag_variant` (`standard`), `context_enabled` (`false`)

### 2.2 `predictions.csv`

```sql
SELECT
    p.prediction_id,
    p.company,
    p.as_of,
    p.lookback_days,
    p.forecast_horizon_days,
    p.user_id,
    p.base_score,
    p.base_label,
    p.base_confidence,
    p.personalized_score,
    p.personalized_label,
    p.personalized_confidence,
    p.confidence,
    p.reasoning,
    p.run_id,
    p.rule_version,
    p.run_metadata,
    p.thesis_parameters,
    p.created_at,
    COALESCE(ev.evidence_count, 0) AS evidence_count
FROM predictions p
LEFT JOIN (
    SELECT prediction_id, COUNT(*) AS evidence_count
    FROM prediction_evidence
    GROUP BY prediction_id
) ev ON ev.prediction_id = p.prediction_id
ORDER BY
    CASE WHEN p.as_of = DATE '2026-08-28' THEN 0 ELSE 1 END,
    p.company ASC,
    p.as_of DESC,
    p.created_at ASC;
```

Post-processing redaction:
- `user_id` and `thesis_parameters->>'thesis_id'` were never written raw; they were hashed into `profile_anon_id = 'profile_' || sha256(seed)[:12]`.
- `thesis_parameters->>'description'` was excluded.
- `preset_name` was derived deterministically from `(risk_tolerance, investment_horizon, investment_style)`:
  - `('low', 'long_term', 'passive')` → `Conservative`
  - `('medium', 'long_term', 'active')` → `Balanced`
  - `('high', 'short_term', 'active')` → `Aggressive`
  - otherwise → `Custom`

### 2.3 `snapshots.csv`

```sql
SELECT
    s.company,
    s.as_of,
    s.window_days,
    s.sentiment_score,
    s.sentiment_label,
    s.confidence,
    s.run_id,
    s.rule_version,
    s.created_at,
    COALESCE(ev.evidence_count, 0) AS evidence_count
FROM company_sentiment_snapshots s
LEFT JOIN (
    SELECT company, as_of, window_days, run_id, COUNT(*) AS evidence_count
    FROM company_sentiment_snapshot_evidence
    GROUP BY company, as_of, window_days, run_id
) ev
  ON ev.company = s.company
 AND ev.as_of = s.as_of
 AND ev.window_days = s.window_days
 AND ev.run_id = s.run_id
ORDER BY s.company ASC, s.as_of DESC, s.run_id ASC, s.window_days ASC;
```

### 2.4 `chunk_scores.csv`

```sql
SELECT
    cs.run_id,
    sd.company,
    sd.document_id,
    cs.chunk_id,
    c.ordinal,
    sd.source,
    sd.document_type,
    sd.published_at,
    sd.manifest_version,
    cs.sentiment_score,
    cs.sentiment_label,
    cs.importance_score,
    cs.confidence,
    cs.excluded,
    cs.created_at
FROM chunk_scores cs
JOIN chunks c ON c.chunk_id = cs.chunk_id
JOIN source_documents sd ON sd.document_id = c.document_id
ORDER BY cs.run_id ASC, sd.published_at ASC, sd.document_id ASC, c.ordinal ASC;
```

### 2.5 `evaluation_reports.json`

```sql
SELECT
    report_id,
    created_at,
    corpus_manifest_version,
    market_snapshot_version,
    observations,
    exclusions,
    metrics
FROM evaluation_reports
ORDER BY created_at ASC, report_id ASC;
```

## 3. Prometheus Read-Only HTTP API Queries

Executed internally over Docker network against `http://prometheus:9090`:

- Metadata:
  - `GET /api/v1/status/tsdb`
  - `GET /api/v1/status/runtimeinfo`
- Earliest available HTTP metric timestamp:
  - `GET /api/v1/query?query=min(min_over_time(timestamp(sentiment_http_requests_total)[15d:]))`
- Full range history (`GET /api/v1/query_range`, `step=15s`, queried in 12-hour windows from `2026-12-13T14:32:57Z` to `2026-12-15T07:52:00Z`) and current instant snapshot (`GET /api/v1/query`) for:
  1. `sentiment_http_requests_total`
  2. `sentiment_http_request_duration_seconds_bucket`
  3. `sentiment_http_request_duration_seconds_sum`
  4. `sentiment_http_request_duration_seconds_count`
  5. `process_resident_memory_bytes{job="sentiment-system"}`
  6. `process_cpu_seconds_total{job="sentiment-system"}`
