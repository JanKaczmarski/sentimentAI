"""Production chunking preserves quotations, structure, budgets and immutable lineage."""

from dataclasses import replace
from datetime import date

import pytest

from sentiment_system.adapters.outbound.persistence.in_memory import InMemoryChunkDerivationRepository
from sentiment_system.adapters.outbound.sources.structure import source_structure
from sentiment_system.application.use_cases.reviewed_chunking import ChunkingConfig, StructureAwareChunker
from sentiment_system.domain.documents import SourceDocument


class Embeddings:
    dimension = 2

    def __init__(self):
        self.calls = []

    def embed(self, text):
        self.calls.append(text)
        return (1.0, 0.0) if "Revenue" in text else (0.0, 1.0)


def document(text, kind="earnings_call_transcript", raw=None):
    return SourceDocument("doc", "source", "META", "fixture", date(2023, 1, 1), kind, raw or text, text)


def chunker(*, maximum=80, scoring_maximum=2000, config=None, repository=None, embeddings=None):
    repository = repository or InMemoryChunkDerivationRepository()
    return StructureAwareChunker(
        config or ChunkingConfig("native", "embed-pinned", "embed-tok", "score-tok", maximum, scoring_maximum),
        embedding_count=lambda text: len(text.split()),
        scoring_count=lambda text: len(text),
        structure=source_structure,
        embeddings=embeddings or Embeddings(),
        repository=repository,
    )


def test_transcript_formats_and_false_headings_preserve_speaker_turns():
    text = (
        "Deborah Crawford, VP, Investor Relations\nWelcome.\n\n"
        "Mark Zuckerberg, CEO\nRevenue grew. ESPN+. Growth continued.\n\n"
        "Christine McCarthy – Senior Executive Vice President and Chief Financial Officer, The Walt Disney Company\n"
        "Margins improved. Galaxy: this is a product, not a speaker.\n\n"
        "QUESTION AND ANSWER SECTION\nJane Doe\nAnalyst, Bank\nHow is demand?\n"
        "Mark Zuckerberg, CEO\nDemand is stable."
    )
    chunks = chunker().chunk(document(text))

    def by_content(phrase):
        return next(c for c in chunks if phrase in c.content)

    assert by_content("Revenue").provenance.speaker == "Mark Zuckerberg"
    assert by_content("Galaxy:").provenance.speaker == "Christine McCarthy"
    assert by_content("Galaxy:").provenance.heading != "ESPN+."
    assert by_content("How is demand?").provenance.speaker == "Jane Doe"
    assert by_content("How is demand?").provenance.qa_id == by_content("Demand is stable.").provenance.qa_id
    assert all(c.content == text[c.provenance.start : c.provenance.end] for c in chunks)


def test_furniture_omissions_have_a_complete_ledger_and_do_not_join_distant_spans():
    text = "Mark Zuckerberg, CEO\nRevenue grew.\nPage 4\nCopyright © 2023 FactSet CallStreet, LLC\nCosts fell.\n"
    repository = InMemoryChunkDerivationRepository()
    service = chunker(repository=repository)
    chunks = service.chunk(document(text))
    assert not any("Page 4" in c.model_input or "Copyright" in c.model_input for c in chunks)
    assert not any("Revenue" in c.content and "Costs" in c.content for c in chunks)
    derivation = repository.get("doc", service.processing_config_version)
    assert "".join(text[s.start : s.end] for s in derivation.spans) == text
    assert any(s.reason == "page_number" for s in derivation.spans)
    assert any(s.reason == "copyright" for s in derivation.spans)
    assert not any(not c.content.strip() for c in chunks)


def test_table_continuations_repeat_complete_source_headers_and_units_within_both_budgets():
    rows = "".join(f"<tr><td>Metric {i}</td><td>({100+i})</td><td>{90+i}</td></tr>" for i in range(12))
    raw = (
        "<h2>RESULTS</h2><p>Dollars in millions</p><table><tr><th>Metric</th><th>2023</th><th>2022</th></tr>"
        + rows
        + "</table>"
    )
    text = "RESULTS\n\nDollars in millions\n\nMetric 2023 2022\n\n" + "\n\n".join(
        f"Metric {i} ({100+i}) {90+i}" for i in range(12)
    )
    source = replace(document(text, "10-Q", raw), source="sec")
    chunks = chunker(maximum=30, scoring_maximum=230).chunk(source)
    tables = [c for c in chunks if c.provenance.role == "financial_table"]
    assert len(tables) > 1
    assert all(
        "2023" in c.model_input and "2022" in c.model_input and "Dollars in millions" in c.model_input for c in tables
    )
    assert all(len(c.model_input.split()) <= 30 and len(c.model_input) <= 230 for c in chunks)
    assert all(c.content == text[c.provenance.start : c.provenance.end] for c in chunks)


