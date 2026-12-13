# Structure-Aware Chunking And Chunk-Specific Contextual Retrieval

**Status:** Accepted scope; implementation and empirical model/method selection pending

**Date:** 2026-11-30

## Decision And Delivery Order

The author approved polishing the existing financial RAG workflow through:

1. **FEAT-040:** compare chunking candidates on cached sources, inspect their
   outputs with an agent, refine them and report the evidence.
2. **FEAT-041:** integrate the reviewed structure-aware semantic chunker.
3. **FEAT-031 (revised):** generate short chunk-specific descriptions for both
   contextual embeddings and contextual scoring.
4. **FEAT-033 (revised):** retrieve and rerank displayed evidence against an
   explicit financial objective.
5. **FEAT-042:** evaluate the combined workflow with separate ablations.

This decision supersedes decision 0003's proposed shared document summary and
extends its chunking configuration with an independently versioned candidate.
The three-sentence/plain baseline remains available. These are approved feature
specifications, not completed implementation or performance claims. Registry
readiness checks still apply; model/library choices must be supported by evidence.

## Structure Before Semantic Boundaries

Preserve financial structure first: sections, paragraphs, table rows with their
headers/units, transcript speaker turns and question/answer relationships.
Embedding-based similarity changes may identify boundaries **within** narrative
blocks; they do not establish table structure or replace document extraction.
Keep source order and contiguous spans. Do not merge distant passages just because
their embeddings are similar.

The existing cache retains original SEC HTML/SGML submissions and transcript PDFs
alongside flattened cleaned text. Prefer original structure where available,
while retaining the reviewed SEC main-document/earnings-attachment selection.
Do not pass a full multi-attachment submission to a generic converter as a
substitute for that selection. Distinguish extraction loss from a bad chunk
boundary; a chunker cannot reconstruct table geometry already lost in plain text.

Candidate comparison:

| Candidate | Role |
|---|---|
| Current three-sentence processing | Existing baseline |
| Structure-only, token-bounded processing | Establish whether semantic splitting adds value |
| Structure plus Chonkie `SemanticChunker` | Focused library candidate |
| Structure plus native adjacent-window similarity | Candidate reusing the existing embeddings boundary |

LlamaIndex `SemanticSplitterNodeParser` and LangChain Experimental
`SemanticChunker` are alternatives if these candidates prove unsuitable. They are
not additional required production frameworks. Check Python 3.13, dependency,
model and tokenizer compatibility before selecting a library. Use real local
embeddings for comparison; preserve model identity and boundary vectors for replay.

References:

