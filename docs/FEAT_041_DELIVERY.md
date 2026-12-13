# FEAT-041: Structure-Aware Chunking

## Current acceptance: author-approved best-effort refinement

**Lifecycle:** implemented and locally verified; PR/remote-CI/human-review handoff
is separate from merge approval and integration into `develop`.

The integration is available on `feat/041-structure-aware-chunking`. Following
checkpoint `346a5e4`, the author clarified that this feature is a modest,
general-purpose refinement and accepted occasional parsing mistakes, including
the two outstanding CRM/AT&T cases, as documented limitations. The author then
explicitly instructed implementation to continue.

[Decision 0022](../decisions/0022-best-effort-chunking-acceptance.md) supersedes
the earlier blocked disposition and additional parser/review-cycle requirement
for these two cases. Native is now the runtime, example-environment and Compose
default; `baseline` and `structure` remain explicitly selectable. No parser,
tokenizer, model, threshold, derivation identity or sealed research artifact is
changed by this default promotion.

The original empirical results below are retained: acceptance of limitations
does not turn a failed structural witness into a successful recognition result.

The prerequisite was reconciled against fetched `origin/develop` merge
`e855b7d19b6246b9c9f683b84076c46a5f2eefdd` (PR #61, containing FEAT-040 commit
`215859b`). The feature branch starts from that merge. Unrelated local browser
exports and `docs/thesis/` are excluded from this delivery.

## Implemented behavior

- Shared chunker selection in standalone company ingestion and `RunBatch`, for
  operational and frozen scopes. Run provenance records the selected configuration.
- Source-structure-first parsing with optional native adjacent-unit similarity,
  threshold 0.55 and a 96-embedding-token minimum before semantic boundaries.
  Structure-only performs no boundary embedding work. The original `processing-v2`
  baseline is unchanged, including its historical whitespace token counter.
- Immutable source excerpts with cleaned-text offsets, section/speaker/turn/Q&A
  metadata, original-HTML table mapping, source-referenced headers/units, and
  separately labeled preceding table text. Reference/layout/contents tables are
  distinguished from financial tables where recognized; no complete table geometry
  is inferred from flattened text.
- High-confidence page-number/publisher-furniture omission with an exhaustive span
  ledger. Omissions cannot join noncontiguous source excerpts. Substantive legal
  disclosures and unrecognized noise remain in the source/eligible content.
- Full rendered structural-context-plus-excerpt input measured independently by
  the embedding and scoring tokenizers, with a default 512 embedding-token cap and
  2,000 scoring-token ceiling. Oversized financial rows fail explicitly rather
  than dropping cells, headers, signs or periods.
- Real GGUF BERT/WordPiece and Llama-3 tokenizer restoration; explicit local
  `tokenizer.json` support for other scoring models; no whitespace fallback for
  real models. Saved tokenizer truncation/padding is disabled before counting.
- Deterministic chunk/configuration IDs, immutable derivation ledgers and
  checksum-verified boundary-vector caches. Model/tokenizer/configuration changes
  create independent processing identities; incompatible vectors are not reused.
- Matching structural rendering for indexing and local-compatible LLM scoring,
  original quotations retained as evidence, Qdrant metadata round-trips and
  processing-variant pre-filtering. Aggregation rejects mixed variants in one run
  without changing the existing aggregation equation.
- Structured, source-span-bearing budget failure diagnostics. Provider failures
  remain sanitized and do not become mock results.

## Storage and configuration

Forward migration `0013_reviewed_chunk_derivations.sql` adds the optional chunk
provenance JSON, immutable chunk-derivation ledger table, and boundary embedding
cache. Existing chunk IDs, scores, snapshots, predictions and source artifacts are
preserved. Runtime migration applies this additive schema even when baseline is
selected; it does not rebuild or delete a database or Qdrant collection.

```bash
CHUNKING_VARIANT=native  # default: accepted general-purpose best-effort refinement
# Selectable comparators:
# CHUNKING_VARIANT=baseline
# or CHUNKING_VARIANT=structure
CHUNKING_EMBEDDING_LIMIT=512
```