def test_unsplittable_table_row_fails_instead_of_truncating():
    text = "Metric\t2023\t2022\nRevenue\t" + "123 " * 100
    with pytest.raises(ValueError, match="unsplittable_table_row"):
        chunker(maximum=20).chunk(document(text, "10-Q"))


def test_replay_reuses_boundary_vectors_and_configuration_changes_create_new_ids():
    source = document("Revenue increased. " * 80 + "Costs fell. " * 80)
    repository, embeddings = InMemoryChunkDerivationRepository(), Embeddings()
    service = chunker(repository=repository, embeddings=embeddings, maximum=180)
    first = service.chunk(source)
    assert embeddings.calls
    embeddings.calls.clear()
    assert chunker(repository=repository, embeddings=embeddings, maximum=180).chunk(source) == first
    assert not embeddings.calls
    second = chunker(
        config=replace(service.config, boundary_model="other-pinned"), repository=repository, embeddings=embeddings
    ).chunk(source)
    assert embeddings.calls
    assert {c.chunk_id for c in first}.isdisjoint(c.chunk_id for c in second)


def test_scoring_budget_is_independent_and_metadata_cannot_silently_overflow():
    source = document("Revenue " + "abcdefghij " * 50, "release")
    chunks = chunker(maximum=100, scoring_maximum=80).chunk(source)
    assert all(len(c.model_input) <= 80 for c in chunks)
    assert len(chunks) > 1


def test_legal_risk_text_is_not_furniture_and_ambiguous_names_are_not_fabricated():
    text = "LEGAL RISKS\nOur copyright litigation may materially affect revenue.\nGalaxy: demand is uncertain."
    chunks = chunker().chunk(document(text))
    assert any("litigation" in c.content for c in chunks)
    assert all(not c.provenance.speaker for c in chunks)


def test_real_review_blank_html_rows_and_role_lines_are_not_mapping_or_speaker_failures():
    raw = "<table><tr><th>Metric</th><th>2023</th><th>2022</th></tr><tr><td></td></tr><tr><td>Revenue</td><td>100</td><td>90</td></tr></table>"
    source = replace(document("Metric 2023 2022\n\nRevenue 100 90", "10-Q", raw), source="sec")
    assert chunker().chunk(source)
    text = "Jennifer Como\nVice President, Investor Relations, Visa, Inc.\nWelcome.\nAlfred F. Kelly, Jr.\nChairman & Chief Executive Officer, Visa, Inc.\nRevenue grew."
    chunks = chunker().chunk(document(text))
    assert {c.provenance.speaker for c in chunks} == {"Jennifer Como", "Alfred F. Kelly, Jr."}


def test_real_review_caret_transcript_and_refinitiv_furniture():
    text = (
        "Corporate Speakers:\n• Marc Benioff; Salesforce; Chairman & CEO\n"
        "PRESENTATION\nMarc Benioff^ Revenue grew.\n\n"
        "REFINITIV STREETEVENTS | www.refinitiv.com | Contact Us\n"
        "©2022 Refinitiv. All rights reserved. Republication is prohibited.\n"
        "consent of Refinitiv. 'Refinitiv' and the Refinitiv logo are registered trademarks.\n"
        "Costs fell.\n"
    )
    chunks = chunker().chunk(document(text))
    assert next(c for c in chunks if "Revenue grew." in c.content).provenance.speaker == "Marc Benioff"
    assert all("All rights reserved" not in c.model_input for c in chunks)
    assert not any(c.provenance.speaker in {"Corporate Speakers", "Senior Vice President"} for c in chunks)


