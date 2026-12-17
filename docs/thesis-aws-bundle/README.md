# SentimentAI AWS Thesis Screenshot & Verification Bundle

Publication-ready screenshots (`@2x` high-DPI PNGs, cropped for A4 legibility without browser chrome or account/key suffixes) and matching sanitized API/metadata records captured from the live AWS deployment of **SentimentAI** (`sentimentAI`).

---

## 1. Confirmed Deployment Version & Comparison Against Thesis Baseline (`d996f7e`)

Verified via read-only inspection of the live AWS host immediately prior to capture (deployment was not modified):

| Property | Confirmed Value |
|---|---|
| **Deployed Git Commit** | `e5240f89c45de7a159a2dd7f63a59e302d05d11b` (`e5240f8`, `Merge pull request #68 from JanKaczmarski/feat/grafana-observability`) |
| **Thesis Baseline Commit** | `d996f7e` (older than live deployment) |
| **App Container Image ID** | `sha256:5d2932766341b2af1f81ad51fb8d5ef3fe996f2346fabeebe53d3180c70d177e` (created `2026-12-14T11:24:45Z`) |
| **Observability Images** | `prom/prometheus:v2.54.1`, `grafana/grafana:11.2.0` |
| **Runtime Configuration** | `APP_ENV=research`, `LLM_BACKEND=cyfronet`, `CYFRONET_LLM_MODEL=google/gemma-4-31B`, `EMBEDDING_BACKEND=local`, `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`, `CHUNKING_VARIANT=native`, `RAG_VARIANT=standard`, `CONTEXT_ENABLED=false` |
| **Evidence Ranking Flags** | `EVIDENCE_RANKING=enabled`, `EVIDENCE_RERANKER_PATH=""`, `EVIDENCE_CANDIDATE_LIMIT=64`, `EVIDENCE_DISPLAY_LIMIT=10` |
| **Batch Runs Used** | Existing completed frozen-corpus runs only (`V`: `0523a509-5618-450d-9df8-d24d8795fcce`, `META`: `8db656f0-4824-4258-9aa3-9ed34c013a57`, both scored on `2026-12-11` UTC). **No new batch was executed.** |
| **`sentimentAI-thesis` Repo** | Not present on the capture machine; suggested placements in §3 and §5 follow the chapter structure described in the request. |

### Features Newer Than `d996f7e` (Flagged Explicitly)

