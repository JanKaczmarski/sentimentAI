# SentimentAI Thesis Data Export (Read-Only)

- **Export timestamp (UTC):** `2026-12-15T07:52:05Z`
- **Source environment:** Production AWS EC2 deployment (`infra/deploy/`, `monitoring/`)
- **Deployed Git commit at extraction:** `e5240f89c45de7a159a2dd7f63a59e302d05d11b` (`main`, `Merge pull request #68 from JanKaczmarski/feat/grafana-observability`)
- **App Docker image digest:** `sha256:5d2932766341b2af1f81ad51fb8d5ef3fe996f2346fabeebe53d3180c70d177e` (created `2026-12-14T11:24:45Z`)
- **Monitoring images:** `prom/prometheus:v2.54.1` (retention `15d`, scrape interval `15s`), `grafana/grafana:11.2.0`
- **Access mode:** Strictly read-only (`BEGIN TRANSACTION READ ONLY` in PostgreSQL; HTTP `GET` against internal Prometheus API). No batch runs, no `GET /companies/{company}/prediction` calls, no credentials/API keys/emails/usernames/excerpts exported.

---

## Deployment Version Flag (`e5240f8` vs. Thesis Baseline `d996f7e`)

The thesis currently describes commit **`d996f7e`**, whereas the live host at extraction time runs **`e5240f8`** (newer):

