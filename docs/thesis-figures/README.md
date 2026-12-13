# Thesis Screenshots & Evaluation Figures

High-resolution screenshots (`1360×940 @2x`, Light Editorial UI, no API keys in frame) and 300 DPI publication charts (PNG + vector PDF for LaTeX) captured against the live AWS EC2 + Cyfronet PLGrid Forge (`google/gemma-4-31B`, `BAAI/bge-small-en-v1.5`) deployment.

## 1. Main Workbench View — Visa (`V`, 5-Year Frozen Corpus, Balanced)

![Main workbench view for Visa (V) on 2026-08-28](01_ui_visa_balanced.png)

- `01_ui_visa_balanced.png` — above-the-fold view (`0.62 POSITIVE`, `96%` confidence, `1,307` evidence excerpts).
- `01b_ui_visa_balanced_full.png` — full-page capture including financial tables in `Key Excerpts`.

## 2. Two-Stage Personalization Without Re-Scoring (`0 AI calls`, `run_id = #0523a509`)

Same company (`V`, `2026-08-28`) and same Stage 1 LLM run (`#0523a509`), producing two opposite label shifts under different Investment Theses:

- **Conservative (`low / long_term / passive`)**: `Base 0.62 POSITIVE` → `Personalized 0.62 NEUTRAL`
  ![Visa Conservative profile](02_ui_visa_conservative.png)
- **Aggressive (`high / short_term / active`)**: `Base 0.58 NEUTRAL` (`30d` window, `284` excerpts) → `Personalized 0.56 POSITIVE`
  ![Visa Aggressive profile](03_ui_visa_aggressive.png)

## 3. Negative Sentiment & Source Evidence Trace — Meta (`META`, `2026-08-28`)

`0.40 NEGATIVE` (`1,634` excerpts from 60 SEC/IR filings) with the `Negative` filter active, surfacing high-relevance (`90–92%`) legal/regulatory excerpts:

![Meta negative verdict and filtered evidence](04_ui_meta_negative_top.png)

![Meta detailed negative evidence cards](04b_ui_meta_evidence_audit.png)

## 4. REST API Contract (OpenAPI 3.1 / Swagger UI)

![Swagger UI API documentation](05_api_swagger_docs.png)

## 5. Publication Charts (300 DPI PNG + Vector PDF)

### Stage 1 Base vs. Stage 2 Personalized Sentiment Across 5 Companies & 3 Profiles

![Stage 1 Base vs Stage 2 Personalized comparison](06_chart_strategy_comparison.png)

- Files: `06_chart_strategy_comparison.png`, `06_chart_strategy_comparison.pdf`

### Chunk Sentiment Distribution & Two-Stage Latency Comparison (Log Scale)

![Chunk sentiment breakdown and Stage 1 vs Stage 2 latency](07_chart_distribution_and_latency.png)

- Files: `07_chart_distribution_and_latency.png`, `07_chart_distribution_and_latency.pdf`

## 6. Production Observability (Prometheus + Grafana at `/grafana/`)

Live `SentimentAI — Production Observability` dashboard served behind Caddy HTTPS Basic Auth / `X-API-Key` at `/grafana/`, displaying real Stage 2 request rates, p50/p95 latencies, HTTP status classes (`2xx`/`4xx`), and app container RSS/CPU:

![Grafana production observability dashboard](08_grafana_observability.png)

- File: `08_grafana_observability.png`