def test_real_review_layout_table_is_not_an_atomic_financial_row_and_management_exits_roster():
    paragraph = "Our 2023 results are subject to risks in 2024. " * 20
    raw = "<table><tr><td>Forward-looking statements 2023 2024</td></tr><tr><td>" + paragraph + "</td></tr></table>"
    source = replace(
        document("Forward-looking statements 2023 2024\n\n" + paragraph, "earnings_release", raw), source="sec"
    )
    chunks = chunker(maximum=100).chunk(source)
    assert len(chunks) > 1 and all(c.provenance.role == "layout_table" for c in chunks)
    text = "CORPORATE PARTICIPANTS\nJennifer Como\nVice President, Investor Relations\nMANAGEMENT DISCUSSION SECTION\nJennifer Como\nVice President, Investor Relations\nWelcome.\nAlfred F. Kelly, Jr.\nChairman & Chief Executive Officer\nA quick summary of Q4 results."
    chunks = chunker().chunk(document(text))
    assert next(c for c in chunks if "A quick summary" in c.content).provenance.speaker == "Alfred F. Kelly, Jr."


def test_semantic_break_does_not_detach_an_explicit_anaphoric_continuation():
    text = "Revenue " * 100 + "declined in an economic downturn. It's always hard to predict these cycles."
    chunks = chunker(maximum=180).chunk(document(text, "release"))
    assert any("economic downturn" in c.content and "It's always" in c.content for c in chunks)


def test_structure_only_uses_no_boundary_embeddings():
    embeddings = Embeddings()
    config = ChunkingConfig("structure", "pinned", "embedding", "scoring", 180)
    chunks = chunker(config=config, embeddings=embeddings).chunk(document("Revenue grew. " * 150))
    assert len(chunks) > 1 and not embeddings.calls


def test_inline_operator_turn_does_not_inherit_the_preceding_executive():
    text = "Mark Zuckerberg, CEO\nRevenue grew.\nOperator: Our next question comes from Jane."
    chunks = chunker().chunk(document(text))
    assert next(c for c in chunks if "Our next question" in c.content).provenance.speaker == "Operator"


def test_narrative_layout_rows_do_not_become_unbounded_repeated_headers():
    paragraph = "On May 8, 2024, we completed the acquisition. " * 12
    raw = (
        "<table><tr><td>•</td><td>"
        + paragraph
        + "</td></tr><tr><td>•</td><td>On June 25, 2024, litigation continued.</td></tr></table>"
    )
    text = "• " + paragraph + "\n\n• On June 25, 2024, litigation continued."
    source = replace(document(text, "earnings_release", raw), source="sec")
    chunks = chunker(maximum=100).chunk(source)
    assert len(chunks) > 1
    assert all(c.provenance.role == "layout_table" for c in chunks)
    assert all(len(c.model_input.split()) <= 100 for c in chunks)


def test_continuation_group_changes_from_costs_to_eps_instead_of_inheriting_stale_context():
    raw = "<table><tr><th>Metric</th><th>2023</th><th>2022</th></tr><tr><td>Costs and expenses:</td><td></td><td></td></tr><tr><td>Cost</td><td>100</td><td>90</td></tr><tr><td>Earnings per share:</td><td></td><td></td></tr><tr><td>Diluted</td><td>1.43</td><td>(0.25)</td></tr></table>"
    text = "Metric 2023 2022\n\nCosts and expenses:\n\nCost 100 90\n\nEarnings per share:\n\nDiluted 1.43 (0.25)"
    source = replace(document(text, "10-Q", raw), source="sec")
    blocks = source_structure(source)
    groups = next(b.row_groups for b in blocks if b.role == "financial_table")
    assert groups[-1].text == "Earnings per share:"


def test_candidate_a_confirmation_regressions_colon_section_and_narrative_acronym():
    text = "CORPORATE SPEAKERS:\nMarc Benioff\nChairman & CEO\nPRESENTATION:\nMarc Benioff^ Revenue grew.\nHotstar ARPU.\n\nBob Chapek – Chief Executive Officer\nDemand improved."
    chunks = chunker().chunk(document(text))
    assert next(c for c in chunks if "Revenue grew." in c.content).provenance.speaker == "Marc Benioff"
    assert all(c.provenance.speaker != "Hotstar ARPU." for c in chunks)
