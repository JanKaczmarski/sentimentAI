# Best-Effort Structure-Aware Chunking Acceptance

**Status:** Accepted (explicit author clarification and instruction to proceed)

**Date:** 2026-12-01

## Decision

FEAT-041 delivers a modest, general-purpose refinement based on the cached
financial documents. Occasional structural recognition mistakes are acceptable;
perfect per-company extraction and company-specific parser exceptions are not
acceptance requirements.

The author reviewed the two outstanding candidate-B issues and accepted them as
documented limitations:

1. Salesforce FY2024 Q1's word-per-line cleaned transcript does not reliably
   recover financial speaker turns; only Operator is recognized. Its source text
   and observed attribution limitation remain recorded.
2. AT&T's 2024 10-K has a row plus retained header context that exceeds the
   configured token budget. The existing explicit failure remains the approved
   response, including the possibility of failing a company ingestion/batch
   attempt. Required financial context is not silently truncated, the source is
   not silently excluded, and the token ceiling is not raised.

This resolves the release blockers recorded at checkpoint `346a5e4`. It supersedes
decision 0021's requirement for another parser/review cycle to resolve these two
particular issues before native-default promotion. The author explicitly
instructed implementation to continue after these consequences were explained.

## Delivery Policy

- Promote the existing `structure-native-v2` native variant to the runtime,
  example-environment and Compose default. Keep `baseline` and `structure`
  explicitly selectable.
- AC-1 requires shared, versioned **best-effort** structural processing with
  traceable source locations and recorded limitations. It does not certify
  perfect speaker recognition across all source formats.
- AC-2 retains its explicit oversized-row failure option. Measured embedding and
  scoring limits, original evidence and failure diagnostics remain mandatory.
- Preserve the parser, model settings, derivation identities and both sealed
  research bundles. No additional confirmation selection or parser tuning is
  required for this default/configuration change.
- Previously observed confirmation failures remain failures in the historical
  findings. Their acceptance as limitations is an author decision, not a new
  empirical success or a claim of universal chunk quality.
- Complete the ordinary software, storage, artifact and configuration checks,
  then commit/push the feature for human review targeting `develop`.

Corpus membership, original/cleaned artifacts, publication split, aggregation,
personalization and held-out evaluation methodology are unchanged. This decision
does not assert retrieval accuracy, improved sentiment quality or market returns.
