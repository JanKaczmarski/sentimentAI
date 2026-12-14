# Financial Evidence Ranking

Status: Accepted implementation configuration for the author's FEAT-033 request,
2026-12-01. Decision 0021 governs the method; the author approved the explained
automatic-objective, cosine-search, local-reranking and display-only workflow.

## Fixed configuration

- Objective `financial-evidence-v1`: "Evidence about changes in financial
  performance, revenue, profitability, cash flow, guidance, material business
  risks and opportunities for {canonical company ticker}." No investor free text,
  market outcomes, or later publications enter the objective.
- Retrieve at most 64 candidates, display at most 10. These are conservative
  bounded-work engineering settings, not held-out-tuned optima. Changing them
  creates a different recorded presentation configuration.
- Use `cross-encoder/ms-marco-MiniLM-L6-v2`, immutable revision
  `233902d25c440f23af6f7d6e94d2946bac0bee0a`, through the existing
  sentence-transformers dependency. CPU inference, raw logits (not polarity or
  probabilities), batch size 8, 512 complete query/passage tokens. Provision the
  pinned files explicitly; prediction requests never download models or enable
  remote model code. Verify file hashes, including weights and tokenizer.
- Rerank the original structurally rendered passage, not a generated claim.
  Contextual vectors still use FEAT-031's saved description plus passage. Count
  each complete pair with the actual reranker tokenizer. An over-limit pair
  causes a recorded fallback for the whole presentation, not hidden truncation.
- Sort by descending reranker score, descending vector score, then chunk ID.
  Suppress only whitespace-normalized identical original structured passages
  published on the same date, including their verbatim source headers/units.
  Identical table-row excerpts with different structural background stay separate.
  This conservative initial duplicate rule deliberately retains
  paraphrases and passages with different figures, periods, signs or negation;
  no fuzzy semantic threshold is inferred from this small readiness check.

## Authority, compatibility and fallback

Only the selected completed run's evidence from the actual personalization
windows is eligible. Intersect with stored chunks/documents, exact run scores,
run source-lineage membership, strict publication-before and processing/context
identity. Supply eligible IDs and date/variant constraints to vector search
before top-k, then independently verify returned matches and embedding
fingerprints. Ignore mutable vector exclusion flags: same-run stored evidence
and scores determine historical eligibility. A later exclusion cannot erase an
earlier prediction's explanation.

The query uses the configured embedding provider only when its configuration
matches the selected run. Stored point fingerprints must match that exact
encoding, including saved context identity. Legacy unverifiable runs/points,
embedding/vector/reranker failure, overflow and no eligible candidates retain the
existing evidence order and record a stable fallback reason. Infrastructure
exception messages are not saved. Failures saving authoritative prediction
history remain explicit rather than pretending persistence succeeded.

## Immutable presentation and API

Keep snapshots, source excerpts, scores, weights and confidence untouched.
Store the complete ranking artifact in the prediction's existing JSON
`run_metadata.evidence_ranking`, including original IDs, eligibility/configuration,
candidate scores, suppressed IDs/reasons, final IDs and fallback. Its SHA-256
identity participates in a ranked prediction's ID. Historical unranked IDs stay
unchanged. Different configurations, outcomes or fallbacks cannot overwrite an
earlier evidence presentation. History returns the saved ordering/artifact,
without rerunning retrieval. Existing JSON storage suffices; no SQL migration is
needed. This additive contract requires domain identity and bootstrap wiring as
well as the application/adapter layers listed in the original specification.

## Bounded readiness evidence

The implementation agent ran the real pinned safetensors model offline under
Python 3.13 and the installed sentence-transformers, then inspected 42 source
windows from the earliest frozen development publication for each of
META/CRM/V/DIS/WHR/T. The corpus manifest hash was
`e79cd741a308bbb5aebea4da845e05a8df0c6acaa26e4a206073644935f6a16b`.
Each source was published before 2024-08-28. Selection was the first 650 source
characters plus six 650-character windows beginning 70 characters before the
first distinct matches of revenue/cash flow/operating income/risk/profit.
These are inspection windows, not a replacement production chunking method.

| Company | Source / date | Inspected outcome |
|---|---|---|
| META | FY2021 Q3 transcript / 2021-10-25 | Revenue-headwind passage ranked above introductory remarks; operating-profit investment passage ranked low, a relevance limitation. |
| CRM | 0001108524-21-000047 / 2021-08-27 | Financial-statement windows ranked above the filing cover; broad objective did not reliably prioritize the earnings table. |
| V | FY2021 Q4 transcript / 2021-10-26 | Value-added-services revenue passage ranked above participant roster; product-risk terminology is a potential distractor. |
| DIS | FY2021 Q4 transcript / 2021-11-10 | Negative cable-revenue explanation ranked above the opening remarks; park operating-income growth remained lower. |
| WHR | 0000106640-21-000141 / 2021-10-21 | Earnings guidance/cash-flow passage ranked highest; detailed tables ranked lower than narrative. |
| T | FY2021 Q3 transcript / 2021-10-21 | Free-cash-flow/EPS guidance ranked highest, above opening copyright material. |

Measured complete pairs: 144–277 tokens; seven-pair batches took approximately
0.036–0.115 seconds after model load on this machine. All scores were finite
raw logits, often negative; there is no absolute relevance cutoff. Review found
both positive and negative financial passages and substantial overlapping source
windows, motivating conservative duplicate handling and explicit score logging.
The model is suitable for a bounded, fallible first implementation, not certified
financial relevance or improved retrieval quality. FEAT-042 must retain these
limitations and conduct independent development-only ablations/confirmation.

Pinned weights SHA-256:
`821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae`.
Pinned tokenizer.json SHA-256:
`d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`.
The download used the operating system trust store with certificate verification;
no TLS bypass, application dependency change, or held-out market inspection.

The repeatable export is retained outside the application repository at
`sentimentAI-data/data/extraction_reviews/feat033-readiness-v1/readiness.json`,
SHA-256 `5d084599a60126a93f5d360b834fb57108695090b3ec93e308d2500b0bcb6551`.
That new bundle includes the exact probe script, source-linked excerpts/offsets,
model-file/dependency identities, actual pair counts and scores. Reproduce in a
new output directory with `scripts.probe_evidence_reranker`; the command refuses
to overwrite an existing bundle. Export is distinct from the inspected findings
above and from FEAT-042's independent annotations/confirmation.
