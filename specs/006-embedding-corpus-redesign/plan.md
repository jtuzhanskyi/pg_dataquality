# Implementation Plan: Wide Embedding Corpus with Validation-Time Encoding

**Branch**: `006-embedding-corpus-redesign` | **Date**: 2026-08-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/006-embedding-corpus-redesign/spec.md`

## Summary

Replace the EAV reference-embedding corpus (`legal.lawyer_embedding`, keyed by `field_name`) with
a wide table (`legal.lawyer_reference_corpus`) that pairs each embedded field's source text with
its vector as sibling columns (e.g. `representative_matters` / `representative_matters_vector`).
Remove the per-row vector table and join view (`legal.lawyer_embedding_row`,
`legal.lawyer_with_embeddings`) so `legal.lawyer` is validated directly, with no join to a
separate vector table. The quality checkpoint encodes each row's current text at validation time
(via the existing local `sentence-transformers` model), writes those vectors to a run-scoped
scratch table, and classifies each value by nearest corpus field bucket (argmin, no threshold) —
a mismatch between the nearest bucket and the field the value is actually stored in is the
finding, reported together with the specific nearest reference example's text. Every embedded
field gets a populated corpus bucket, including fields not themselves hard-gated, so misassigned
values always have their true field available as a competing match.

## Technical Context

**Language/Version**: Python 3.11 (existing project runtime, per `requirements.txt` pins)

**Primary Dependencies**: `sentence-transformers==3.2.1` (offline local embedding model, unchanged
model `all-MiniLM-L6-v2`), `great_expectations==1.2.5` (pinned per alternatives doc §9.3 —
undocumented-in-1.x internals are relied on), `SQLAlchemy==2.0.35`, `psycopg2-binary`

**Storage**: PostgreSQL 16 + pgvector 0.8.6 (existing local Docker Compose service); this feature
adds `legal.lawyer_reference_corpus` and drops `legal.lawyer_embedding`,
`legal.lawyer_embedding_row`, `legal.lawyer_with_embeddings`

**Testing**: No pytest suite in this project; verification is manual reproduction scripts under
`src/quality/verify_*.py` (print PASS/FAIL per invariant, run by hand) plus the checkpoint's own
pass/fail exit code — this feature follows the same convention (see quickstart.md)

**Target Platform**: Linux/macOS local dev + CI, Postgres reachable via `DATABASE_URL`

**Project Type**: Single project — Python data-quality pipeline against a local Postgres instance
(no frontend/mobile component)

**Performance Goals**: One checkpoint run over the current dataset scale (~1000 rows × 12 fields)
must complete in a similar order of magnitude to the current run (~3s per the alternatives doc
§2.2 measurement); validation-time encoding replaces a SQL-only comparison with one batched
Python-side `model.encode()` call per checkpoint run, not per row

**Constraints**: Offline-only embedding (no network calls at validation time, constitution
Principle III); the checkpoint must still produce an unambiguous pass/fail exit code (Principle V)

**Scale/Scope**: Reference corpus scale is intentionally small (curated, human-verified profiles —
low hundreds of rows, not thousands); no vector index is needed at this scale (research.md R2)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|---|---|---|
| I. Grounded Realism | New table's columns are the same real-world lawyer-profile fields already justified in `src/config.py`; no new field is introduced by this feature | PASS |
| II. Reproducibility | Corpus build script must be re-runnable via truncate-and-reload without manual cleanup (contracts/reference_corpus_schema.md invariant 4); the run-scoped scratch table is rebuilt from current text every run, so no seed/determinism concern applies to it | PASS |
| III. Offline-First Embeddings | Validation-time encoding uses the same local `sentence-transformers` model already in use — no new network dependency | PASS |
| IV. Single Source of Truth | Wide table's column set and the field-assignment expectation's field list are both generated from `src.config.COLUMNS`, not hand-duplicated (research.md R1, contracts/reference_corpus_schema.md) | PASS |
| V. Quality-Gated | Checkpoint keeps an unambiguous pass/fail exit code; `not_checkable` is a third, explicit state that never silently resolves to pass (FR-007) — structural checks (`suite.py`) are untouched by this feature | PASS |

No violations requiring Complexity Tracking.

**Post-Phase-1 re-check**: Data model (data-model.md) and contracts introduce no new tables beyond
the one replacement corpus table and a transient scratch table that is never persisted across
runs; no principle is put at risk by the design as detailed. PASS, unchanged from above.

## Project Structure

### Documentation (this feature)

```text
specs/006-embedding-corpus-redesign/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md         # Phase 1 output
├── contracts/
│   ├── reference_corpus_schema.md
│   └── field_assignment_expectation.md
└── tasks.md              # Phase 2 output (/speckit-tasks — not created by this command)
```

### Source Code (repository root)

```text
sql/
└── 005_reference_corpus_and_validation_time_encoding.sql   # new migration: create
    legal.lawyer_reference_corpus; drop legal.lawyer_embedding,
    legal.lawyer_embedding_row, legal.lawyer_with_embeddings

src/
├── config.py                        # add REFERENCE_CORPUS_TABLE, MIN_REFERENCE_EXAMPLES,
│                                     # vector_column() helper alongside existing embedding_column()
├── build_reference_corpus.py        # replaces build_reference_embeddings.py — populates the
│                                     # wide table from curated source profiles, one row per profile
├── generate_embeddings.py           # REMOVED — no per-row vector table left to populate
└── quality/
    ├── reference_checks.py          # rebuilt: one expectation config per embedded field,
    │                                # no field_name/distance_threshold kwargs (see contract)
    ├── similarity_checks.py         # EMBEDDING_CONSISTENCY_CHECK removed (dead code once the
    │                                # row-vector table it compared against is gone)
    ├── run_batch_checks.py          # batch source becomes legal.lawyer directly (no view)
    └── verify_reference_integrity.py # updated for the new table/expectation shape

gx/plugins/expectations/
└── expect_column_embedding_to_match_reference_set.py
    # replaced by an expectation implementing the argmin/scratch-table pattern in
    # contracts/field_assignment_expectation.md (exact filename TBD in /speckit-tasks)
```

**Structure Decision**: Single project, no new top-level directories. This feature is a schema +
pipeline replacement within the existing `sql/`, `src/`, `gx/plugins/` layout — consistent with
every prior spec in this repo (001–005).

## Complexity Tracking

*No entries — Constitution Check reported no violations.*
