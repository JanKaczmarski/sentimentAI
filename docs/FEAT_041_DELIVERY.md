# FEAT-041: Structure-Aware Chunking Candidate

## Status: blocked after independent confirmation

The integration candidate is available on `feat/041-structure-aware-chunking`.
It is **not an accepted production replacement**. The requested native-default
promotion was conditional on review; the runtime and example configuration retain
`CHUNKING_VARIANT=baseline` because candidate B still has a material attribution
failure. `native` and `structure` are explicitly selectable experiments.

The prerequisite was reconciled against fetched `origin/develop` merge
`e855b7d19b6246b9c9f683b84076c46a5f2eefdd` (PR #61, containing FEAT-040 commit
`215859b`). The feature branch starts from that merge. Unrelated local browser
exports and `docs/thesis/` are excluded from this delivery.

## Implemented candidate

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
CHUNKING_VARIANT=baseline  # default while blocked
# Explicit experiments:
CHUNKING_VARIANT=native
# or CHUNKING_VARIANT=structure
CHUNKING_EMBEDDING_LIMIT=512
```

For Ollama nomic/Llama, tokenizers and actual model digests come from installed
model metadata. For Cyfronet, set `CHUNKING_SCORING_TOKENIZER` to the exact model's
local `tokenizer.json` before selecting a reviewed variant. Under Compose the file
must be reachable through the read-only `/data` mount. Missing/unsupported
tokenizers fail the audited attempt. Model metadata loads on an explicit attempt,
not while importing the ASGI module. Fake accounting is restricted to fake models.

## Research review and stop condition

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
The default rollback is a rollout guard, not a change to the frozen chunker.

The bundles remain local in the external data repository pending publication;
application commits/pushes do not publish those research artifacts.
Candidate B's sealed inventory SHA-256 is
`1f507d21fbbf89302ba6445cea3dda561ab1320fa03d41fef63c390a1fd564cc`
(2,584 files, 108,157,794 bytes). Its boundary cache may reference verified
candidate-A vectors; both sealed bundles and the original FEAT-040 model/vector
artifacts are retained for replay.

## Partial acceptance evidence

| Criterion | Evidence and remaining gap |
|---|---|
| AC-1: shared versioned structural chunking | `tests/integration/test_reviewed_chunking.py` verifies shared selection, baseline independence, run provenance and original evidence. **Not satisfied for all reviewed formats:** word-per-line CRM loses speaker turns. |
| AC-2: budgets, tables, contiguous source spans | `tests/unit/application/test_reviewed_chunking.py` tests independent tokenizers, complete rendered-input limits, table continuations, source coverage and explicit unsplittable-row failure. Real exports independently recount inputs. The AT&T failure is preserved for the next header-policy review. |
| AC-3: determinism and compatibility | Unit replay tests, immutable repository/vector contracts and PostgreSQL restart/cache checksum tests. Real model/tokenizer identities and frozen source-module hashes accompany exported IDs. |
| AC-4: historical evidence and isolation | Existing populated-database upgrade tests, new metadata/ledger contracts, Qdrant variant filtering before top-k, mixed-run aggregation rejection and baseline-default regression. |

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
- **The independent semantic acceptance gate failed.** Passing software tests
  validate the implemented contracts and preservation of failed review evidence;
  they do not certify the candidate or complete AC-1.

## Follow-up requiring direction

Approve another bounded parser/review cycle before further candidate changes.
It must address word-per-line transcript structure without rewriting reviewed
source text, inspect the AT&T header/row context policy, preserve both failed
confirmation sets, and freeze a new independent development confirmation set.
Native-default promotion remains contingent on that review passing.

No feature-completion, remote-CI, PR approval or merge is claimed. Git transport
works; the GitHub CLI currently returns HTTP 401, preventing PR inspection/creation.
Code uses parameterized SQL, SHA-256 artifact fingerprints, exclusive review
outputs, environment-only credentials and normal certificate verification.
