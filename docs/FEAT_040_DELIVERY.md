# FEAT-040: Cached Financial Document Chunking Comparison

## Finding

**Source structure and real token limits matter more than simply adding a
semantic splitter.** Carry a source-structure-first pipeline with the small native
semantic detector as an experimental option into FEAT-041. Keep structure-only
as a serious, cheaper comparator. The observed outputs do not justify making
Chonkie the default, nor establish that native semantic splitting improves
retrieval accuracy over structure-only.

The research harness and source/output review are implemented. The candidates
are **not approved for direct production adoption**: material transcript-heading
and metadata issues remain, explicitly recorded below. FEAT-041 owns integration;
FEAT-042 owns retrieval-quality evaluation.

## Experiment

- 36 exploration and 12 disjoint confirmation documents, all published before
  2024-08-28, from the pinned corrected corpus.
- All six companies (META, CRM, V, DIS, WHR, T) and all four source types (10-K,
  10-Q, earnings release, earnings-call transcript) appear in each phase.
- Deterministic SHA-256 record ordering within company/type strata; six
  exploration and two confirmation sources per company. No prices, sentiment
  outputs or held-out-period documents influenced selection/tuning.
- Four strategies: actual current production chunking; structure-only;
  structure plus native adjacent-sentence similarity; structure plus Chonkie.
- Real local `nomic-embed-text:latest`, model digest
  `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`.
- Chonkie 1.7.0 / chonkie-core 0.10.2. Boundary vocabulary is restored from the
  installed GGUF BERT WordPiece vocabulary, not a whitespace approximation.
  Financial punctuation/number/table probes match actual Ollama token counts.
- Final candidate settings: 512 WordPiece tokens, similarity threshold 0.55,
  minimum 96 tokens before a native semantic break, contiguous source spans,
  speaker/heading guards and original selected-HTML table span protection.

Context generation and scoring models are not invoked by this experiment. The
512-token measurement uses the embedding tokenizer, not a claimed Llama/Gemma
scoring-token count. Chonkie and native share the structural/token-budget
wrapper; these are configured candidates, not an unrestricted library bake-off.

## Actual Agent Review And Refinement

OpenCode / `openai/gpt-6.1-sol` inspected bounded raw-source/output witness packets
for all 36 exploration and all 12 confirmation documents, plus detailed failure
examples in earlier rounds. Packets include source hashes/locations, original
HTML table or PDF text witnesses, nearby chunk boundaries and metadata.
Automated checks independently verify every exported source span, content
coverage and actual tokenizer size. This is not exhaustive visual examination
of all PDF pages, every financial cell, or every chunk's semantics.

1. **Round 1:** naïve numeric-line/paragraph rules fragmented tables and produced
   tiny fragments. Narrative containing dates was incorrectly treated as an
   indivisible table row, including a 772-token litigation passage. A speaker
   initial was split into `Amy E.`. Native produced 53,974 chunks; Chonkie 44,912.
2. **Round 2:** narrowed table heuristics, attached headings to content, preserved
   initials, recognized some speaker-role boundaries, lowered the similarity
   threshold and added a minimum native semantic chunk size. Oversized candidate
   chunks disappeared, but table rows/headers were still fragmented.
3. **Round 3:** mapped original selected-HTML table extents back into unchanged
   reviewed text and protected those spans. Native fell to 11,664 chunks,
   Chonkie to 22,998; structure-only produced 9,661. Source-table/header grouping
   improved in the inspected financial examples.

The candidate was frozen in `exploration-findings.md` before confirmation.
Confirmation used byte-identical configuration and implementation hashes. No
post-confirmation chunking adjustment was made. Early v1/v2 folders retain
tokenizer-preflight attempts; the actual sampled experiment is v3.

## Independent Confirmation Results

| Strategy | Chunks | Median tokens | Below 32 tokens | Above 512 tokens | Max tokens |
|---|---:|---:|---:|---:|---:|
| Production baseline | 2,780 | 99 | 45 | 66 | 4,103 |
| Structure-only | 2,831 | 51 | 1,237 | 0 | 512 |
| Structure + native | 3,373 | 59 | 1,404 | 0 | 512 |
| Structure + Chonkie | 6,338 | 28 | 3,367 | 0 | 512 |

All four preserve exact ordered cleaned-source text in all 12 confirmation
documents; the same is true of all 36 exploration documents. Exact coverage is
not a claim that the source extraction or contextual interpretation is perfect.

The original-table mapping resolved every table considered by its heuristic in
these runs, but it does not detect every real financial table or prove visual
row/column geometry. Some mapped tables are layout containers or contents
indexes, so mapping success is not a relevance score.

Execution time within strategy calls was approximately 3.9 seconds structure-only,
39.2 seconds native and 141.2 seconds Chonkie on confirmation. These exclude raw
parsing and initialization. Native made 2,006 embedding HTTP calls and Chonkie
1,549; the second semantic strategy benefits from a shared warm cache. Do not
interpret these as controlled cold-cache cost comparisons. Calls exclude the
small tokenizer probes.

## Concrete Findings And Remaining Issues

- **Positive:** Salesforce guidance keeps quarter/full-year labels with the
  corresponding GAAP/non-GAAP metrics. Whirlpool loss/change parentheses remain
  verbatim with units/periods. Visa multi-year `vs.` headers no longer need to
  follow sentence-boundary breaks in the baseline.
