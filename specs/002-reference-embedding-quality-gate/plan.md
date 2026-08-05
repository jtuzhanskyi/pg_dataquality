# Implementation Plan: Reference-Embedding Semantic Quality Gate

**Branch**: `002-reference-embedding-quality-gate` | **Date**: 2026-08-04 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-reference-embedding-quality-gate/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Add a second, independent Great Expectations checkpoint over `legal.lawyer` that checks each
record's per-column embeddings against a **persistent, standalone reference corpus**
(`legal.lawyer_embedding` — one bucket of known-good embeddings per descriptive attribute,
decoupled from any individual record) rather than against the directory's own live data. The
corpus is built once from a 5000-record trusted baseline and survives directory
truncate-and-reload cycles by construction (no foreign key ties it to `legal.lawyer`). The
semantic comparison is implemented as a custom Great Expectations `ColumnMapExpectation`
(`ExpectColumnEmbeddingToMatchReferenceSet`) rather than the existing project's
`UnexpectedRowsExpectation`/raw-SQL pattern, because that pattern's results do not render
usefully in the Data Docs HTML report — the custom expectation gets a real "N% unexpected +
failing row (id + source text)" report for free. No batch/watermark tracking is introduced; the
new checkpoint simply validates whatever is currently in `legal.lawyer`.

## Technical Context

**Language/Version**: Python 3.9 (matches the existing project's `.venv`)

**Primary Dependencies**: `great_expectations==1.2.5` (custom `ColumnMapExpectation` +
`ColumnMapMetricProvider` via `column_condition_partial(engine=SqlAlchemyExecutionEngine)`),
`SQLAlchemy==2.0.35`, `psycopg2-binary==2.9.9`, `sentence-transformers==3.2.1` (already-installed
model, reused only by the existing `generate_embeddings.py` — no new embedding calls are needed
by this feature since the reference corpus copies embeddings that already exist)

**Storage**: PostgreSQL 16 + pgvector (`pgvector/pgvector:pg16` via the project's existing Docker
Compose setup) — one new table, `legal.lawyer_embedding` (`id`, `field_name`, `embedding
vector(384)`), no foreign key to `legal.lawyer`

**Testing**: No unit-test framework in this project (none in `requirements.txt`); validated the
same way the existing feature is — by running the new checkpoint against freshly generated/seeded
data and confirming pass, then against a deliberately corrupted record and confirming fail (see
`quickstart.md`), per Constitution's Development Workflow section

**Target Platform**: Linux/macOS server-side CLI scripts (Docker-hosted Postgres, locally-run
Python) — same as the existing feature

**Project Type**: Single Python project (existing `src/` + `gx/` layout) — no new top-level
project structure

**Performance Goals**: Not a request-serving system; the check must complete over a several-
thousand-row table in a single unattended run (consistent with the existing checkpoint's scope)

**Constraints**: Offline-first (Constitution Principle III) — no new network/API calls; the
custom expectation must execute as a single SQL query per column against Postgres, no per-row
Python-side model inference at check time

**Scale/Scope**: Reference corpus built from 5000 baseline records × up to 12 embedded columns
(≤60,000 reference rows); the day-to-day directory being checked remains at its existing scale
(default 1000 records, but the check must work at any size)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Grounded Realism** — PASS. No new lawyer-profile columns are introduced; the reference
  corpus reuses the existing, already-grounded descriptive attributes and their existing
  embeddings. Nothing new needs a real-world analogue.
- **II. Reproducibility** — PASS. `build_reference_embeddings.py` is a plain, re-runnable SQL
  copy (idempotent via `--truncate`) with no randomness; the 5000-record baseline is generated
  via the existing seeded `generate_synthetic_data.py`, unchanged.
- **III. Offline-First Embeddings** — PASS. No new embedding-model invocations are introduced by
  this feature; the reference corpus is a SQL copy of embeddings the existing offline pipeline
  already produced.
- **IV. Extensibility via Single Source of Truth** — PASS. `reference_checks.py` iterates
  `config.EMBEDDED_COLUMNS` (no `config.py` changes needed) to build one expectation per embedded
  column — a new attribute added the existing way (one `Column` entry + one migration) is
  automatically covered by this feature's check too, with zero changes to this feature's code.
- **V. Quality-Gated (NON-NEGOTIABLE)** — PASS, with one deliberate, documented deviation from the
  constitution's illustrative example: the constitution's Technology Constraints section names
  `UnexpectedRowsExpectation` as the example mechanism for custom similarity checks. This feature
  instead uses a custom `ColumnMapExpectation`. This is not a violation of Principle V itself
  (still an unambiguous pass/fail GX expectation, running inside the same
  checkpoint/non-zero-exit-code contract, still checking semantic similarity via pgvector cosine
  distance) — it is a stronger implementation of the *named example*, chosen specifically because
  `UnexpectedRowsExpectation`'s results do not render in Data Docs (verified directly against this
  project's own generated report), which the constitution's Development Workflow section implies
  should be usable/reviewable output. No constitution amendment is needed since the principle's
  actual requirements (pass/fail signal, non-zero exit, semantic + structural coverage) are met;
  documented here for transparency per the Governance section's spirit.

No violations requiring Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/002-reference-embedding-quality-gate/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── checklists/
│   └── requirements.md  # /speckit-specify output
└── tasks.md              # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

No `contracts/` directory: this feature has no externally-consumed API/CLI contract beyond the
existing project's own CLI-script conventions (`python -m src....`), which `quickstart.md`
documents directly — same choice the existing `001-lawyer-directory-quality` feature made.

### Source Code (repository root)

```text
sql/
├── 001_init_schema.sql              # existing
├── 002_add_languages_column.sql     # existing
└── 003_add_lawyer_embedding.sql     # NEW — legal.lawyer_embedding table + indexes

gx/
└── plugins/
    └── expectations/                              # NEW directory
        └── expect_column_embedding_to_match_reference_set.py   # NEW — custom ColumnMapExpectation

src/
├── config.py                        # existing, unchanged (COLUMNS/EMBEDDED_COLUMNS reused)
├── db.py                            # existing, unchanged
├── generate_embeddings.py           # existing, unchanged
├── generate_synthetic_data.py       # existing, unchanged
├── build_reference_embeddings.py    # NEW — one-time reference-corpus builder
└── quality/
    ├── suite.py                     # existing — add build_batch_suite()
    ├── similarity_checks.py         # existing, unchanged
    ├── reference_checks.py          # NEW — instantiates the custom expectation per embedded column
    ├── run_checks.py                # existing, unchanged
    └── run_batch_checks.py          # NEW — runs lawyer_batch_checkpoint
```

**Structure Decision**: Single existing Python project layout (`src/` + `gx/` + `sql/`), extended
in place — no new top-level project, no test framework introduced (consistent with the existing
feature, which also has none). This mirrors exactly how `001-lawyer-directory-quality` added the
`languages` column: new SQL migration + new/extended modules under the same `src/` tree, nothing
structurally new.

## Complexity Tracking

*No violations requiring justification — see Constitution Check above; the one documented
deviation (custom `ColumnMapExpectation` instead of the constitution's named example
`UnexpectedRowsExpectation`) is a stronger implementation of the same principle, not a violation
of it, so no complexity-tracking entry is needed.*

## Post-Phase 1 Constitution Re-Check

Re-evaluated after `data-model.md`/`quickstart.md` were written: no new entities, dependencies,
or structural elements surfaced that weren't already covered above. All five gates still PASS
unchanged; the single documented Principle V note stands as-is. Proceeding to `/speckit-tasks`.