- [Docling chunking](https://docling-project.github.io/docling/concepts/chunking/)
  distinguishes structure/token-aware hybrid chunking from semantic detection.
- [Chonkie semantic chunking](https://docs.chonkie.ai/oss/chunkers/semantic-chunker)
- [LlamaIndex semantic splitter](https://docs.llamaindex.ai/en/stable/api_reference/node_parsers/semantic_splitter/)
- [LangChain Experimental implementation](https://github.com/langchain-ai/langchain-experimental/blob/main/libs/experimental/langchain_experimental/text_splitter.py)

## Cached Document Review

FEAT-040 must execute a source-to-output review, not merely propose one:

1. Freeze a hash-linked sample of **36 exploration documents and 12 disjoint
   confirmation documents**, all published before **2024-08-28**. Cover
   META/CRM/V/DIS/WHR/T and 10-K, 10-Q, earnings-release and transcript strata.
   Retain deterministic selection rules and per-stratum counts. Report a missing
   stratum before any substitution rather than silently changing the sample.
2. Export comparable original/selected source, extracted blocks, chunk boundaries,
   metadata, source locations and all candidate configurations. Reuse the evidence
   patterns from `docs/SEC_EXTRACTION_REVIEW.md`; the earlier extraction review
   does not certify new chunk boundaries.
3. Have the implementation agent actually inspect outputs against sources. Record
   reviewer/model identity, source/chunk locations, severity, excerpts and
   uncertainty. Check values/signs, reporting periods, currencies/units, GAAP
   versus non-GAAP, table headers, section/speaker/Q&A continuity, page furniture,
   omissions, duplication and topic coherence.
4. Combine review with automated ordered content/span coverage, token-limit and
   lineage checks. Repeated table headers must be identified as structural
   repetition rather than counted as duplicated source evidence. Do not infer
   semantic correctness from a successful export or an aggregate LLM grade.
5. Adjust extraction/boundary settings based on exploration findings, preserve
   each before/after bundle and regression case, and rerun. After three refinement
   rounds, report unresolved material issues and a concrete follow-up instead of
   continuing an unbounded tuning loop or asserting success.
6. Freeze the recommended method and parameters before opening confirmation
   results. Report all confirmation failures. If they motivate more tuning,
   preserve those results and select a new, recorded development confirmation set.

Publish a report explaining how the outputs work in practice, where they fail,
what changed and why the chosen method is preferable. Record chunk-size
distributions, runtime, embedding calls and exact model/dependency settings.
Claims are bounded to the inspected sample; unresolved material loss prevents
promotion of the candidate to production readiness. Agent findings are auditable
engineering review, not financial ground truth or proof of market usefulness.

Research bundles belong in a new versioned location in `sentimentAI-data`, with
hash-linked delivery references in the application repository. Existing raw,
cleaned, frozen-selection and prior review artifacts remain immutable.

## Production Chunking

### FEAT-041 integration policy (author approved)

After integration review, source structure plus native semantic splitting is the
runtime default. The unchanged `processing-v2` baseline and structure-only
comparator remain explicitly selectable. Threshold 0.55 and a 96-embedding-token
minimum before semantic breaks start from FEAT-040; the configured 512-token
embedding cap counts all rendered structural metadata as well as the excerpt.
The independent scoring-tokenizer ceiling is 2,000 tokens.

Initial implementation review blocked FEAT-041 after two independent confirmation
attempts. The author subsequently accepted the two outstanding candidate-B issues
as best-effort limitations and authorized native-default promotion under
[decision 0022](0022-best-effort-chunking-acceptance.md). That decision supersedes
the additional parser/review-cycle requirement for these accepted limitations.
See [the delivery findings](../docs/FEAT_041_DELIVERY.md) for the unchanged
empirical outcomes and current acceptance disposition.

Omit only confidently identified page numbers, repeated page headers/footers and
copyright furniture from indexing/scoring. Preserve their exact source spans and
reasons in an immutable processing ledger. Substantive legal and risk disclosures
are retained. Unknown structural attribution remains explicitly unknown rather
than being guessed. Source-derived structural context is distinct from FEAT-031's
future generated descriptions. New post-confirmation fixes are a new derivation;
FEAT-040 confirmation inputs are regression cases, not independent confirmation.

FEAT-041 integrates the selected method through the existing application/adapters
boundaries. Third-party framework types stay outside domain/application models.
Retain source locations, block roles, headings and table/speaker metadata rather
than relying only on a chunk ordinal.

Record processing version, boundary model identity, thresholds, metadata policy
and tokenizer identifiers in run/chunk provenance. Use the smaller of the
embedding model's input budget and the 2,000-token scoring-chunk ceiling, accounting
for metadata. If a financial table needs splitting, preserve header/row
relationships; report an unsplittable row explicitly. Do not silently drop it.

New processing produces new immutable derivations. Existing chunk/score/prediction
history and original-byte evidence remain available. Variant-specific aggregation
and retrieval must not combine old and new derivations accidentally. Identical
inputs, cached boundary embeddings and configuration reproduce ordered chunk IDs.

## Chunk Specific Context

FEAT-031 now generates a short description **for each chunk**, targeting 50-100
generation-model tokens. It may identify the company, period, section, metric or
the passage's role where supported by that document. It is not the same generic
document summary copied onto every chunk, and is not an extra sentiment verdict.

- Use only that source document and its verified metadata; never investor text,
  other/future documents or market outcomes. A document summary may support input
  selection, but is not itself the final per-chunk description.
- Keep the original excerpt immutable and store generated context separately.
  Prompts must distinguish generated background from the passage being scored;
  the target passage remains authoritative for its score. Evidence must not quote
  generated background as though it appeared in the original document.
- Contextual indexing embeds **description + original chunk**. Contextual scoring
  passes the same description through `score_chunk(chunk, context=...)`.
- For long documents, select bounded same-document input deterministically,
  prioritizing the target passage, verified metadata, section and nearby source
  spans. Record every selected/omitted span and tokenizer measurement. Do not
  silently truncate a whole document and imply the model read it completely.
- Use temperature 0, a 500-token description completion cap and the existing
  300-token scoring completion cap. Complete generation/scoring inputs must fit
  both 15,000 tokens and the actual provider window after reserving completion
  space. Contextual embeddings also obey their own model/tokenizer budget.
- Cache context by source/chunk identity, model, prompt and input-selection
  configuration. Retain the actual description, raw/parsed response, token counts
  and failure/truncation provenance. Replays use the stored generated artifact;
  temperature 0 alone does not guarantee byte-identical model responses.
- Include generated-context identity and encoding version in vector compatibility
  checks. Different contextual inputs cannot share a supposedly compatible vector
  merely because model name and dimension are unchanged. Keep plain and contextual
  indexes/variants isolated and historically addressable.

The existing three-number chunk scoring schema is unchanged. Context descriptions
use a separately validated artifact schema. FEAT-023 and FEAT-031 must share
request-budget/failure-provenance handling instead of defining competing clients.

Reference: [Anthropic contextual retrieval](https://www.anthropic.com/news/contextual-retrieval).
Its chunk-specific contextual embeddings are distinct from a generic document
summary prepended only at scoring time; published retrieval gains are not assumed
to transfer to this corpus.

## Retrieval And Reranking

The initial approved scope is **displayed evidence**, retaining the existing
full-window scoring/aggregation workflow. Selecting a subset for scoring would
change the sentiment methodology and requires a separate approved experiment.

The API currently supplies company/date/thesis selection rather than a user
question. Use an explicit, versioned investor-independent objective, initially:

> Evidence about changes in financial performance, revenue, profitability, cash
> flow, guidance, material business risks and opportunities for this company.

Vector search supplies candidates; a separately selected and pinned local
cross-encoder scores objective/passage relevance. This is not just rewriting a
query. Retrieval relevance, LLM importance, confidence and sentiment polarity
remain separate signals. The objective must not prefer positive over negative
evidence or use free-text investor theses.

Only original evidence eligible for the selected completed prediction run may be
displayed. Enforce company, strict publication-before date, applicable windows,
source scope, processing/encoding variant and exclusions against authoritative
stored evidence. The current vector query interface cannot express all these
constraints, so define adapter filtering and authoritative post-filtering
explicitly; metadata-only company/date search is insufficient.

Record objective/model/tokenizer versions, candidate limits, similarity and
reranker scores, deduplication rules, stable tie-breaking, selected/suppressed IDs
and fallbacks. Vector/reranker failure, incompatible points or no eligible results
retain the original evidence ordering rather than making predictions fail.
Ranking changes no same-run sentiment value, confidence or aggregation input.

FEAT-033's readiness review fixes the concrete local model, objective, candidate
limits and deduplication policy using development evidence. No model is selected
by this decision. No agentic search, graph database, query-expansion LLM,
multi-query loop, late chunking or embedding fine-tuning is introduced.

## Retrieval Evaluation

FEAT-042 builds at least **24 source-linked financial questions/objectives** from
development publications before 2024-08-28, spanning all six companies and four
source types. Freeze tuning and disjoint confirmation documents and relevance
annotations before inspecting candidate ranks. Do not reuse FEAT-040 tuning
documents as independent confirmation. Annotations cite relevant **source spans**,
not only chunk IDs, because boundaries differ between variants.

Hold eligible sources, queries and context budgets fixed while comparing:

1. Current chunks, plain encoding, vector retrieval.
2. Reviewed chunks, plain encoding, vector retrieval.
3. Reviewed chunks, chunk-specific contextual encoding, vector retrieval.
4. Contextual retrieval plus the selected reranker/deduplication policy.

The vector-retrieval baseline is an evaluation harness over current chunks, not a
claim that today's runtime already retrieves evidence. Report source-span
recall and ranked relevance at limits fixed before confirmation, redundancy,
positive/negative coverage, unsupported context claims, latency and model/token
work. Include the current importance/date presentation as a reference where
applicable. Pair agent-inspected successes/failures with automated eligibility,
lineage and same-run score-invariance checks; retain annotation uncertainty and
all regressions instead of relying solely on an LLM judge.

This benchmark evaluates retrieval and context quality. It is separate from
FEAT-016's held-out market evaluation and does not establish predictive returns.