1. **Evidence Retrieval & Reranking (`FEAT-033`, PR #69 / #70, commit `250b869`):** Included in `e5240f8` with `EVIDENCE_RANKING=enabled` by default. Because `EVIDENCE_RERANKER_PATH` is unset (`""`) on the deployed host, `RankPredictionEvidence` executes its lineage and chunk-integrity checks plus vector lookup and then cleanly falls back with `run_metadata.evidence_ranking.fallback_reason = "reranker_failure"`, preserving the original importance/recency ordering (`1,307` Visa / `1,634` Meta excerpts). **Latency impact:** On the Free Tier `t3.micro` instance, this unbatched per-chunk verification loop (plus cold loading of `BAAI/bge-small-en-v1.5`) explains why the UI latency pill displays `98,636 ms`–`131,519 ms` even though zero LLM calls occur.
2. **Prometheus & Grafana Monitoring (PR #68, commit `e5240f8`):** Added `/metrics`, HTTP request counters/histograms (`sentiment_http_requests_total`, `sentiment_http_request_duration_seconds`), `/grafana/` reverse proxy, and the topbar `Metrics` link. Captured separately in `screenshots/08-grafana-observability.png`.

---

## 2. Methodological Notes & Terminology Guardrails

- **`as_of` is a source cutoff, not an execution date:** `as_of=2026-08-28` enforces `published_at < 2026-08-28`. The underlying Stage 1 batches ran on `2026-12-11` UTC (`data/batch-runs-excerpt.json`), and these screenshots were captured on `2026-12-17` UTC.
- **Display rounding vs. full precision:** The UI rounds scores to 2 decimal places (`0.62`, `0.40`). Two displayed `0.62` values differ before rounding (e.g., `0.62205` base vs. `0.62247` Balanced personalized in `01`; `0.62205` base vs. `0.62163` passive personalized in `02a`/`02b`). Full floating-point values from the intercepted API JSONs are recorded in `data/observations.csv` and `data/*.json` / `data/*.json.gz` (the four full 1,307–1,634-excerpt prediction responses are gzip-compressed as `.json.gz` for Git hygiene; decompress with `gunzip -k` or read directly via Python `gzip.open`).
- **`Relevance` is importance, not probability:** In `Key Excerpts`, `Relevance` (`92%`, `100%`) renders `importance_score * 100`, an LLM-assigned materiality weight rather than a statistical probability.
- **`0 AI calls` and single-request timings:** `0 AI calls` is a UI label confirming that Stage 2 personalization invokes no Stage 1 LLM calls. Single `ms` values shown in the ribbon are point observations under live `t3.micro` + `FEAT-033` fallback conditions, not formal latency benchmarks.
- **Source text vs. `AI Context`:** Because `CONTEXT_ENABLED=false` (`RAG_VARIANT=standard`), `generated_context` is empty (`""`) on all captured chunks; every excerpt displayed in `Key Excerpts` is raw source-document text without an LLM-generated contextual summary block.
- **No market-return claims:** These demonstrations verify end-to-end architecture, deterministic personalization, provenance, and source traceability; they make no claim regarding stock-price forecasting performance.
- **Sanitization:** Browser chrome and the UI topbar (including the account pill and key suffix) are excluded from all screenshots. All data files exclude API keys, cookies, emails, usernames, auth headers, private IP addresses, HAR logs, and full request URLs.

---

## 3. Inventory of Screenshots

### `screenshots/01-visa-workbench.png`
- **Suggested English Caption:** *SentimentAI browser workbench displaying the saved Visa (`V`) Frozen Research analysis (`as_of = 2026-08-28`, `Balanced` investor profile). The upper control bar configures ticker, point-in-time cutoff, and dataset scope; the provenance ribbon identifies the scoring model (`google/gemma-4-31B`) and Stage 1 run (`#0523a509`); the two stage cards compare investor-independent base sentiment (`0.62205`, Positive) against deterministic Stage 2 personalization (`0.62247`, Positive).*
- **What Is Visible & What It Demonstrates:** Shows the full top-of-workbench flow for Visa (`V`) under `Frozen Research` and `as_of=2026-08-28`: company selector, date/dataset controls, provenance bar (`V`, `Before 2026-08-28`, `Frozen Research`, `google/gemma-4-31B`, `#0523a509`, `98636 ms · 0 AI calls`), symmetric Stage 1 (`0.62 POSITIVE`, `96%` confidence, `365d` window, `1,307` excerpts) and Stage 2 (`0.62 POSITIVE`, `Risk: Moderate / Horizon: Long-term / Style: Active`) cards, and the `Investor Profile` panel with the `Balanced` preset active. Demonstrates clean architectural separation between cached Stage 1 sentiment aggregation and deterministic Stage 2 profile evaluation. Note that the two displayed `0.62` values differ before rounding (`0.62205` base vs. `0.62247` personalized).
- **Suggested Placement:** Chapter 3 (`§3`, *Browser Workbench and Deployment*).
- **Reproduction Steps:** Sign into `/ui/` on a fresh demo account with an initial `Balanced` (`medium / long_term / active`) profile covering `V`; click ticker pill `V` (defaults to `2026-08-28` and `Frozen Research`), wait for `GET /companies/V/prediction` to render, and capture `.toolbar-panel` through `.thesis-panel` at `1360×940 @2x` (excluding `.topbar`).
- **Capture Timestamp (UTC):** `2026-12-17T11:59:04Z`
- **Deployment Version:** `e5240f8` (newer than `d996f7e`; `FEAT-033` active with `fallback_reason = "reranker_failure"`, preserving original `1,307`-excerpt ordering).
- **Linked Data Files:** `data/01-visa-balanced-prediction.json.gz` (`prediction_id = 86b088ef76b797f273db5c9fa400c54b1fda247804bdecfbbddb04645e83a68c`, `run_id = 0523a509-5618-450d-9df8-d24d8795fcce`), `data/observations.csv`, `data/batch-runs-excerpt.json`.
- **Difference vs. Archive (`docs/thesis-figures/01_ui_visa_balanced.png`):** Topbar (including account pill and `Metrics` link) is cropped out for cleanliness and privacy; displayed ribbon latency reflects post-`FEAT-033` `t3.micro` verification overhead (`98636 ms`) rather than pre-`FEAT-033` `t3.medium` latency, while scores, labels, confidence, and excerpt count (`1,307`) are identical.

---

### `screenshots/01b-visa-financial-table.png`
- **Suggested English Caption:** *Top-ranked Visa (`V`) source excerpt (`#1`, published `2026-04-29`, polarity `0.80` Positive, importance weight `100%`) from Form 10-Q (`0001403161-26-000079`) rendered in the `Key Excerpts` panel, preserving reporting periods (`Three Months Ended March 31` and `Six Months Ended March 31`, `2026` vs. `2025`) and monetary units (`in millions, except per share data`).*
- **What Is Visible & What It Demonstrates:** Displays the `#1` ranked evidence card under the `All` filter for Visa's `2026-08-28` `365d` snapshot (`run_id = 0523a509-5618-450d-9df8-d24d8795fcce`). The excerpt reproduces Visa's condensed consolidated statement of operations (`Net revenue $11,230 $9,594 $22,131 $19,104`, operating expenses, operating income, net income `$6,021` vs. `$4,577`, and basic/diluted EPS) with explicit reporting periods and units (`in millions, except per share data`). Because the extracted chunk stores space-separated rather than tab-separated lines, the UI renders it as structured multiline text rather than an HTML `<table>`; `AI Context` is absent (`generated_context = ""`).
- **Suggested Placement:** Chapter 3 (`§3`, *Browser Workbench and Deployment*) or Chapter 5 (`§5`, evidence inspection).
- **Reproduction Steps:** From the loaded Visa (`V`, `2026-08-28`, `Frozen Research`, `365d` window) view with filter `All`, capture `#evidence-section .section-head` and excerpt card `#1` at `1360×940 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T12:04:41Z`
- **Deployment Version:** `e5240f8` (`FEAT-033` `fallback_reason = "reranker_failure"`, preserving original importance/recency rank `#1`).
- **Linked Data Files:** `data/01b-visa-table-excerpt.json` (`chunk_id = derived:V:sec:0001403161-26-000079:...:reviewed:a1ab777dd92ae28a91ed7d589a017b24e384d8bf6f1d1566fd84468a6d25075b`), `data/01-visa-balanced-prediction.json.gz`.

---

### `screenshots/02a-visa-risk-low.png` and `screenshots/02b-visa-risk-medium.png`
- **Suggested English Caption (Pair):** *Controlled risk-tolerance comparison for Visa (`V`, `Frozen Research`, `as_of = 2026-08-28`, `forecast_horizon_days = 20`, shared Stage 1 run `#0523a509`) holding `investment_horizon = long_term` and `investment_style = passive` constant while changing only `risk_tolerance` from `low` (a) to `medium` / `Moderate` (b). Both configurations yield the exact same Stage 1 base score (`0.62205`, Positive) and exact same Stage 2 personalized score (`0.62163`), yet deterministic threshold mapping shifts the personalized label from `NEUTRAL` (`POSITIVE → NEUTRAL`) under low risk tolerance to `POSITIVE` under moderate risk tolerance.*
- **What Is Visible & What It Demonstrates:** Both images share pixel-identical framing (`2128 × 1362 px` at `2×` scale, CSS clip `x=148, y=54, w=1064, h=681`), identical company (`V`), `as_of` (`2026-08-28`), `Frozen Research`, full `run_id` (`0523a509-5618-450d-9df8-d24d8795fcce`), `lookback_days = 365`, `forecast_horizon_days = 20`, `investment_horizon = long_term`, and `investment_style = passive` (note that in `02b`, no preset pill is highlighted because the `Balanced` preset uses `active` style). Changing **only** `Risk` from `Low` (`low`) to `Moderate` (`medium`) keeps the exact personalized numerical score unchanged (`0.6216299999999999`, displayed `0.62`) while flipping the personalized verdict from `● NEUTRAL` (`POSITIVE → NEUTRAL` badge in `02a`) to `▲ POSITIVE` (`02b`). This exactly reproduces the Chapter 5 controlled-risk threshold example (`0.6216`, `Neutral → Positive`) on live AWS data without conflating risk with investment style.
- **Suggested Placement:** Chapter 5 (`§5`, controlled risk-tolerance comparison).
- **Reproduction Steps:** On a dedicated demo account with a `low / long_term / passive` profile on `V` (`2026-08-28`, `Frozen Research`), load the view and intercept `GET /companies/V/prediction` to capture `02a-visa-risk-low.png`. Next, change **only** `#risk-tolerance` from `low` to `medium`, click `Apply` (saves via `PUT /user/strategy/{id}` and triggers a single `GET /companies/V/prediction`), intercept that same response, and capture `02b-visa-risk-medium.png` using the exact same clip rectangle.
- **Capture Timestamps (UTC):** `02a`: `2026-12-17T12:04:40Z`; `02b`: `2026-12-17T12:06:51Z`.
- **Deployment Version:** `e5240f8` (Stage 2 personalization math `aggregation-personalization-v1` is unchanged from `d996f7e`; `FEAT-033` fallback recorded in `run_metadata.evidence_ranking`).
- **Linked Data Files:**
  - `02a`: `data/02a-visa-risk-low-prediction.json.gz` (`prediction_id = a02488fd621a0c58794e15dd72e6f34d7a03c24ef542d350a41f2a9e27b44cad`, `run_id = 0523a509-5618-450d-9df8-d24d8795fcce`)
  - `02b`: `data/02b-visa-risk-medium-prediction.json.gz` (`prediction_id = ea74629a740c2fba33633faeea2774778d8853006780946052b38eb9a9472fae`, `run_id = 0523a509-5618-450d-9df8-d24d8795fcce`)
  - Both summarized in `data/observations.csv`.
- **Difference vs. Archive:** Previously archived `docs/thesis-figures/` only showed the three presets (`Conservative`, `Balanced`, `Aggressive`), where `Conservative` vs. `Balanced` changed both risk and style (`passive` → `active`). This pair isolates `risk_tolerance` strictly.

---

### `screenshots/03-meta-negative-evidence.png`
- **Suggested English Caption:** *Meta Platforms (`META`, `Frozen Research`, `as_of = 2026-08-28`, `Balanced` profile, run `#8db656f0`) showing a negative overall verdict (`0.39715` base, `0.39581` personalized, `95%` confidence across `1,634` excerpts) paired with the `Key Excerpts` panel filtered to `Negative`. The top-ranked negative card (`#1`, `2026-07-30`, polarity `0.05` Negative, importance `92%`) quotes the Form 10-Q litigation disclosure describing the `$375 million` New Mexico jury verdict.*
- **What Is Visible & What It Demonstrates:** Shows the Meta provenance bar (`META`, `Before 2026-08-28`, `Frozen Research`, `google/gemma-4-31B`, `#8db656f0`), both negative sentiment cards (`0.40 ▼ NEGATIVE`), the `Balanced` profile controls, and the `Key Excerpts` panel with the `Negative` filter active (`635` negative excerpts out of `1,634` total). Card `#1` surfaces the verbatim Q2 2026 Form 10-Q disclosure of the March 24, 2026 New Mexico jury verdict ordering a `$375 million` civil penalty and the Attorney General's subsequent `$953 million` abatement-cost request (`sentiment = 0.05 NEGATIVE`, `confidence = 0.98`, `importance = 0.92`, `generated_context = ""` — pure source text with no `AI Context` banner).
- **Suggested Placement:** Chapter 5 (`§5`, trace from negative Meta verdict to primary SEC disclosure).
- **Reproduction Steps:** Sign into `/ui/` with the `Balanced` profile on default `META` (`2026-08-28`, `Frozen Research`), wait for the initial `GET /companies/META/prediction` response, click the client-side `Negative` filter pill in `Key Excerpts`, and capture `#prediction-card` through excerpt card `#1` at `1360×940 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T11:57:23Z`
- **Deployment Version:** `e5240f8` (`FEAT-033` `fallback_reason = "reranker_failure"`, preserving original importance/recency rank `#1`).
- **Linked Data Files:** `data/03-meta-balanced-prediction.json.gz` (`prediction_id = 9126ba5d455d48c6291d796c55706fab0b50a0ebc3ca330f31b4d25953753d95`, `run_id = 8db656f0-4824-4258-9aa3-9ed34c013a57`), `data/04-meta-sec-source-verification.json`, `data/observations.csv`.

---

### `screenshots/04-meta-sec-source.png`
- **Suggested English Caption:** *Direct source verification in Meta Platforms' public SEC Form 10-Q for the quarterly period ended June 30, 2026 (accession `0001628280-26-050705`, Part II, Item 1 — Legal Proceedings, p. 54; identical text also appears in Part I, Note 9, p. 24). The highlighted passage matches verbatim the `#1` negative excerpt surfaced in SentimentAI (`03-meta-negative-evidence.png`), confirming exact grounding without hallucination.*
- **What Is Visible & What It Demonstrates:** Displays the official public SEC EDGAR HTML rendering (`https://www.sec.gov/Archives/edgar/data/1326801/000162828026050705/meta-20260630.htm`, page 54, `Part II — Other Information, Item 1. Legal Proceedings`) with a subtle inline yellow highlight (`#FEF08A`, zero layout alteration) marking the exact verbatim substring surfaced by SentimentAI: *"The next two user bellwether trials are scheduled to begin on October 28, 2026. ... provide our services in New Mexico."* Verifies end-to-end provenance from UI evidence card back to the primary regulatory filing (`accession = 0001628280-26-050705`, EDGAR file timestamp `2026-07-29 18:58:51` ET → `2026-07-30` UTC `published_at` in corpus).
- **Suggested Placement:** Chapter 5 (`§5`, paired immediately beside or beneath `03-meta-negative-evidence.png`).
- **Reproduction Steps:** Fetch the public SEC EDGAR URL `https://www.sec.gov/Archives/edgar/data/1326801/000162828026050705/meta-20260630.htm` with a compliant SEC User-Agent, locate the exact quote in `Part II, Item 1 — Legal Proceedings` (p. 54), apply a non-destructive inline highlight to the matched text span, and capture at `1060px` column width (`@2x`) for A4 legibility.
- **Capture Timestamp (UTC):** `2026-12-17T12:28:30Z`
- **Deployment Version:** External public SEC EDGAR primary filing (cross-checked against `e5240f8` prediction `9126ba5d455d48c6291d796c55706fab0b50a0ebc3ca330f31b4d25953753d95`).
- **Linked Data Files:** `data/04-meta-sec-source-verification.json` (contains accession, CIK, filing date/timestamp, section headings, `document_id`, `chunk_id`, exact quote, polarity `0.05`, confidence `0.98`, importance `0.92`, and `generated_context = ""`).

---

### `screenshots/05-audit-trail.png`
- **Suggested English Caption:** *Expanded `Audit Trail` drawer for the Visa (`V`) `Balanced` prediction shown in `01-visa-workbench.png`, exposing the full cryptographic `Analysis ID`, Stage 1 `Run ID` (`0523a509-5618-450d-9df8-d24d8795fcce`), personalization rule version (`aggregation-personalization-v1`), LLM provider/model (`cyfronet / google/gemma-4-31B`), dataset scope (`Frozen Research`), strict cutoff rule (`published_at < as_of`), immutable manifest version (`thesis-v2-current-cache-sec-form-aware-v2`), forward horizon (`20d`), and serialized `thesis_parameters` JSON.*
- **What Is Visible & What It Demonstrates:** Shows every reproducibility and provenance field rendered inside `#audit-panel` for the exact same API response that populated `01-visa-workbench.png` (zero additional network requests). Demonstrates how SentimentAI ties every user-facing verdict to an immutable run ID, frozen corpus manifest, explicit anti-look-ahead rule, and structured investor-profile parameters.
- **Suggested Placement:** Chapter 3 (`§3`, *Browser Workbench and Deployment*) or Chapter 5 (`§5`, reproducibility & provenance discussion).
- **Reproduction Steps:** Immediately after capturing `01-visa-workbench.png`, expand `<details id="audit-panel">` (`Audit Trail`) and capture the drawer element at `1360×940 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T11:59:04Z` (exact same prediction response as `01-visa-workbench.png`).
- **Deployment Version:** `e5240f8` (Audit Trail UI layout unchanged from `d996f7e`).
- **Linked Data Files:** `data/01-visa-balanced-prediction.json.gz` (`prediction_id = 86b088ef76b797f273db5c9fa400c54b1fda247804bdecfbbddb04645e83a68c`, `run_id = 0523a509-5618-450d-9df8-d24d8795fcce`).

---

### Additional Shots (3 Selected Extras)

#### `screenshots/06-advanced-saved-profiles.png`
- **Suggested English Caption:** *Expanded `Advanced` drawer inside the `Investor Profile` panel showing ticker coverage (`Covered Companies`), optional non-parsed `Personal Note`, and multiple persisted user profiles (`Aggressive short-term profile` and `Controlled risk comparison`) with one-click loading.*
- **What Is Visible & What It Demonstrates:** Shows the multi-profile persistence UI (`Advanced (2 saved)`) inside `.thesis-panel`: editable `Covered Companies` and `Personal Note` inputs above two saved strategy cards (`META, V` with `High / Short-term / Active` and the 7-company universe with `Moderate / Long-term / Passive`), each with a `Load` button and `Refresh` control. Demonstrates that a single user account can persist and switch between multiple structured Investment Theses without triggering new LLM scoring.
- **Suggested Placement:** Chapter 3 (`§3`, *Browser Workbench and Deployment* — profile management).
- **Reproduction Steps:** Persist a second profile via `POST /user/strategy`, expand `.advanced-drawer`, click `Refresh`, and capture `.thesis-panel` at `1360×940 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T12:06:54Z`
- **Deployment Version:** `e5240f8` (unchanged from `d996f7e`).
- **Linked Data Files:** `data/capture-metadata.json`.

#### `screenshots/07-no-prepared-result.png`
- **Suggested English Caption:** *Explicit unavailability handling when requesting a Visa (`V`) `Frozen Research` prediction for an unscored date (`2026-09-15`): the API returns HTTP `404` (`prediction snapshots unavailable`) without silently falling back to an older run, while the `Scored: 2026-08-28` indicator highlights the available pre-scored cutoff.*
- **What Is Visible & What It Demonstrates:** Shows the query toolbar set to `V`, `15/09/2026`, `Frozen Research` after clicking `Load Analysis`. Rather than silently serving stale data from `2026-08-28`, the backend enforces strict exact-date run availability (`FEAT-038`), returns HTTP `404` without persisting a prediction row, and displays `prediction snapshots unavailable` while highlighting the clickable `Scored: 2026-08-28` reset pill.
- **Suggested Placement:** Chapter 3 (`§3`, fail-closed / temporal integrity UX) or Chapter 5 (`§5`, strict availability verification).
- **Reproduction Steps:** With `V` and `Frozen Research` selected, set `Analysis Date` to `2026-09-15`, click `Load Analysis`, wait for HTTP `404` and error banner, and capture `.toolbar-panel` at `1360×940 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T12:06:57Z`
- **Deployment Version:** `e5240f8` (strict no-fallback behavior identical to `d996f7e`).
- **Linked Data Files:** `data/07-no-prepared-result-response.json`.

#### `screenshots/08-grafana-observability.png` *(Post-`d996f7e` Deployment Feature)*
- **Suggested English Caption:** *Live Grafana observability dashboard (`/grafana/`, Prometheus data source, 30-minute window `2026-12-17T11:37:15Z`–`12:07:15Z`, rendered in local CET `UTC+1` on the time axis) deployed in commit `e5240f8` (post-`d996f7e`). The panels capture real-time service status (`UP`), route-level request rates, HTTP `2xx`/`4xx` responses, container RSS/CPU spikes (`109 → 373 MiB`, `45.5%` CPU) during local embedding model load, and Stage 2 latency saturation at the 60 s histogram ceiling caused by `FEAT-033` fallback verification on `t3.micro`.*
- **What Is Visible & What It Demonstrates:** Captures all 8 provisioned panels of the `SentimentAI — Production Observability` dashboard during this exact capture session (`2026-12-17T11:37:15Z` to `2026-12-17T12:07:15Z`, axis ticks shown in CET `12:37–13:07`). Notably, the bottom-right panel shows the exact memory jump (`109 MiB` → `349–373 MiB` RSS) when `BAAI/bge-small-en-v1.5` loaded into RAM during `FEAT-033` evidence verification, and the middle-right panel reflects the `1.00 min` (`+Inf` bucket ceiling) latency observed on `t3.micro` when `EVIDENCE_RANKING=enabled` executes its per-chunk verification loop.
- **Suggested Placement:** Chapter 3 (`§3`, *Deployment & Observability* — clearly flagged as added in `e5240f8` after `d996f7e`).
- **Reproduction Steps:** Wait one Prometheus scrape interval (`>=15 s`) after the UI capture session, open `/grafana/d/sentiment-ai-overview/sentimentai-production-observability?orgId=1&from=<from_ms>&to=<to_ms>&kiosk` with service auth, and capture the 8-panel grid at `1360×748 @2x`.
- **Capture Timestamp (UTC):** `2026-12-17T12:51:03Z` (fixed historical query window `2026-12-17T11:37:15Z`–`2026-12-17T12:07:15Z`).
- **Deployment Version:** `e5240f8` (**NEWER than `d996f7e`** — Prometheus HTTP middleware and Grafana dashboard were merged in PR #68).
- **Linked Data Files:** `data/capture-metadata.json`.

---

## 4. Data Files Summary

| File | Description |
|---|---|
| `data/observations.csv` | One row per prediction observation (`01`, `02a`, `02b`, `03`) with full-precision scores, labels, confidence, `run_id`, `prediction_id`, `rule_version`, manifest version, thesis parameters, evidence count, and `evidence_ranking_fallback_reason`. |
| `data/01-visa-balanced-prediction.json.gz` | Complete sanitized API response intercepted from the UI for `01-visa-workbench.png` and `05-audit-trail.png`. |
| `data/01b-visa-table-excerpt.json` | Exact `#1` Visa Q2 FY26 10-Q financial-table excerpt metadata + read-only DB chunk-score metadata (`chunk_ordinal=26`). |
| `data/02a-visa-risk-low-prediction.json.gz` | Complete sanitized API response intercepted from the UI for `02a-visa-risk-low.png` (`low / long_term / passive`). |
| `data/02b-visa-risk-medium-prediction.json.gz` | Complete sanitized API response intercepted from the UI for `02b-visa-risk-medium.png` (`medium / long_term / passive`). |
| `data/03-meta-balanced-prediction.json.gz` | Complete sanitized API response intercepted from the UI for `03-meta-negative-evidence.png`. |
| `data/04-meta-sec-source-verification.json` | Full SEC EDGAR verification record (URL, accession `0001628280-26-050705`, section headings, page 54 / Note 9 p. 24, `document_id`, `chunk_id`, exact quote, polarity, confidence, importance, `generated_context`). |
| `data/07-no-prepared-result-response.json` | Intercepted HTTP `404` payload and UI message for `07-no-prepared-result.png`. |
| `data/batch-runs-excerpt.json` | Authoritative completed batch run & stage records (`V` and `META`, `2026-08-28`, `frozen`) extracted read-only from PostgreSQL (`docs/thesis-data-export/batch_runs.csv` and `batch_stages.csv`). |
| `data/capture-metadata.json` | Machine-readable capture timestamps (UTC), deployment commit/image digest, runtime flags, and crop coordinates. |

---

## 5. Omitted Optional Views

- **Swagger `/docs` prediction contract:** Omitted because the 3 optional extra slots were allocated to higher-value live product UI views (`06-advanced-saved-profiles.png`, `07-no-prepared-result.png`) plus live `08-grafana-observability.png`; an archived Swagger capture remains available in `docs/thesis-figures/05_api_swagger_docs.png`.
- **Fresh live batch execution screen:** Omitted intentionally to avoid modifying or risking existing Visa/Meta scenarios; authoritative completed batch run counts and stage durations are provided in `data/batch-runs-excerpt.json`.
