"""Context generation is source-bound, cached and independently auditable."""

import json
from dataclasses import replace
from datetime import date

import pytest

from sentiment_system.adapters.outbound.persistence.in_memory import InMemoryContextRepository
from sentiment_system.application.use_cases.contextualize_chunks import ContextualizeChunks
from sentiment_system.application.use_cases.llm_requests import RequestBudget, StructuredOutputError
from sentiment_system.domain.chunking import ChunkProvenance
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


class Generator:
    configuration = {"provider": "fake", "model": "fake-context-v1"}

    def __init__(self):
        self.calls = []
        self.output = '{"description":"This passage reports META revenue for the first quarter."}'

    def generate(self, system, user, *, max_tokens):
        self.calls.append((system, user, max_tokens))
        return self.output, {"completion_tokens": 14}


def setup_context(*, limit=5000, embedding_limit=512):
    text = "META first quarter results.\nRevenue grew 12%.\nCash flow improved."
    document = SourceDocument("doc", "source", "META", "fixture", date(2023, 5, 1), "release", text, text)
    start = text.index("Revenue")
    chunk = DocumentChunk(
        "chunk", "doc", 0, "Revenue grew 12%.", "native-v1", ChunkProvenance(start, start + 17, "narrative")
    )
    generator, repository = Generator(), InMemoryContextRepository()
    budget = RequestBudget("fake-tokenizer", "fake-model", limit, lambda system, user: len((system + user).split()))
    contextualize = ContextualizeChunks(
        generator,
        repository,
        budget,
        embedding_count=lambda text: len(text.split()),
        embedding_tokenizer="fake-embedding-tokenizer",
        embedding_limit=embedding_limit,
    )
    return document, chunk, generator, repository, contextualize


def test_context_is_passage_specific_separate_and_replayed_from_saved_artifact():
    document, chunk, generator, repository, workflow = setup_context()
    result = workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))[0]
    assert result.content == chunk.content
    assert result.chunk_id != chunk.chunk_id
    assert result.generated_context.startswith("This passage")
    artifact = repository.get(result.context_id)
    assert artifact.source_chunk_id == chunk.chunk_id
    assert json.loads(artifact.request_json)["selected_spans"] == [[0, len(document.cleaned_content)]]
    assert generator.calls[0][2] == 500
    assert workflow.execute(document, (chunk,), as_of=date(2023, 5, 2)) == (result,)
    assert len(generator.calls) == 1


def test_context_rejects_cross_document_future_or_false_source_spans_before_provider_call():
    document, chunk, generator, _, workflow = setup_context()
    for bad_document, bad_chunk, as_of in (
        (replace(document, document_id="other"), chunk, date(2023, 5, 2)),
        (document, chunk, document.published_at),
        (document, replace(chunk, content="Invented metrics!"), date(2023, 5, 2)),
    ):
        with pytest.raises(ValueError):
            workflow.execute(bad_document, (bad_chunk,), as_of=as_of)
    assert not generator.calls


def test_bounded_input_retains_target_and_records_omitted_source_spans():
    document, chunk, generator, repository, workflow = setup_context(limit=900)
    text = document.cleaned_content + " Extra background." * 2000
    document = replace(document, raw_content=text, cleaned_content=text)
    result = workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))[0]
    request = json.loads(repository.get(result.context_id).request_json)
    assert request["omitted_spans"]
    assert request["input_tokens"] <= 400  # provider window minus 500 completion tokens
    assert chunk.content in generator.calls[0][1]
    assert request["truncated"] is True


def test_malformed_generation_is_saved_as_failure_and_never_used_as_cache_hit():
    document, chunk, generator, repository, workflow = setup_context()
    generator.output = '{"description":42}'
    with pytest.raises(StructuredOutputError):
        workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))
    failed = repository.list_for_chunk(chunk.chunk_id)
    assert len(failed) == 1 and failed[0].status == "failed"
    assert failed[0].raw_response == generator.output
    generator.output = '{"description":"Revenue discussion in META first quarter results."}'
    result = workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))[0]
    assert repository.get(result.context_id).status == "completed"
    assert len(generator.calls) == 2


def test_contextual_embedding_overflow_is_explicit_with_original_passage_intact():
    document, chunk, _, repository, workflow = setup_context(embedding_limit=4)
    with pytest.raises(ValueError, match="embedding"):
        workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))
    assert chunk.content == "Revenue grew 12%."
    assert repository.list_for_chunk(chunk.chunk_id)[0].status == "failed"


def test_changed_prompt_model_tokenizer_or_source_cannot_reuse_context_artifacts():
    document, chunk, generator, repository, workflow = setup_context()
    first = workflow.execute(document, (chunk,))[0]
    generator.configuration = {"provider": "fake", "model": "new-immutable-model"}
    second = workflow.execute(document, (chunk,))[0]
    assert first.context_id != second.context_id
    workflow._budget = replace(workflow._budget, tokenizer="another-tokenizer")
    third = workflow.execute(document, (chunk,))[0]
    assert third.context_id not in {first.context_id, second.context_id}
    assert len(repository.list_for_chunk(chunk.chunk_id)) == 3


def test_unfit_target_is_recorded_before_generation_without_truncating_it():
    document, chunk, generator, repository, workflow = setup_context(limit=501)
    with pytest.raises(StructuredOutputError, match="target passage"):
        workflow.execute(document, (chunk,))
    assert not generator.calls
    artifact = repository.list_for_chunk(chunk.chunk_id)[0]
    assert artifact.status == "failed"
    assert chunk.content in json.loads(artifact.request_json)["user"]


def test_review_records_unsupported_claims_separately_from_original_evidence():
    from sentiment_system.application.use_cases.review_chunk_context import review_packet

    document, chunk, generator, repository, workflow = setup_context()
    generator.output = '{"description":"Revenue doubled in 2029."}'
    result = workflow.execute(document, (chunk,))[0]
    packet = review_packet(
        repository.get(result.context_id),
        document,
        reviewer="test reviewer",
        unsupported_claims=("doubled", "2029"),
        findings="Period and magnitude are unsupported.",
    )
    assert packet["unsupported_claims"] == ["doubled", "2029"]
    assert packet["original_excerpt"] == chunk.content
    assert packet["review_status"] == "reviewed"


def test_source_selection_accounts_for_structural_references_outside_local_window():
    from sentiment_system.domain.chunking import SourceReference

    document, chunk, _, repository, workflow = setup_context(limit=900)
    text = "Financial results\n" + "Long unrelated background. " * 1000 + chunk.content + " End." * 1000
    document = replace(document, raw_content=text, cleaned_content=text)
    start = text.index(chunk.content)
    chunk = replace(
        chunk,
        provenance=ChunkProvenance(
            start, start + len(chunk.content), "narrative", (SourceReference(0, 17, "heading", text[:17]),)
        ),
    )
    result = workflow.execute(document, (chunk,))[0]
    request = json.loads(repository.get(result.context_id).request_json)
    assert request["selected_spans"][0] == [0, 17]
    assert all(not (left < 17 and right > 0) for left, right in request["omitted_spans"])


@pytest.mark.parametrize(
    "raw", ['{"description":"one","description":"two"}', '{"description":NaN}', '["not an object"]']
)
def test_ambiguous_context_schemas_are_rejected_with_raw_failure_evidence(raw):
    document, chunk, generator, repository, workflow = setup_context()
    generator.output = raw
    with pytest.raises(StructuredOutputError):
        workflow.execute(document, (chunk,))
    assert repository.list_for_chunk(chunk.chunk_id)[0].raw_response == raw