For Ollama nomic/Llama, tokenizers and actual model digests come from installed
model metadata. For Cyfronet, set `CHUNKING_SCORING_TOKENIZER` to the exact model's
local `tokenizer.json` before selecting a reviewed variant. Under Compose the file
must be reachable through the read-only `/data` mount. Missing/unsupported
tokenizers fail the audited attempt. Model metadata loads on an explicit attempt,
not while importing the ASGI module. Fake accounting is restricted to fake models.

## Research review history

All review inputs are existing immutable development publications before
2024-08-28. No prices, sentiment outputs, held-out sources, corpus membership or
personalization rules informed this work. The exact FEAT-040 harness is retained.

### Candidate A

External bundle: `data/extraction_reviews/feat041-production-v1/`.

The 48 FEAT-040 sources became regression inputs; 12 disjoint sources were
selected before implementation outputs as independent confirmation. Source-linked
inspection found and tested empty HTML rows, layout tables containing narrative,
role titles misclassified as people, speaker initials, caret/comma/dash formats,
publisher furniture, caption scope and table-continuation metadata defects.
Failed/intermediate exports remain available. A ten-minute export timeout was
recovered with explicit `--resume`, which validates completed files/configuration
before continuing, without overwriting outputs.

The final 48-source regression export passed, but independent confirmation found:

- CRM FY2024 Q2 `PRESENTATION:` did not clear the participant-roster state.
- Disney FY2021 Q4 `Hotstar ARPU.` was incorrectly recognized as a person.

These are preserved failures, not retrospectively reclassified as passing
confirmation. The complete bounded source/output witness packets and authored
findings are in that bundle. Its sealed inventory SHA-256 is
`d6ffeeba76f1499dbdbff4481f124d386937229f098c67083ba2818286710dc7`
(23,667 files, 587,189,955 bytes).

### Candidate B — final candidate in this implementation cycle

External bundle: `data/extraction_reviews/feat041-production-v2/`.

Before modifying the parser, a second metadata-only selection excluded all 60
previously opened sources. Its availability matrix explicitly records exhausted
unseen development 10-K strata for META/V/WHR. The frozen deterministic type-pair
selection still has two sources per company and all four source types globally.
This changes review membership only, not the research corpus/split.

Policy `structure-native-v2` fixes colon section markers and acronym-as-person
validation. All 60 regression documents passed; the exact implementation hashes
and tokenizer identities were frozen before opening the second confirmation.
All twelve confirmation attempts remain recorded:

| Source | Result |
|---|---|
| CRM FY2024 Q1 call, 2023-05-31, raw SHA-256 `82a119946d7c0d17cc08eec43b1ec9d5c9a60bc8b308da55bd5d14dfe8d11a27` | Mechanical export succeeds, **semantic failure**: the immutable cleaned transcript has 10,509 lines, often one word per line; only Operator is recognized, losing actual financial speaker turns. See cleaned lines 24–62 and `confirmation/03-CRM.json`. |
| AT&T 2024 10-K, accession `0000732717-24-000009`, raw SHA-256 `2af05dbd40de725a2b39c31af085f5621c5c3916a6106888e843c6240c822364` | Explicit `unsplittable_table_row` at cleaned chars `384304:384445`: row plus retained header context does not fit the implemented budget policy. There is no successful export or silent truncation for that document. |
| Other successful exports | Eleven of twelve have valid mechanical exports; inspected Visa/Disney speakers and financial table witnesses retain source-linked values, signs, periods and units. This does not override the material CRM failure. |

The complete 12-source bounded packet and authored findings were inspected. No
post-confirmation parser correction, new threshold, or third candidate follows.
At checkpoint `346a5e4`, baseline was retained as a rollout guard. The subsequent
author acceptance in decision 0022 authorizes changing that default while keeping
the frozen chunker and findings intact.

The bundles remain local in the external data repository pending publication;
application commits/pushes do not publish those research artifacts.
Candidate B's sealed inventory SHA-256 is
`1f507d21fbbf89302ba6445cea3dda561ab1320fa03d41fef63c390a1fd564cc`
(2,584 files, 108,157,794 bytes). Its boundary cache may reference verified
candidate-A vectors; both sealed bundles and the original FEAT-040 model/vector
artifacts are retained for replay.

## Acceptance evidence under decision 0022