| Dataset / File | Produced under commit | Flag vs. `d996f7e` |
|---|---|---|
| `batch_runs.csv`, `batch_stages.csv`, `chunk_scores.csv`, `snapshots.csv` | Scored on **2026-12-10 to 2026-12-11** (prior to PR #68, same pipeline/model/corpus as `d996f7e`) | **Matches `d996f7e` scoring & aggregation behavior** |
| `predictions.csv` | Saved predictions span **2026-12-10 to 2026-12-13**; rows after `2026-12-13T14:30Z` were recorded after PR #68 (`feat/grafana-observability`), which only added HTTP Prometheus middleware and did not alter scoring or personalization math (`aggregation-personalization-v1`) | **Flag: later rows recorded on `feat/grafana-observability` / `e5240f8`** (identical Stage 2 scores/labels for same `run_id` and thesis) |
| `http_metrics.csv`, `prometheus_raw/*` | Collected **2026-12-13T14:32:57Z to 2026-12-15T07:52:00Z** exclusively after PR #68 (`feat/grafana-observability` → merged in `e5240f8`) | **NEWER THAN `d996f7e`** — `sentiment_http_requests_total` and `sentiment_http_request_duration_seconds` did not exist at `d996f7e` |
| `evaluation_reports.json` | Empty (`0` rows) | Same across both commits |

---

## Inventory & Row Counts

| File | Rows / Size | Units & Scope | Notes |
|---|---:|---|---|
| `predictions.csv` | `106` | Scores in `[0, 1]`, confidence in `[0, 1]`, lookback/horizon in `days`, UTC timestamps | All saved predictions from `predictions` + `prediction_evidence` counts. Anonymized `profile_anon_id` (`sha256` prefix); no user emails/usernames/keys/free-text descriptions. |
| `snapshots.csv` | `24` | Scores/confidence in `[0, 1]`, `window_days` in `{30, 90, 365}` | Bonus read-only export of `company_sentiment_snapshots` (3 windows per completed batch run) to verify deterministic Stage 2 personalization formulas directly. |
| `chunk_scores.csv.gz` | `21,515` (`1.1 MB` gzip / `15 MB` raw) | `sentiment_score`, `importance_score`, `confidence` in `[0, 1]`, dates ISO-8601 | All scored chunks across all 8 scoring/batch runs (`0` excluded). Excerpt/prompt/raw-response text omitted. Includes precomputed `in_365d_window`, `in_90d_window`, `in_30d_window` flags. Readable directly via `pandas.read_csv("chunk_scores.csv.gz")` or `gunzip -k`. |
| `batch_runs.csv` | `10` | `duration_seconds` in `s`, timestamps in UTC | All rows from `experiment_runs` (`2` standalone `ingestion` runs + `8` full `batch` runs; `0` failed/incomplete runs in DB). Includes full model, embedding, chunking (`structure-native-v2`, `native`, `embedding_limit=512`, `scoring_limit=2000`), contextualization (`standard`), and corpus manifest (`thesis-v2-current-cache-sec-form-aware-v2`). |
| `batch_stages.csv` | `44` | `duration_seconds` in `s`, timestamps in UTC | Per-stage timestamps and durations (`ingestion`, `indexing`, `scoring`, `aggregation`) unpacked from `experiment_runs.configuration->'stages'`. |
| `http_metrics.csv.gz` | `173,146` (`820 KB` gzip / `30 MB` raw) | Counters (`count`), histogram sums (`seconds`), buckets (`le` in `seconds`), memory (`bytes`), CPU (`cpu-seconds`), step `15s` | Full Prometheus `query_range` history (`2026-12-13T14:32:57Z` to `2026-12-15T07:52:00Z`, 15s resolution) covering `sentiment_http_requests_total`, `sentiment_http_request_duration_seconds_{bucket,sum,count}`, `process_resident_memory_bytes`, and `process_cpu_seconds_total`. Readable directly via `pandas.read_csv("http_metrics.csv.gz")`. |
| `prometheus_raw/prometheus_history_raw.json.gz` | 6 queries (`910 KB` gzip / `17 MB` raw) | Raw Prometheus `/api/v1/query_range` JSON (`15s` step, queried in 12h chunks) | Exact unmodified Prometheus series payloads plus TSDB & runtime metadata (`gzip.open(...)`). |
| `prometheus_raw/prometheus_snapshot_current.json` | 6 queries | Raw Prometheus `/api/v1/query` instant snapshot | Explicitly labeled `export_type: "instant_snapshot"`. |
| `evaluation_reports.json` | `0` reports | JSON object with metadata | `evaluation_reports` table has `0` rows (`has_held_out_evaluation_reports: false`). |
| `QUERIES_AND_COMMANDS.md` | — | SQL, PromQL, and extraction commands | Exact redacted read-only queries used to produce every file. |

---

## Coverage, Missing Data, and Shared-Run Verification

### Available companies and `as_of` dates (`source_scope = "frozen"`)
- **`V` (Visa):** `2026-08-28` (60 docs, `8,270` chunks, `run_id = 0523a509-5618-450d-9df8-d24d8795fcce`) **and** `2022-02-15` (6 docs, `880` chunks, `run_id = f38eaea2-296f-4061-b4e1-4a46499e0f85`).
- **`META` (Meta Platforms):** `2026-08-28` (60 docs, `8,607` chunks, `run_id = 8db656f0-4824-4258-9aa3-9ed34c013a57`) **and** `2022-02-03` (5 docs, `507` chunks, `run_id = a04c3c53-8dd7-44db-9894-e80e9434bf1c`).
- **`DIS` (Disney):** `2022-02-15` only (6 docs, `1,164` chunks, `run_id = 8a4ec7e6-a1e9-4fe6-a705-8b96e3841e03`). *No `2026-08-28` run exists.*
- **`WHR` (Whirlpool):** `2022-02-15` (6 docs, `1,216` chunks, `run_id = 80070b21-a15a-4e3f-8193-0512e8809845`) and `2021-10-22` (1 doc, `69` chunks, `run_id = 73a90cf5-e258-48a4-bf74-8dd30f8f86a9`). *No `2026-08-28` run exists.*
- **`CRM` (Salesforce):** `2022-02-15` only (4 docs, `802` chunks, `run_id = 9b88e81c-b4e8-4b78-870c-29aa81981c20`). *No `2026-08-28` run exists.*
- **`T` (AT&T):** **Not present (`0` runs, `0` predictions, `0` chunk scores).** Omitted from batch runs due to the documented `CHUNKING_VARIANT=native` 512-token table-context limit in `README.md`.
- **Shared `run_id` across presets:** Confirmed in `predictions.csv` — for every `(company, as_of)` pair above, all `Conservative`, `Balanced`, and `Aggressive` predictions share the exact same full `run_id`.
- **Note on `Custom` rows in `predictions.csv`:** A few rows have `preset_name = Custom` (specifically `medium / long_term / passive`, the UI's initial form default before clicking a preset button). Filter `preset_name IN ('Conservative', 'Balanced', 'Aggressive')` when plotting the three thesis presets.
- **Deduplication in `predictions.csv`:** Multiple demo/verification accounts evaluated the same `(company, as_of, preset_name, run_id)` across sessions, yielding identical scores/labels with different `prediction_id` and `profile_anon_id`. Deduplicate by `(company, as_of, run_id, preset_name)` for summary tables/charts.

### Chunk distribution filter (important for reproducing exact evidence counts)
In `src/sentiment_system/application/use_cases/aggregate_snapshots.py`, snapshot aggregation applies:
```text
0 <= (as_of - published_at).days <= window_days
AND excluded == false
AND importance_score >= 0.05
AND (importance_score * recency * confidence) > 0
```
Applying `in_365d_window == true AND excluded == false AND importance_score >= 0.05` to `chunk_scores.csv` reproduces the exact 365-day evidence counts in `predictions.csv` and `snapshots.csv` (`V 2026-08-28`: `1,307` of `1,701` 365d chunks / `8,270` total; `META 2026-08-28`: `1,634` of `1,775` 365d chunks / `8,607` total; `DIS 2022-02-15`: `1,004` of `1,164`; `WHR 2022-02-15`: `931` of `1,216`; `CRM 2022-02-15`: `713` of `802`).

---

## Reproducibility of Existing Thesis Charts (`06`, `07`, `08`)

| Figure | Can be rebuilt strictly from exported data? | Exact source & caveats |
|---|---|---|
| **`06_chart_strategy_comparison`** (Base vs. Conservative / Balanced / Aggressive across 5 companies) | **YES (100% exact)** | Rebuild from `predictions.csv` (filter `preset_name IN ('Conservative','Balanced','Aggressive')` on `(V, 2026-08-28)`, `(META, 2026-08-28)`, `(CRM, 2022-02-15)`, `(WHR, 2022-02-15)`, `(DIS, 2022-02-15)` and deduplicate by `(company, as_of, run_id, preset_name)`). Note: only `V` and `META` are `2026-08-28`; `CRM`, `WHR`, `DIS` are `2022-02-15`. |
| **`07_chart_distribution_and_latency` — Panel (a)** (Chunk sentiment breakdown in 365d window) | **YES (100% exact)** | Rebuild from `chunk_scores.csv` using `in_365d_window == true`, `excluded == false`, `importance_score >= 0.05` (gives exact `n = 1,307 / 1,634 / 1,004 / 931 / 713`). Can also report total scored chunks per run (`8,270 / 8,607 / 1,164 / 1,216 / 802`) without the importance filter. |
| **`07_chart_distribution_and_latency` — Panel (b) Stage 1 bars** (Offline LLM batch duration) | **YES (exact from Postgres)** | Rebuild from `batch_runs.csv` (`duration_seconds` = `completed_at_utc - started_at_utc`, plus per-stage breakdown in `batch_stages.csv`). Note: the original chart plotted client-side HTTP wall time from `overnight.log` (`14,888.1s` vs. DB `14,869.362s` for `META 2026-08-28` — ~19s HTTP/serialization overhead). |
| **`07_chart_distribution_and_latency` — Panel (b) Stage 2 bars** (Original per-company client-side HTTPS timings) | **NO (original ad-hoc client timings not persisted)** | The original `2.58s–3.71s` per-company Stage 2 bars were measured client-side over public HTTPS by `generate_thesis_charts.py` before Prometheus HTTP metrics were deployed and were not stored in DB or Prometheus. **Replacement:** Use the server-side Prometheus latency histograms in `http_metrics.csv` (`GET /companies/{company}/prediction`, Dec 13 session `2026-12-13T14:36:27Z..15:16:57Z`, `n=24` requests: `mean=2.515s`, `p50=2.286s`, `p95=4.700s`, **aggregated across companies**, NOT per-ticker). Flag that these server-side metrics come from deployment `feat/grafana-observability` / `e5240f8` (newer than `d996f7e`). |
| **`08_grafana_observability`** (Grafana production dashboard) | **YES (100% exact)** | Rebuild from `http_metrics.csv` / `prometheus_raw/prometheus_history_raw.json` in window `2026-12-13T14:32:57Z..2026-12-13T15:17:00Z` (`step=15s`). Remember: Prometheus counters reset when the `app` container restarted on `2026-12-13T15:12Z` (EC2 downgrade `t3.medium → t3.micro`) and `2026-12-14T11:24Z` (PR #68 deploy). Use `rate()`/`increase()` or slice to the single monotonic session `2026-12-13T14:36:27Z..2026-12-13T15:11:57Z` (`n=24` prediction calls: `20` HTTP 200 + `4` HTTP 404). |
| **Market evaluation charts** | **NO (`0` reports)** | `evaluation_reports.json` contains `0` saved reports. No market-return performance results exist in the deployment database. |
