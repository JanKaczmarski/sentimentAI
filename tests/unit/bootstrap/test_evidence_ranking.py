"""Explicit ranking configuration cannot create unbounded work or hidden modes."""

import pytest

from sentiment_system.bootstrap.evidence_ranking import EvidenceRankingConfig


def test_default_and_explicit_disabled_ranking_configuration():
    assert EvidenceRankingConfig.from_env({}) == EvidenceRankingConfig()
    assert EvidenceRankingConfig.from_env({"EVIDENCE_RANKING": "disabled"}).enabled is False


@pytest.mark.parametrize(
    "values",
    (
        {"EVIDENCE_RANKING": "unknown"},
        {"EVIDENCE_CANDIDATE_LIMIT": "0"},
        {"EVIDENCE_CANDIDATE_LIMIT": "257"},
        {"EVIDENCE_DISPLAY_LIMIT": "65"},
        {"EVIDENCE_DISPLAY_LIMIT": "-1"},
        {"EVIDENCE_DISPLAY_LIMIT": "not an integer"},
    ),
)
def test_invalid_ranking_configuration_is_explicit(values):
    with pytest.raises(ValueError):
        EvidenceRankingConfig.from_env(values)
