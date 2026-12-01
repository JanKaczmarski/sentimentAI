# Chunk Context Generation

Status: Accepted implementation of the author's FEAT-031 request, 2026-12-01.

Decision 0021 governs the research method. One request describes one target
chunk in 50–100 generation-model tokens, with temperature 0 and a 500-token
completion cap. This is a target length, not a reason to fabricate extra facts.
The configured scoring provider/model also generates context. No new provider
or model is selected here. Standard remains independently selectable.

## Input selection and budgets

Use only the chunk's persisted source document and verified metadata. Validate
the excerpt and structural references against that document. Include the whole
cleaned document if the complete templated request fits; otherwise expand a
contiguous window around the target passage deterministically. Record selected
and omitted cleaned-character spans, exact input, tokenizer/chat-template identity
and measured token counts. Never omit or truncate the target excerpt. Failure to
fit it is explicit. Source publication must be strictly before the request's
as-of date. No investor text, other document or market data enters generation.

Complete requests use the actual generation-model chat template and tokenizer,
with a ceiling of min(15,000, provider context window minus completion reserve).
Ollama Llama-3 uses its explicit Llama-3 chat framing; other hosted models require
a local Hugging Face tokenizer directory with its matching chat template.
Scoring reserves 300 completion tokens. Contextual embedding input includes the
separately labelled description and the unchanged structurally rendered excerpt.
If the embedding tokenizer limit is exceeded, fail explicitly rather than drop
source text or silently truncate the description. This may require a smaller
explicit chunking budget for contextual experiments; no hidden re-chunking occurs.

## Persistence and compatibility

Context artifacts retain source/chunk identity, full request, raw/parsed output,
configuration, measured budgets and provider-reported usage. Cache keys include
source content/metadata, source chunk, prompt, actual model/tokenizer/chat-template
and input-selection configuration. First successful publication wins; failed
attempts are separate immutable artifacts and are never cache hits.

Contextual chunk derivations preserve original content and structural provenance,
reference their generated artifact separately, and receive distinct processing
and chunk identities. Plain chunks and vectors remain independently addressable.
Embedding fingerprints include the actual generated description identity.
Indexing and scoring consume that same saved description. Failures never become
synthetic successful results. Credentials stay runtime-only; raw transport
exception strings are not persisted.

## Source-grounded review

Generated descriptions are not quotations or factual ground truth. The local
review export shows source locations, exact selected input and description, with
an explicit field for unsupported claims and reviewer findings. Review uses
development sources only; it does not tune on held-out publications or prices.
FEAT-042 measures contextual factuality/retrieval quality; implementing generation
does not establish that an arbitrary generated claim is supported.
