# FEAT-031: Chunk-Specific Contextualization

## Runtime flow

Set `RAG_VARIANT=contextual` to generate one description per source chunk during
company ingestion or the combined batch. The same saved description is used for
both contextual indexing and scoring:

```text
source document → reviewed chunks → one description request per chunk
                                      ↓
                          immutable cached context artifact
                                      ↓
                    contextual chunk with original quotation
                         ↙                        ↘
             description + chunk          score_chunk(context=description)
```

The provider receives document metadata, same-document source context and one
target passage. It returns JSON with exactly one `description` string. The prompt
targets 50–100 generation-model tokens, temperature 0 and a 500-token completion
cap. Length deviations are recorded rather than padded with unsupported facts.

## Selection, budgets and compatibility

- Use the full cleaned document if it fits. Otherwise expand a contiguous window
  around the target in deterministic 256-character increments. The target is never
  silently shortened. Verbatim structural references remain available even when
  outside the local window; selected/omitted span ledgers account for them.
- Source IDs, cleaned-text SHA-256, chunk identity, prompt, actual tokenizer/chat
  template, model/provider identity and selection settings participate in the cache
  key. First successful publication wins; failures remain separate attempts.
- Full templated requests fit `min(15000, LLM_CONTEXT_WINDOW - completion_cap)`.
  Scoring reserves 300 completion tokens. Both generation and scoring share the
  same SDK transport, budget accounting and failure-artifact handling.
- The embedding tokenizer counts the complete labelled description plus the
  structurally rendered original excerpt. An overflow fails explicitly. Setting
  `CHUNKING_EMBEDDING_LIMIT=384` is an available explicit experiment configuration
  to reserve description space beneath a 512-token contextual encoding limit.
- Contextual processing and chunk IDs differ from plain derivations; their vectors
  coexist. Fingerprints include generated artifact/description identity, not only
  vector dimension. The source quotation and structural provenance stay intact.
- Existing filtering, aggregation equations, personalization and soft-exclusion
  thresholds are preserved. Context generation does not select a scoring subset.

## Configuration

```dotenv
RAG_VARIANT=contextual
CONTEXT_EMBEDDING_LIMIT=512
# Use the provider's actual configured window:
LLM_CONTEXT_WINDOW=8192
```

`RAG_VARIANT=standard` retains plain encoding and scoring without generated context.
Real scoring requests in either mode now have complete-request budget accounting
and a 300-token completion cap. For hosted models, set
`CONTEXT_LLM_TOKENIZER=/data/tokenizers/<exact-model>` to a local Hugging Face
tokenizer directory containing its matching chat template. This is separate from
`CHUNKING_SCORING_TOKENIZER`, which identifies the chunker's `tokenizer.json`.
User-only templates such as Gemma's are supported by combining instructions and
source input into the user message, identically for measurement and transmission.
Use an immutable provider model identifier for reproducible experiments.

Installed Ollama Llama-3 tokenizers are restored from actual GGUF metadata and
model digests, including explicit Llama-3 chat framing. Defaults are a conservative
2048-token Ollama window and 8192 for hosted providers; configure a smaller actual
provider window where needed. Unsupported/missing tokenizer configurations fail
the audited attempt. Tokenizer/provider metadata is loaded lazily, not on ASGI
import. Fake context generation is limited to explicit deterministic development.

Compose forwards these variables; tokenizer directories must be accessible through
its read-only `/data` mount. Normal ingestion/batch endpoints run the selected
variant. Initial ingestion adds one generation request per chunk, synchronously;
durable background job execution remains FEAT-032.

## Storage, API and review

Migration `0014_chunk_context.sql` adds append-only context attempt artifacts and
optional context fields on chunks, snapshot evidence and prediction evidence.
Historical rows retain their existing fields and get empty context fields.
There is no destructive rebuild. PostgreSQL is authoritative; Qdrant payloads
round-trip context IDs and descriptions along with processing-variant filters.

Evidence responses expose `generated_context` and `context_id` separately from
`excerpt`. Context artifacts retain exact requests, selected/omitted spans, raw
responses, parsed descriptions, measured counts, provider usage, completion/parse
outcomes and timestamps. Failed ingestion/batch records identify the failed
artifact. Scoring failures preserve available raw output and request provenance.

For source-grounded development review:

```bash
uv run python -m scripts.review_chunk_context ARTIFACT_ID \
  --reviewer 'reviewer name' \
  --finding 'Check period, units, attribution and every generated factual claim.' \
  --unsupported-claim 'A concrete unsupported claim, if present'
```

The CLI prints a JSON review packet without making model calls. Retain the output
in a new external research-review bundle when conducting an actual review; the
export is not silently persisted or labelled reviewed without reviewer/findings.
It refuses held-out publications. Controlled tests demonstrate recording invented
period/magnitude claims separately from original evidence. FEAT-042 remains the
independent empirical retrieval/context-quality evaluation.

## Verification

- TDD first observed the missing context repository/workflow import. Focused unit
  tests cover passage-specific generation, cache/configuration isolation,
  cross-document/future rejection, source-span ledgers, failure artifacts,
  embedding overflow and unsupported-claim review.
- Actual OpenAI SDK contract tests use an offline HTTP transport for request caps,
  malformed scoring output, incomplete completions and excessive provider usage.
- In-memory and real PostgreSQL contracts cover first-success cache publication,
  repository reconstruction, contextual chunks, snapshots and prediction evidence.
  Composed API tests verify shared descriptions, quotations, replay, variant
  coexistence and explicit failed runs; a durable composed replay uses isolated
  PostgreSQL. Actual Qdrant-client in-process storage verifies payload round-trip
  and variant filtering.
- A real local Llama 3.1 / nomic smoke test generated, cached, embedded and scored
  a synthetic fixture. Measured generation input was **216 tokens**, exactly the
  provider's reported prompt count; the resulting vector had **768 dimensions**.
  The description was **27 tokens**, below the target, and that deviation was
  explicitly recorded. This is engineering smoke evidence, not thesis results
  or a financial factuality benchmark.
- Standard full-suite and project gate results are recorded in `FEATURES.yaml`.
  Optional full-cache, sealed previous-experiment and external Qdrant-server
  checks remain environment-gated; they are not claimed as executed here.

Security: credentials remain runtime-only and are excluded from request metadata;
provider transport exception strings are not persisted. Source text stays in a
data boundary, responses are schema-validated, SQL values are parameterized and
artifacts use SHA-256 identities/checksums. TLS verification is unchanged.

Local branch: `feat/031-chunk-contextualization`. The initial GitHub API HTTP 401
was resolved before the author-requested publication. Published in
[PR #63](https://github.com/JanKaczmarski/sentimentAI/pull/63), targeting `develop`;
the feature is `in_review`. Implementation commit `5b96282` contains the scoped
delivery. Exact-head remote CI is checked after the review-status commit and
reported on the PR. Merge remains subject to explicit human approval.
