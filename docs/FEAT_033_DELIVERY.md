# FEAT-033: Financial Evidence Retrieval And Reranking

## Runtime workflow

```text
selected completed scoring run and personalized snapshot evidence
    → versioned company financial objective
    → compatible query embedding and cosine-vector candidates
    → authoritative source/run/window/variant checks
    → pinned local cross-encoder over original structured passages
    → conservative deduplication and display limit
    → saved prediction presentation and content-addressed ranking artifact
```

This changes displayed evidence only. Full-window scoring, aggregation,
personalization, confidence, source quotations and generated-context separation
are preserved. The existing prediction endpoint supplies a financial objective
automatically, not from a typed question or investor free text. Both standard and
contextual indexing can supply compatible vectors.

## Configuration and model

See [the runbook](LOCAL_CACHED_CORPUS_RUNBOOK.md#financial-evidence-search-and-ranking)
for provisioning and host/Compose settings. Ranking defaults to enabled, 64
candidates and 10 displayed items. Limits are configurable with
`1 <= EVIDENCE_DISPLAY_LIMIT <= EVIDENCE_CANDIDATE_LIMIT <= 256`.

The local model is `cross-encoder/ms-marco-MiniLM-L6-v2` at
`233902d25c440f23af6f7d6e94d2946bac0bee0a`. Weights, model configuration and
tokenizer files are SHA-256 verified before loading. Inference uses CPU, batches
of eight and raw relevance logits. Complete objective/passage pairs must fit
512 actual tokenizer tokens; overflow is recorded, never silently truncated.
No additional package or service is required. Provisioning is explicit:

```bash
uv run python -m scripts.prepare_evidence_reranker DIRECTORY
```

The directory's parent must exist. Set `EVIDENCE_RERANKER_PATH` to the verified
directory. With no path, an already populated, pinned Hugging Face snapshot cache
may be used offline. Missing or corrupt files result in a presentation fallback;
prediction requests never download model weights or enable remote model code.

## Authority and deterministic selection

The candidate allow-list is drawn from the actual 30/90-day or 90/365-day
snapshots used for personalization, then checked against authoritative documents,
chunks, exact-run scores, source-lineage membership, strict publication-before
dates, processing version and generated-context identity. Frozen scope retains
its original manifest identity. Unknown legacy configuration falls back.

The vector query filters exact eligible point IDs, company, processing variant
and publication interval **before** its candidate limit. Returned payloads are
independently checked against stored evidence, actual indexed points and exact
encoding fingerprints. Current vector exclusions are not historical truth:
same-run authoritative scores determine eligibility, preserving explanations
after a later run changes exclusion state. Searching an absent Qdrant collection
returns no matches without creating a collection.

Sort by descending reranker score, descending similarity, then chunk ID.
Deduplicate only whitespace-identical original structured passages from the
same publication date, including their verbatim source references. Different
table headers/units, figures, negation, wording or dates remain distinct. Generated
background is not quoted or treated as a financial verdict.

## Provenance and history

The API and stored history expose `run_metadata.evidence_ranking`, including:

- Objective/version, company, date, snapshot windows, source scope/manifest and
  processing/embedding configuration.
- Pinned reranker/model/tokenizer/file/dependency identities and input policy.
- Original evidence IDs/hash, eligible source identities, rendered-passage hashes
  and query-vector hash.
- Candidate similarity/relevance scores, complete-pair token counts, rejected and
  suppressed IDs/reasons, deterministic tie rules and selected IDs.
- Fallback reasons, including model/provider failure, unverifiable run,
  incompatible/empty candidates and measured input overflow.

Embedding/vector/reranker failures retain the original importance/recency order.
Mixed compatible/incompatible returned points also trigger fallback rather than
silently presenting a partially trusted ranking. Transport exception messages
are not persisted. Authoritative repository errors remain explicit.

The ranking artifact hash participates in the prediction ID. Distinct outcomes
or configurations create separate presentations instead of overwriting history;
identical replay retains the same identity. Domain construction and durable
reload verify the artifact hash, final evidence IDs and presentation identity.
Existing unranked prediction IDs remain compatible. The existing JSON metadata
and evidence-rank storage suffice, so no migration is needed. History reads saved
evidence/artifacts without retrieval or model calls.

## Readiness and bounded claims

[Decision 0024](../decisions/0024-financial-evidence-ranking.md) records real local
model readiness on 42 source-linked development windows from all six research
companies. The new external `feat033-readiness-v1` bundle retains original
locations, hashes, scores, measurements and the exact probe script. The agent
inspected financial and opening passages and recorded limitations, including
low-ranked detailed tables and relevant passages. This is bounded engineering
readiness, not demonstrated retrieval improvement or financial ground truth.
FEAT-042 owns independent quality ablations and confirmation.

## Verification

- TDD first observed the missing reranker port/workflow, followed by passing
  application tests for ranking/deduplication, same-run numerical invariance,
  safe fallbacks, source eligibility, compatibility and historical identity.
- Controlled vector attacks cannot introduce another company, unknown-run chunk,
  future date, changed processing/context, invented quotation or invalid score.
  Identical quotes with different structural source headers remain distinct.
- Real Qdrant-client in-process and memory contracts verify ID/date filtering
  before top-k and read-only empty search. Local reranker contracts verify pinned
  files, complete-pair budgets, malformed results and actual offline inference.
- Composed standard/contextual API tests verify separate quotations/context,
  no scoring calls during prediction, unchanged snapshots and persisted ranked/
  fallback presentations. They round-trip through real isolated PostgreSQL and
  retrieve history after reconstructing the container with embeddings forbidden.
- An explicit synthetic smoke combines real local nomic embeddings (768
  dimensions), cosine search and the real pinned reranker: three candidates,
  two displayed original passages, one suppressed duplicate, no LLM scoring call
  during prediction. This is engineering evidence, not thesis results.
- Existing SQL numeric columns may normalize the final binary-floating-point ULP
  on reload. Integration checks allow that existing numeric representation effect
  while requiring exact quotations, ranking artifacts and ordering; ranking
  preserves all in-memory calculation values exactly.

Project-gate commands, final counts and lifecycle evidence are recorded in
`FEATURES.yaml`. The local branch is `feat/033-evidence-ranking`; publication and
remote review follow local delivery.
