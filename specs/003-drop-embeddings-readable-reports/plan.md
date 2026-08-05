# Implementation Plan: Drop Stored Lawyer Embeddings and Readable Quality Reports

**Branch**: `003-drop-embeddings-readable-reports` | **Date**: 2026-08-05 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-drop-embeddings-readable-reports/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Move the per-row vector embeddings currently stored as `*_embedding` columns on `legal.lawyer`
into a new sibling table (`legal.lawyer_embedding_row`, one row per lawyer, FK'd by `id`), so
`legal.lawyer` itself holds only descriptive attorney data. All embedding-producing and
embedding-consuming code (generation pipeline, reference-corpus builder, near-duplicate/
consistency/outlier checks) is repointed at the new table via joins on `id`, preserving every
existing semantic check and its pgvector cosine-distance behavior (Constitution Principle V).
Separately, `ExpectColumnEmbeddingToMatchReferenceSet` is changed to evaluate its condition over
the *source descriptive column* (e.g. `title`) rather than the `*_embedding` column, and now runs
against a new view, `legal.lawyer_with_embeddings` (`legal.lawyer` LEFT JOIN
`legal.lawyer_embedding_row`), which exposes each descriptive column and its embedding as plain
sibling columns of the same row — so the expectation's SQL condition needs no join or correlated
subquery of its own. This makes Great Expectations' standard "Unexpected value" rendering show the
real text value for free, since GX always renders whatever column the expectation's `column`
kwarg names.

## Technical Context

**Language/Version**: Python 3.9

**Primary Dependencies**: SQLAlchemy 2.0, psycopg2-binary + pgvector SQLAlchemy/psycopg adapters,
sentence-transformers 3.2 (local embedding model), Great Expectations (GX Core) 1.2

**Storage**: PostgreSQL 16 with the `pgvector` extension, run via Docker Compose
(`legal.lawyer`, new `legal.lawyer_embedding_row`, existing `legal.lawyer_embedding` reference
corpus)

**Testing**: No separate unit-test suite exists; correctness is verified by running the Great
Expectations checkpoints (`lawyer_suite`, `lawyer_batch_suite`) against freshly generated/embedded
data and by deliberately corrupting a row to confirm the relevant expectation fails (per
Constitution's Development Workflow)

**Target Platform**: Local/CI Linux or macOS host running Docker Compose (offline-capable, no
external network calls at runtime)

**Project Type**: Single Python data-pipeline/CLI project (schema + scripts + GX suite), no
frontend/mobile component

**Performance Goals**: No new performance target introduced; embedding generation and quality
checks should remain practical for the existing synthetic dataset sizes (hundreds–low thousands
of rows) within the same order of magnitude as today's runtime

**Constraints**: Must not require any external API key or network call (Principle III); all
schema/config/data-generator/GX-suite changes for this feature must land together (Development
Workflow); must not lose the ability to identify which record a reported failure belongs to
(FR-008)

**Scale/Scope**: Bounded to the `legal.lawyer` schema, the new `legal.lawyer_embedding_row` table,
the embedding-generation/reference-corpus scripts, and the GX suite/checks — no UI, API, or
multi-tenant scope involved

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | Notes |
|---|---|---|
| I. Grounded Realism | PASS | No descriptive columns added/removed/renamed; only the *storage location* of derived embedding vectors changes. |
| II. Reproducibility | PASS | `generate_embeddings.py` and `build_reference_embeddings.py` remain idempotent (upsert-by-id semantics into the new table) and still driven by the same seeded synthetic generator. |
| III. Offline-First Embeddings | PASS | Embeddings still produced locally via `sentence-transformers`; no external calls introduced. |
| IV. Extensibility via Single Source of Truth | PASS | `src/config.py` remains the single source of truth for columns/embedded-columns; this feature adds one new qualified-table constant there, not a parallel config. |
| V. Quality-Gated (NON-NEGOTIABLE) | PASS | Near-duplicate, consistency, outlier, and reference-match checks all continue to use pgvector `<=>` cosine distance in SQL, now joined through `legal.lawyer_embedding_row` instead of reading columns directly off `legal.lawyer`. |

No violations — Complexity Tracking section is not needed.

## Project Structure

### Documentation (this feature)

```text
specs/003-drop-embeddings-readable-reports/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
sql/
├── 001_init_schema.sql               # existing: legal.lawyer + per-row *_embedding columns
├── 002_add_languages_column.sql      # existing
├── 003_add_lawyer_embedding.sql      # existing: legal.lawyer_embedding (reference corpus)
└── 004_move_row_embeddings.sql       # NEW: create legal.lawyer_embedding_row,
                                       #      backfill from legal.lawyer, drop *_embedding
                                       #      columns (and their indexes) from legal.lawyer

src/
├── config.py                         # single source of truth for columns; add qualified
│                                      #   table name for legal.lawyer_embedding_row
├── db.py                             # unchanged (engine/connection helper)
├── generate_synthetic_data.py        # unchanged (writes only descriptive columns)
├── generate_embeddings.py            # UPDATED: upsert into legal.lawyer_embedding_row by id
├── build_reference_embeddings.py     # UPDATED: source rows via join to
│                                      #   legal.lawyer_embedding_row instead of legal.lawyer
└── quality/
    ├── similarity_checks.py          # UPDATED: joins to legal.lawyer_embedding_row
    ├── reference_checks.py           # UPDATED: expectation now targets source column
    ├── suite.py                     # unchanged (wires the above into GX suites)
    └── run_batch_checks.py           # unchanged

gx/
├── plugins/expectations/
│   └── expect_column_embedding_to_match_reference_set.py  # UPDATED: condition resolves the
│                                                            #   row's embedding via a
│                                                            #   correlated join, `column`
│                                                            #   kwarg becomes the source
│                                                            #   descriptive column
├── expectations/                     # regenerated lawyer_suite.json / lawyer_batch_suite.json
└── checkpoints/                      # unchanged checkpoint definitions
```

**Structure Decision**: Single existing Python project (no frontend/backend split, no new
top-level directories). This feature is a schema migration plus targeted updates to the existing
`src/` embedding/quality modules and the existing `gx/plugins` custom expectation — it follows the
project's established layout rather than introducing a new structure.

## Complexity Tracking

*No Constitution Check violations — this section is not applicable.*
