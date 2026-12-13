"""Research chunking must preserve source text and freeze independent samples."""

import pytest

from sentiment_system.application.use_cases.chunking_comparison import (
    build_chunks,
    coverage,
    sample_records,
    structural_blocks,
)


def test_sample_has_independent_balanced_sets_and_no_held_out_records():
    records = [
        {"company": company, "document_type": kind, "published_at": date, "record_id": f"{company}:{kind}:{date}"}
        for company in ("META", "CRM", "V", "DIS", "WHR", "T")
        for kind in ("10-K", "10-Q", "earnings_release", "earnings_call_transcript")
        for date in ("2022-01-01", "2023-01-01", "2024-01-01", "2025-01-01")
    ]
    first = sample_records(records)
    assert first == sample_records(list(reversed(records)))
    assert len(first["exploration"]) == 36
    assert len(first["confirmation"]) == 12
    assert not {r["record_id"] for r in first["exploration"]} & {r["record_id"] for r in first["confirmation"]}
    assert all(r["published_at"] < "2024-08-28" for rows in first.values() for r in rows)
    assert {r["company"] for r in first["confirmation"]} == {"META", "CRM", "V", "DIS", "WHR", "T"}


def test_shortage_is_explicit_instead_of_changing_the_sample():
    with pytest.raises(ValueError, match="insufficient"):
        sample_records([])


def test_blocks_retain_every_character_and_do_not_mix_tables_and_narrative():
    source = "RESULTS\n\nRevenue increased. Costs declined.\n\nMetric\t2023\t2022\nSales\t100\t90\n\nOUTLOOK\n\nDemand weakened."
    blocks = structural_blocks(source)
    assert "".join(source[b.start : b.end] for b in blocks) == source
    assert any(b.kind == "table" and "Sales" in source[b.start : b.end] for b in blocks)
    assert any(b.heading == "OUTLOOK" for b in blocks)
    chunks = build_chunks(source, blocks, count=lambda text: len(text.split()), maximum=16)
    assert coverage(source, chunks)["complete"]
    assert all(chunk.end > chunk.start for chunk in chunks)


def test_semantic_boundaries_stay_contiguous_and_preserve_negations_numbers():
    source = "Revenue did not rise. Margin was -3.2%.\n\nCash fell $20 million. Demand improved."
    blocks = structural_blocks(source)
    chunks = build_chunks(source, blocks, count=lambda text: len(text.split()), maximum=8, boundary=lambda a, b: True)
    assert coverage(source, chunks)["complete"]
    assert "".join(source[c.start : c.end] for c in chunks) == source
    assert all(len(source[c.start : c.end].split()) <= 8 for c in chunks)


def test_oversized_atomic_table_row_is_reported_without_silent_loss():
    source = "Metric\t2023\t2022\nSales\t" + "123 " * 20
    chunks = build_chunks(source, structural_blocks(source), count=lambda text: len(text.split()), maximum=5)
    assert coverage(source, chunks)["complete"]
    assert any("oversize_table_row" in chunk.issues for chunk in chunks)


def test_review_regression_narrative_with_dates_is_not_a_table():
    text = "Beginning on March 20, 2018, multiple lawsuits were filed. " * 100
    blocks = structural_blocks(text)
    assert all(block.kind == "text" for block in blocks)
    chunks = build_chunks(text, blocks, count=lambda s: len(s.split()), maximum=64)
    assert max(len(text[s.start : s.end].split()) for s in chunks) <= 64


def test_review_regression_table_rows_and_headings_do_not_become_tiny_separate_chunks():
    text = "RESULTS\n\n2024 2023\n\nRevenue $ 36,455 $ 28,645\n\nCost of revenue 6,640 6,108\n\n"
    blocks = structural_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].kind == "table"
    assert blocks[0].heading == "RESULTS"


def test_review_regression_speaker_name_and_initial_stay_with_the_turn():
    text = "Amy E. Weaver\nChief Financial Officer\nRevenue rose. Costs fell.\n\nMarc Benioff\nChief Executive Officer\nDemand improved."
    blocks = structural_blocks(text, transcript=True)
    assert len(blocks) == 2
    assert text[blocks[0].start : blocks[0].end].startswith("Amy E. Weaver")
    chunks = build_chunks(text, blocks, count=lambda s: len(s.split()), maximum=64)
    assert len(chunks) == 2