- **Positive:** original source tables avoid combining multiple statements into
  one giant baseline chunk. Narrative retains original characters and source
  offsets; semantic similarity never reorders or merges distant passages.
- **Material unresolved:** Visa speaker metadata can inherit a previous speaker
  (`round3/17-V.json`, native #20). Disney's confirmation CFO passage inherits
  `ESPN+.` as heading (`confirmation/07-DIS.json`, native #15). META comma-role
  labels and AT&T/Disney transcript formats need format-aware handling.
- **Unresolved:** page headers, footers, legal furniture and whitespace-only
  fragments are preserved. They need explicit classification before scoring;
  fewer characters must not be presented as coverage preservation.
- **Unresolved:** table captions/units can sit outside table elements; continuation
  rows need complete header references, with metadata included in the eventual
  token budget. The prototype's short metadata field is not sufficient for every
  wide table. Contents/layout tables also need a role separate from financial data.
- **Source ambiguity:** the reviewed Disney confirmation PDF header says August
  11 while pinned publication metadata is August 10. This pre-existing source
  discrepancy is retained and flagged, not silently corrected by the chunker.
- **Evidence limit:** the native confirmation chunk starting `It's always hard to
  predict...` loses its preceding economic-downturn antecedent. Semantic similarity
  alone does not guarantee referential completeness. No recall/nDCG, sentiment
  quality or market-performance improvement has been measured here.

Before FEAT-041 production readiness, resolve material attribution/context issues
and add cited regression fixtures. Preserve both structure-only and native
variants for FEAT-042; the experiment supports prioritizing structure, not an
unqualified claim that one semantic detector is best.

## Artifacts And Reproduction

External bundle relative to `SENTIMENT_DATA_ROOT`:

`data/extraction_reviews/feat040-chunking-v3/`

- `selection.json`: 36/12 membership and raw/cleaned hashes; SHA-256
  `4c537940e0a6f470d64304c9f39bf583042839a81c6fa8f83a191868984cf1fe`.
- `rounds/round1`, `round2`, `round3`, `confirmation`: per-document comparisons,
  configs, summaries and inspection packets. Round 2 onward preserves harness/core
  source snapshots alongside implementation hashes.
- `exploration-findings.md`: actual review/refinement history and recommendation
  frozen before confirmation.
- `confirmation-findings.md`: reviewer findings, limitations and recommendation.
- `embedding_cache/` and `tokenizer.json`: real vectors, input/model identities,
  and the exact boundary tokenizer.
- `artifacts.json`: hashes 107,002 files / 1,639,728,855 bytes, including cached
  vectors; manifest SHA-256
  `1b6edb4bc9d34cb99c9d7a7576584003a7f22389116e86dc1b97181cf69a7ff6`.

This delivery creates local application/data changes; publication is not implied.
Generated packets retain `reviewed=false`; authored findings identify the actual
bounded review. Source corpora and previous review artifacts were not rewritten.

Example for a **new** bundle (existing output directories are not overwritten):

```bash
uv sync
uv run python -m scripts.chunking_lab prepare \
  --data-root "$SENTIMENT_DATA_ROOT" \
  --output "$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-new-review"
uv run python -m scripts.chunking_lab run \
  --bundle "$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-new-review" \
  --phase exploration --name round3 --threshold 0.55
# Inspect exported source/output comparisons and record the recommendation first.
uv run python -m scripts.chunking_lab_review \
  --bundle "$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-new-review" --round round3
uv run python -m scripts.chunking_lab run \
  --bundle "$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-new-review" \
  --phase confirmation --name confirmation --threshold 0.55 \
  --frozen "$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-new-review/rounds/round3/config.json"
```

Ollama must expose the exact installed local model. The lab rejects tokenizer
probe mismatches and never falls back to synthetic vectors. Initial tokenizer
download failed certificate verification; the final solution reads the local
GGUF vocabulary with certificate verification left intact.

Offline verification of the **existing** real experiment, without model calls:

```bash
CHUNKING_LAB_BUNDLE="$SENTIMENT_DATA_ROOT/data/extraction_reviews/feat040-chunking-v3" \
  uv run pytest tests/integration/test_chunking_lab.py -q
```

The implementation branch starts from current `origin/develop` and carries the
author-approved RAG plan from commit `84558c9` as its prerequisite. FEAT-030's
stale review status was reconciled against merged PR #58 before implementation.

## Verification And Delivery State

- TDD first observed the absent comparison module, then failing table/heading
  fragmentation and transcript-boundary regressions before implementation.
- Formatting, import order, Ruff, strict mypy, compilation, package build,
  dependency audit, required-document/registry validation, lock and diff checks
  pass. Dependency audit found no known vulnerabilities.
- Full suite with the real artifact verification enabled: **399 passed, 40
  skipped**. Skips are existing opt-in PostgreSQL/Qdrant and unrelated full-corpus
  cases whose environment variables were unset. Feature-specific real-data
  verification passed offline; the actual comparison runs used real embeddings.
- Lifecycle: **implemented locally** on `feat/040-chunking-comparison`. The
  application implementation and this report are versioned separately from the
  external experiment bundle, which remains local pending publication. No PR,
  remote CI or merge is claimed.
