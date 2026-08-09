# Phase 1 Data Model: Wide Embedding Corpus with Validation-Time Encoding

## Entities

### LawyerRecord (`legal.lawyer` — unchanged shape)

The existing descriptive-data table. No schema change from this feature. Its role changes only
in that no sibling vector table or join view is needed to validate it (FR-003) — the quality
checkpoint reads text directly from this table and encodes it itself (FR-004).

Fields: unchanged — `id`, `name`, `firm_name`, `title`, `email`, `office`, `practice_areas`,
`phone`, `experience`, `representative_matters`, `education`, `bar_admissions`, `recognitions`,
`publications`, `languages`, plus timestamps — per `src/config.py::COLUMNS`.

### ReferenceCorpusEntry (`legal.lawyer_reference_corpus` — new, replaces `legal.lawyer_embedding`)

One row = one curated, human-verified reference profile. For every embedded field `f` in
`COLUMNS`:

| column | type | nullable | notes |
|---|---|---|---|
| `id` | `BIGSERIAL PRIMARY KEY` | no | no FK to `legal.lawyer.id` — deliberately decoupled, same rationale as the table it replaces (survives a truncate-and-reload of `legal.lawyer`) |
| `<f>` | `TEXT` | yes | the curated source text for field `f` on this profile |
| `<f>_vector` | `vector(384)` | yes | the embedding of `<f>`, computed once at corpus-build time |
| `curated_by` | `TEXT` | no | who approved this reference profile |
| `approved_at` | `TIMESTAMPTZ` | no, default `now()` | when it was approved |

**Validation rules**:
- `<f>` and `<f>_vector` are set together or both left null (never one without the other) —
  enforced by the corpus build script, not a DB constraint, matching the project's existing
  practice of enforcing pairing invariants in application code (see `EMBEDDING_CONSISTENCY_CHECK`
  precedent, now retired for the row side but the same *shape* of invariant applies here to the
  corpus side).
- No uniqueness constraint on any `<f>` value — near-duplicate curated examples are a curation
  quality issue (D1: human-verified), not a schema-level concern.

**State transitions**: none — a curated entry is inserted once by the (manual, deliberate) corpus
build process and only changes via a full corpus rebuild, consistent with the table it replaces.

### FieldCoverage (derived, not stored)

Per embedded field `f`, `COUNT(<f>_vector) FROM legal.lawyer_reference_corpus`. Computed once per
checkpoint run (R4). Drives the not-checkable outcome:

| state | condition |
|---|---|
| checkable | coverage(`f`) ≥ `MIN_REFERENCE_EXAMPLES` |
| not checkable | coverage(`f`) < `MIN_REFERENCE_EXAMPLES` |

### ValidationVector (run-scoped scratch table, never persisted across runs)

Created fresh within a checkpoint run, holds the just-computed encoding of every row/field under
validation:

| column | type | notes |
|---|---|---|
| `lawyer_id` | `BIGINT` | references the row under validation (no FK — scratch, dropped after the run) |
| `field_name` | `TEXT` | which `legal.lawyer` column this vector was encoded from |
| `vector` | `vector(384)` | freshly computed by the checkpoint process, this run only |

This is intentionally the only place a per-row vector exists at all, and only for the duration of
one checkpoint run — it is what makes FR-005 ("no persisted per-row vector requiring a refresh
step") true without losing the ability to express the comparison as SQL.

### FieldAssignmentFinding (derived result, not stored — surfaces in the checkpoint report)

For a `(lawyer_id, field_name)` pair where `field_name` is checkable:

| attribute | meaning |
|---|---|
| `lawyer_id` | the row |
| `field_name` | the column the value is actually stored in |
| `value` | the offending text (pulled from `legal.lawyer` for the report, per FR-002) |
| `nearest_field` | the corpus field bucket the value's vector landed closest to (the argmin) |
| `nearest_distance` | cosine distance to that nearest bucket |
| `nearest_reference_text` | the source text of the specific corpus entry that produced `nearest_distance` (FR-002) |
| `is_mismatch` | `nearest_field != field_name` |

Only rows with `is_mismatch = true` become checkpoint failures; `not_checkable` fields are
reported separately and never contribute a failure (R4).

## Relationships

```
legal.lawyer  ──(no join)──  legal.lawyer_reference_corpus
      │                                │
      │ read directly, encoded         │ read directly, pre-encoded
      │ at validation time              │ at corpus-build time
      ▼                                ▼
           ValidationVector (scratch, this run only)
                        │
                        │ CROSS JOIN, MIN() per candidate field, no index
                        ▼
              FieldAssignmentFinding (reported, not stored)
```

No table in this feature has a foreign key to another: `legal.lawyer_reference_corpus` is
deliberately decoupled from `legal.lawyer` (same rationale the prior corpus table already
carried), and the scratch table is dropped/truncated within the run that created it.
