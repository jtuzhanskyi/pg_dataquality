# Phase 0 Research: Negative Test Dataset for Quality Gate Validation

No unresolved `NEEDS CLARIFICATION` markers came out of `spec.md`. This phase records the
design decisions made from the existing codebase, including a mid-implementation pivot (see
final section) narrowing scope to `lawyer_batch_suite`'s reference-embedding check specifically.

## Decision: Which rule violations to construct, and how many

- **Decision**: Build four wrong-record categories against `lawyer_batch_suite`
  (`src/quality/run_batch_checks.py`), spreading the default 25 wrong records across them
  (~6–7 each):
  1. `invalid_title` — `expect_column_values_to_be_in_set` on `title` (structural, for
     comparison against the embedding-focused categories below).
  2. `name_reference_mismatch` — `expect_column_embedding_to_match_reference_set` on `name`.
  3. `firm_name_reference_mismatch` — same check on `firm_name`.
  4. `practice_area_reference_mismatch` — same check on `practice_areas`.
- **Rationale**: The user's actual interest is `lawyer_batch_suite`'s
  `expect_column_embedding_to_match_reference_set` check (one per embedded column), not
  `lawyer_suite`'s structural/similarity checks (out of scope per spec Assumptions). Three
  different embedded columns are exercised, rather than just one, to demonstrate the check
  fails consistently across columns, not as a fluke of one column's reference bucket shape.
- **Alternatives considered**:
  - *Malformed email* / *near-duplicate name within firm* (both meaningful only for
    `lawyer_suite`, which has no analogue expectation in `lawyer_batch_suite`) — dropped after
    the scope pivot; `lawyer_batch_suite` has no email-format check, and an exact-duplicate
    name is still a *real* name, so it would embed close to the reference corpus and pass the
    reference-match check, making it useless for this suite's purposes.
  - *Null required field* — still rejected for the reason recorded before the pivot: every
    column checked by `expect_column_values_to_not_be_null` is `NOT NULL` at the database level
    (`sql/001_init_schema.sql`), so it can't be exercised via a normal insert.

## Decision: How to reliably trigger `expect_column_embedding_to_match_reference_set`

- **Decision**: For each targeted column (`name`, `firm_name`, `practice_areas`), use a small
  pool of deliberately non-sequitur phrases (silly, semantically unrelated sentences/strings —
  see `NAME_MISMATCH_PHRASES`/`FIRM_NAME_MISMATCH_PHRASES`/`PRACTICE_AREA_MISMATCH_PHRASES` in
  `src/generate_negative_dataset.py`), each empirically verified against the live
  `legal.lawyer_embedding` reference bucket to sit at cosine distance > 0.7 (the check's
  `REFERENCE_DISTANCE_THRESHOLD`, `src/quality/reference_checks.py`) from *every* reference
  embedding for that `field_name`, with a comfortable safety margin (measured ~0.78–0.97,
  not right at the 0.70 boundary).
- **Rationale**: Empirical testing (not guesswork) was necessary because intuition was
  unreliable here: e.g. an out-of-domain-but-still-plausible phrase like "Underwater Basket
  Weaving Disputes" measured only ~0.74 distance for `practice_areas` — too close to the
  threshold to be a robust test fixture — while a plainly unrelated English sentence like "The
  quick brown fox jumps over the lazy dog 88888" measured ~0.85–0.95 depending on which
  reference-bucket rows happened to be sampled. A second empirical trap: repeating the *exact
  same* phrase across multiple wrong records for one column measurably pulls that column's
  batch centroid/reference-bucket statistics toward it in some checks (observed while this
  feature still also targeted `lawyer_suite`'s centroid-outlier check) — using a small *pool* of
  distinct phrases per column, cycled by index, avoids that self-defeating effect and is more
  representative of real-world semantic drift (many different bad values, not one repeated one).
- **Alternatives considered**: A single fixed nonsense string per column — rejected after
  measurement showed some single strings landed too close to the 0.70 boundary to be reliable
  across reference-bucket sampling variance; a rotating pool of pre-verified phrases is more
  robust than any one hand-picked value.

## Decision: How to identify/tag inserted rows for later cleanup (FR-006)

- **Decision**: Prefix every generated record's `name` (good and wrong alike) with a fixed,
  configurable tag (default `"[NEGTEST]"`), and rewrite every generated email's domain to a
  fixed marker domain (default `negtest.pgquality.local`). Cleanup matches on the `name` prefix
  (`name LIKE '[NEGTEST]%'`), since `name` is applied unconditionally to every inserted row
  regardless of which field a given wrong record deliberately breaks (including
  `name_reference_mismatch` records, whose `name` *is* the corrupted field but which still
  carries the `[NEGTEST]` prefix ahead of the nonsense phrase, so cleanup still matches it).
- **Rationale**: Using an existing, always-populated column avoids adding a schema column
  (which Constitution Principle IV requires be justified by a real-world analogue, and a "test
  marker" column has none) while still satisfying FR-006.
- **Alternatives considered**: A new `is_synthetic_test`/`test_tag` column — rejected as an
  unjustified schema change for a need fully served by tagging an existing free-text column.

## Decision: How to record which "wrong" record maps to which violation (FR-003)

- **Decision**: Write a JSON manifest (`gx/uncommitted/negative_dataset_manifest.json`) listing,
  for every wrong record, its `email`, `name`, `firm_name`, `violation_type`, and
  `expected_expectation_type`; plus a summary count of good/wrong records and the seed used.
- **Rationale**: No existing entity in `legal.lawyer` has a free slot for this metadata without
  a schema change, and a manifest file is the simplest way to make wrong-record intent
  inspectable/diffable against a checkpoint run's output.

## Decision: Reuse vs. duplicate the existing synthetic-data generation logic

- **Decision**: Import and call `src.generate_synthetic_data.build_record` for the "good"
  records and as the base for every wrong record (overwriting only the one field the category
  targets), rather than duplicating field-population logic.
- **Rationale**: Constitution Principle IV / single source of truth for value pools in
  `src/config.py` — guarantees "good" records (and the untouched fields of "wrong" records)
  stay in lockstep with the real generator, with zero duplicated logic to drift.

## Decision: Relationship to the embedding pipeline

- **Decision**: This feature's script inserts rows only; it does not call
  `src.generate_embeddings`. The quickstart documents running `src.generate_embeddings`
  afterward as a required, separate step before `expect_column_embedding_to_match_reference_set`
  can surface any failure at all (it operates on `legal.lawyer_with_embeddings`, joining
  `legal.lawyer` to `legal.lawyer_embedding_row`).
- **Rationale**: Matches existing project convention (e.g.
  `specs/004-reference-embedding-integrity/quickstart.md`'s prerequisites) of treating embedding
  generation as a distinct pipeline stage, not something bundled into data generation.

## Mid-implementation scope pivot (recorded for traceability)

The feature was originally implemented against `lawyer_suite` (`run_checks.py`) with four
different categories: `malformed_email`, `invalid_title`, `near_duplicate_name`, and
`practice_area_outlier` (a centroid-distance check unique to that suite). After that version was
validated working end-to-end, the user clarified they are "mostly interested in the
`lawyer_batch_suite` check for embedding" and that `lawyer_suite` "can be removed" as a target.
The implementation was revised to the four categories described above, all either structural or
reference-embedding checks present in `lawyer_batch_suite`; `malformed_email` and
`near_duplicate_name` were dropped since neither has a `lawyer_batch_suite` analogue that they
usefully exercise. `spec.md`/`data-model.md`/`quickstart.md` were updated to match.
