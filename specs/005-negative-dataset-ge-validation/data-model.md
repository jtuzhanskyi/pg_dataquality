# Phase 1 Data Model: Negative Test Dataset for Quality Gate Validation

No schema changes are introduced by this feature (Constitution Principle IV — no new column
has a real-world analogue). This document describes the existing entities the dataset targets,
plus the new generated-artifact "entities" (a manifest file, not tables).

## Existing entities (unmodified)

### `legal.lawyer`
Target table for inserts. Relevant columns for this feature (see `sql/001_init_schema.sql`,
`src/config.COLUMNS`):
- `name` (`TEXT NOT NULL`) — carries the `[NEGTEST]` tag prefix on every generated row; also
  the corrupted field for `name_reference_mismatch` wrong records (prefix + nonsense phrase).
- `email` (`TEXT NOT NULL UNIQUE`) — carries the `@negtest.pgquality.local` domain marker on
  every generated row.
- `title` (`TEXT NOT NULL`) — corrupted (out-of-set value) for `invalid_title` wrong records.
- `firm_name` (`TEXT NOT NULL`) — corrupted (nonsense phrase) for `firm_name_reference_mismatch`
  wrong records.
- `practice_areas` (`TEXT[] NOT NULL`) — corrupted (nonsense phrase) for
  `practice_area_reference_mismatch` wrong records.
- All other columns are populated exactly as `src.generate_synthetic_data.build_record`
  produces them, for both good and wrong records, unless that record's category specifically
  corrupts one of the columns above.

### `legal.lawyer_embedding` (existing) — the curated reference corpus
Read (not written) by this feature's validation flow. `expect_column_embedding_to_match_
reference_set` (used by `lawyer_batch_suite`) checks each row's embedding for a given column
against every embedding in this table with matching `field_name`, failing when the row's
embedding is farther than `REFERENCE_DISTANCE_THRESHOLD` (0.7 cosine distance,
`src/quality/reference_checks.py`) from all of them. This feature's wrong-record phrases are
chosen specifically to sit beyond that threshold from every current entry for their column.

## New artifact (generated at runtime, not a database entity)

### Negative Dataset Manifest (`gx/uncommitted/negative_dataset_manifest.json`)

```jsonc
{
  "seed": 42,
  "good_count": 75,
  "wrong_count": 25,
  "tag": {
    "name_prefix": "[NEGTEST]",
    "email_domain": "negtest.pgquality.local"
  },
  "wrong_records": [
    {
      "email": "negtest-75@negtest.pgquality.local",
      "name": "[NEGTEST] 0101010101 1010101010 0101010101",
      "firm_name": "Kirkland & Ellis LLP",
      "violation_type": "name_reference_mismatch",
      "expected_expectation_type": "expect_column_embedding_to_match_reference_set"
    }
  ]
}
```

- **`violation_type`**: one of `invalid_title`, `name_reference_mismatch`,
  `firm_name_reference_mismatch`, `practice_area_reference_mismatch` (Phase 0 research). Enum,
  not free text, so downstream comparison against a checkpoint run's failures is exact-match.
- **`expected_expectation_type`**: the GX expectation `type` string (from
  `gx/expectations/lawyer_batch_suite.json`) this record is expected to trip.
- Good records are **not** individually listed (only counted) — they are expected to produce
  zero findings; the tag block is sufficient to identify/remove them along with the wrong
  records.

## Validation rules (from spec Functional Requirements)

- **FR-001/FR-008**: `good_count` + `wrong_count` are CLI-configurable (`--good`, `--wrong`),
  defaulting to 75/25; the manifest always records the actual counts used for a given run.
- **FR-002**: the four `violation_type` values above must each appear at least once whenever
  `--wrong` ≥ 4 (the default distribution is as even as `divmod(wrong, 4)` allows).
- **FR-003**: every wrong record has exactly one `violation_type`, recorded in the manifest.
- **FR-006**: `tag.name_prefix` is the sole cleanup identification mechanism (applied
  unconditionally to every inserted row). Cleanup mode deletes exactly
  `WHERE name LIKE tag.name_prefix || '%'`.
- **FR-007**: the manifest also records `seed`, so re-running with the same seed/counts is
  checked to reproduce byte-identical `wrong_records` content (order and values).

## Relationships summary

```text
legal.lawyer (existing, unmodified schema)
   ▲
   │ INSERT (good + wrong rows, tagged via name/email)
   │
src/generate_negative_dataset.py (new script)
   │
   └── writes ──▶ gx/uncommitted/negative_dataset_manifest.json (new artifact)
                       │
                       └── read by a human (or future script) to reconcile against
                           src/quality/run_batch_checks.py's checkpoint output

legal.lawyer_embedding (existing, curated reference corpus, read-only for this feature)
   ▲
   │ expect_column_embedding_to_match_reference_set compares each inserted row's
   │ per-column embedding (via legal.lawyer_with_embeddings) against this table's
   │ entries for the matching field_name
   │
legal.lawyer_with_embeddings (existing view; batch source for lawyer_batch_suite)
```
