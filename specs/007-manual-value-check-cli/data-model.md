# Data Model: Manual Value Field-Match CLI

This feature introduces no new persisted tables or columns. It reads two existing pieces of
project state and produces one transient, in-memory result per check.

## Entities

### CheckableField (existing, read-only)

Sourced from `src/config.py` (`EMBEDDED_COLUMNS`) filtered through
`src/quality/coverage_checks.py::checkable_and_not_checkable_fields()`.

| Field | Type | Notes |
|-------|------|-------|
| `name` | string | e.g. `title`, `office`, `practice_areas` — matches a `legal.lawyer` column name and its paired `<name>_vector` column in `legal.lawyer_reference_corpus`. |
| `coverage_count` | integer | Number of non-null reference examples for this field; must be `>= MIN_REFERENCE_EXAMPLES` for the field to be selectable (FR-007). |

Not a new table — this is a filtered view of existing config/coverage logic, recomputed each time
the CLI starts (coverage can change between runs as the reference corpus changes).

### ManualValue (transient, in-memory only)

| Field | Type | Notes |
|-------|------|-------|
| `selected_field` | string | The `CheckableField.name` the reviewer chose to check against. |
| `text` | string | The reviewer's hand-typed value. Must be non-empty after trimming whitespace (FR-006). |
| `embedding` | vector(384) | Computed in-process via the shared `sentence-transformers` model; never written to any table (FR-009). |

Exists only for the duration of one check; discarded immediately after producing a `CheckResult`.
No table, no row, no identifier persists.

### CheckResult (transient, in-memory only)

| Field | Type | Notes |
|-------|------|-------|
| `selected_field` | string | Echoed from `ManualValue.selected_field`. |
| `nearest_field` | string | The checkable field whose reference-corpus bucket is nearest (smallest cosine distance) to `ManualValue.embedding`. |
| `nearest_distance` | float | The winning cosine distance, for diagnostic display alongside the verdict. |
| `verdict` | enum: `PASS` \| `FAIL` | `PASS` iff `nearest_field == selected_field` (FR-004). |

## Relationships

```
CheckableField (0..N, from config + coverage)
        │  reviewer picks one
        ▼
ManualValue ──(embed + classify against every CheckableField's corpus bucket)──▶ CheckResult
```

No relationship to `legal.lawyer` rows, `legal.lawyer_validation_vectors`, or any persisted
identifier — the classification reads `legal.lawyer_reference_corpus` only, and reads it
read-only.

## Validation Rules

- `ManualValue.text` MUST be non-empty after trimming (FR-006) — re-prompt otherwise.
- `ManualValue.selected_field` MUST be one of the currently-checkable fields (FR-001, FR-007) —
  fields below `MIN_REFERENCE_EXAMPLES` coverage are excluded from the selection list entirely,
  never silently checked.
- `CheckResult.nearest_field` is always defined (ties broken consistently by the underlying
  `ORDER BY distance ASC LIMIT 1` — see `research.md` R1) — there is no "no result" outcome once
  a field is selectable, per SC-002.

## State Transitions

None — every entity here is created and discarded within a single check; there is no persisted
state to transition between checks. Each iteration of the CLI's loop (User Story 1, Acceptance
Scenario 3) starts a fresh `ManualValue`/`CheckResult` pair.