| Criterion | Evidence and accepted limitations |
|---|---|
| AC-1: shared versioned best-effort structural chunking | `tests/integration/test_reviewed_chunking.py` verifies shared selection, native default, baseline independence, run provenance and original evidence. General heading/table/speaker/Q&A regressions are in `tests/unit/application/test_reviewed_chunking.py`. The author explicitly accepts the word-per-line CRM recognition limitation; perfect recognition is not required by the clarified AC-1. |
| AC-2: budgets, tables, contiguous source spans | `tests/unit/application/test_reviewed_chunking.py` tests independent tokenizers, complete rendered-input limits, table continuations, source coverage and explicit unsplittable-row failure. Real exports independently recount inputs. The accepted AT&T failure exercises AC-2's explicit-failure option; diagnostics remain persisted and can fail the encompassing attempt. |
| AC-3: determinism and compatibility | Unit replay tests, immutable repository/vector contracts and PostgreSQL restart/cache checksum tests. Real model/tokenizer identities and frozen source-module hashes accompany exported IDs. |
| AC-4: historical evidence and isolation | Existing populated-database upgrade tests, new metadata/ledger contracts, Qdrant variant filtering before top-k, mixed-run aggregation rejection and independent baseline replay alongside the native-default regression. |

TDD first observed the missing production boundary, then passing core behavior,
and separately reproduced real-review empty-row/role, layout, continuation and
candidate-A attribution failures before their fixes. An automated passing token
or coverage check is never used as a semantic acceptance oracle.

Offline real-artifact verification (records the expected failed export and does
not assert that semantic confirmation passed):

```bash
CHUNKING_PRODUCTION_BUNDLE=../sentimentAI-data/data/extraction_reviews/feat041-production-v2 \
  uv run pytest tests/integration/test_production_chunking_artifacts.py -q
```

## Verification results

- Full suite with an isolated native PostgreSQL instance and the real candidate-B
  artifact bundle: **449 passed, 20 skipped**. Skips are unrelated opt-in full-cache
  checks, the prior FEAT-040 artifact check, and three real-Qdrant-server cases;
  a Qdrant server was unavailable. Both in-memory and actual Qdrant-client contract
  adapters passed the new payload/variant-filter checks. No Docker services were
  started by the development loop.
- PostgreSQL migration, populated upgrade/history, immutable metadata/ledger,
  cache checksum/reconstruction and API failure-provenance checks passed.
- Black/isort checks, Ruff, strict mypy, compilation, build, dependency audit,
  required-document/registry validation, lock consistency and diff checks passed.
  `docker compose --env-file .env.example config --quiet` also passed without
  starting services.
  The dependency audit found no known vulnerabilities in audited dependencies;
  this local unpublished application is not a PyPI audit target.
- The restored real Llama tokenizer matched server raw-prompt counts on three
  financial probes: 13/13, 19/19 and 17/17. The nomic tokenizer identity matches
  FEAT-040's measured WordPiece artifact, including special tokens.
- **Historical semantic review findings remain failures.** The author's decision
  0022 accepts these particular limitations and clarifies AC-1 as best-effort
  processing. Passing software tests verify the clarified contracts and evidence
  preservation; they do not establish perfect recognition or financial usefulness.

## Default-promotion verification

The existing runtime integration regression was changed to require the native
default and original source provenance when `CHUNKING_VARIANT` is absent. It first
failed because the runtime still returned `processing-v2`; the default was then
changed to native. Existing tests retain explicit baseline replay and structured
oversized-row failure behavior. The final verification results are recorded in
the feature registry. The regression first failed with `processing-v2` and then
passed with `structure-native-v2:native:*` and persisted source provenance.

After default promotion, all required local gates passed again: **449 tests
passed, 20 optional checks skipped**, including the unchanged real artifact
verification and real PostgreSQL migration/history/cache checks. Formatting,
lint, types, compilation, build, audit, governance, lock, diff and Compose-config
checks passed. The declared limitations remain accepted under decision 0022;
their historical outcomes are not reclassified as recognition successes.

## Review handoff

Local implementation and verification precede the feature's `implemented` state;
remote CI, human review and explicit merge approval govern integration into
`develop`. Git transport worked at the checkpoint; the GitHub CLI returned HTTP
401 there. The final handoff reports current PR/provider availability.
Code uses parameterized SQL, SHA-256 artifact fingerprints, exclusive review
outputs, environment-only credentials and normal certificate verification.
