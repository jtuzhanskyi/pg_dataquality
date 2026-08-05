# Implementation Plan: Reference-Embedding Match Integrity (Decoupled from lawyer.id)

**Branch**: `004-reference-embedding-integrity` | **Date**: 2026-08-05 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-reference-embedding-integrity/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Audit every similarity/reference-embedding code path (`src/quality/similarity_checks.py`,
`src/quality/reference_checks.py`, `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`,
`src/build_reference_embeddings.py`, `sql/003_add_lawyer_embedding.sql`, `sql/004_move_row_embeddings.sql`)
and classify every use of `id`/`lawyer_id` as either a legitimate row-identity join (a lawyer
record to its own per-row embedding) or an illegitimate reference-binding use (selecting curated
reference vectors by lawyer identity). The audit itself confirms the current design already
satisfies FR-001–FR-004 and FR-006 (the reference table has no FK to `legal.lawyer.id` and the
GX expectation selects reference vectors by `field_name` alone). The remaining work is closing
two verification gaps found during review: (1) there is no regression test proving reference-match
outcomes survive an `id` reload (SC-002), and (2) there is no test proving an empty reference
bucket fails closed rather than passing (SC-004/FR-005). This plan adds a standalone verification
script — following the project's existing `src/build_reference_embeddings.py` script convention,
not a new test framework — plus a written audit document, to close those gaps.

## Technical Context

**Language/Version**: Python 3.9 (matches `.venv`; project has no explicit floor beyond what
`great_expectations==1.2.5` and `sentence-transformers==3.2.1` support)

**Primary Dependencies**: SQLAlchemy 2.0 + psycopg2 (existing `src/db.py`), Great Expectations
1.2.5 (existing suite/checkpoint infra), pgvector (Postgres extension) — no new dependencies

**Storage**: PostgreSQL + pgvector, via Docker Compose (`docker-compose.yml`) — `legal.lawyer`,
`legal.lawyer_embedding_row`, `legal.lawyer_embedding`, and the `legal.lawyer_with_embeddings`
view

**Testing**: No pytest/test framework exists in this repo today (`requirements.txt` has none,
no `tests/` directory). Following the existing convention of standalone, directly-runnable
scripts (`src/build_reference_embeddings.py`, `src/quality/run_checks.py`), this feature adds one
new verification script rather than introducing a new test framework as a side effect of an
audit feature.

**Target Platform**: Linux/macOS local Docker (Colima-managed), same as the rest of the project;
no new runtime target

**Project Type**: Single project — data-quality pipeline/CLI scripts against a shared Postgres
instance (existing `src/` + `sql/` + `gx/` layout, no frontend/backend split)

**Performance Goals**: N/A — this is a correctness audit plus a small number of one-shot
verification queries, not a latency- or throughput-sensitive path

**Constraints**: Must not change the pass/fail behavior of the existing `lawyer_checkpoint` or
`lawyer_batch_checkpoint` for currently-passing data (this is a verification/hardening pass, not
a behavior change to production checks unless the audit finds an actual violation)

**Scale/Scope**: Bounded to the embedded-column set already registered in `src/config.py`
(12 embedded columns); no new columns added by this feature

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Grounded Realism** — N/A to this feature; no schema/synthetic-data changes are made.
- **II. Reproducibility** — PASS. The new verification script must be re-runnable without manual
  cleanup (e.g. any test data it inserts into `legal.lawyer_embedding` for the empty-bucket case
  must be scoped/cleaned so re-running doesn't accumulate state); this is captured as a task
  requirement, not a deviation.
- **III. Offline-First Embeddings** — PASS. No new embedding generation is introduced; the audit
  and verification script reuse existing local-model-produced embeddings and, where a synthetic
  probe vector is needed (e.g. to test the empty-bucket fail-closed case), constructs it directly
  as a vector literal rather than calling the embedding model.
- **IV. Extensibility via Single Source of Truth** — PASS. The verification script iterates
  `src/config.EMBEDDED_COLUMNS` rather than hardcoding a column list, so it stays correct if a
  column is later added/removed via the existing single-source-of-truth config.
- **V. Quality-Gated (NON-NEGOTIABLE)** — PASS. This feature strengthens confidence in the
  existing quality gate; it does not weaken or bypass it. The new verification script is
  additive and exits non-zero on failure, consistent with the project's CI-gate convention.

No violations requiring justification; Complexity Tracking section is not needed.

## Project Structure

### Documentation (this feature)

```text
specs/004-reference-embedding-integrity/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── audit.md             # The audit deliverable itself (FR-007) — classifies every
│                         # id/lawyer_id use in the reviewed code paths
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

No `contracts/` directory: this feature has no external interface (API, CLI contract, schema)
of its own — it audits and adds regression coverage for existing internal quality-check logic.

### Source Code (repository root)

```text
src/
├── config.py                       # existing — EMBEDDED_COLUMNS read by the new script
├── quality/
│   ├── similarity_checks.py        # existing — audited, not modified (row-identity joins only)
│   ├── reference_checks.py         # existing — audited, not modified (field_name-only selection)
│   └── verify_reference_integrity.py   # NEW — standalone script, run like
│                                        # src/build_reference_embeddings.py:
│                                        # confirms id-reload invariance (SC-002) and
│                                        # empty-bucket fail-closed behavior (SC-004)
gx/plugins/expectations/
└── expect_column_embedding_to_match_reference_set.py   # existing — audited, not modified

specs/004-reference-embedding-integrity/
└── audit.md                        # NEW — written classification (FR-007)
```

**Structure Decision**: Single project, no new top-level directories. The feature adds one new
script under the existing `src/quality/` package (matching the standalone-script convention
already used by `src/build_reference_embeddings.py` and `src/quality/run_checks.py`) plus one
audit document under the spec's own directory. No production code path is modified unless the
audit surfaces an actual reference-binding violation — in which case that finding and its fix
are recorded in `audit.md` and applied as a normal source change to the specific file involved.

## Complexity Tracking

*No Constitution Check violations — this section is not applicable.*
