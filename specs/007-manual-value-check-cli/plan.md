# Implementation Plan: Manual Value Field-Match CLI

**Branch**: `007-manual-value-check-cli` | **Date**: 2026-08-10 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/007-manual-value-check-cli/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

An interactive terminal tool that lets a reviewer pick one of the project's checkable fields
(the fields already covered by the existing field-assignment expectation), type in a value by
hand, and get a PASS/FAIL verdict: PASS if the value's nearest match — among all checkable
fields' curated reference examples in `legal.lawyer_reference_corpus` — is the field the reviewer
selected, FAIL (naming the actual nearest field) otherwise. Reuses the project's existing
embedding model and nearest-field-bucket classification logic ad hoc, against a hand-typed value
instead of a stored row, with no writes to the database.

## Technical Context

**Language/Version**: Python 3.9 (matches project `.venv`)

**Primary Dependencies**: `sentence-transformers` (existing `all-MiniLM-L6-v2` model, Constitution
Principle III), `SQLAlchemy` + `psycopg2-binary` (existing Postgres access pattern), `pgvector`
SQL operators (`<=>`) — all already project dependencies; no new packages required. Interactive
loop uses stdlib `input()`, consistent with the project's existing scriptless CLI style
(`python -m src.quality.run_checks`).

**Storage**: PostgreSQL (`legal.lawyer_reference_corpus`) — read-only for this feature; no writes.

**Testing**: No automated test suite exists yet in this project (no `tests/` directory). Validate
via the `quickstart.md` manual scenarios, consistent with how prior features in this repo were
verified (checkpoint run against freshly generated data, per the Development Workflow section of
the constitution).

**Target Platform**: Local developer machine / CI shell, same environment as the rest of the
`src/quality` scripts (Docker-Compose-provisioned Postgres + local Python virtualenv).

**Project Type**: Single project — CLI script added to the existing `src/quality` package.

**Performance Goals**: Not performance-sensitive; a single embed + single SQL query per check,
target end-to-end check latency low enough to keep the "under 30 seconds per check" success
criterion (SC-001) comfortably met on a developer machine.

**Constraints**: Must not write/modify/delete any application data (FR-009) — strictly read-only
against `legal.lawyer_reference_corpus`. Must work fully offline (Constitution Principle III) —
no network calls for embedding.

**Scale/Scope**: Single-user, single-process, one field + one value per check, run interactively
in a loop until the reviewer exits. No concurrency, no persistence of entered values.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **Principle I (Grounded Realism)** — N/A to add: this feature adds no new schema/columns; it
  only reads the existing checkable fields defined in `src/config.py`. PASS.
- **Principle II (Reproducibility)** — N/A: no generation step; the tool performs read-only,
  stateless checks with no persisted output to reproduce. PASS.
- **Principle III (Offline-First Embeddings)** — Satisfied by reusing the existing local
  `sentence-transformers` model for the manually-entered value; no external API calls. PASS.
- **Principle IV (Single Source of Truth)** — Satisfied by sourcing the checkable-field list from
  `src/config.py`'s `EMBEDDED_COLUMNS` / `src/quality/coverage_checks.py`'s coverage logic, not a
  duplicated list. PASS.
- **Principle V (Quality-Gated)** — N/A to this feature specifically: this CLI is a manual,
  ad-hoc diagnostic aid, not part of the CI checkpoint gate, and does not replace or weaken it.
  The existing checkpoint (`run_checks.py`) is unmodified. PASS.

No violations; Complexity Tracking table not needed.

## Project Structure

### Documentation (this feature)

```text
specs/007-manual-value-check-cli/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
src/
└── quality/
    ├── check_value.py            # NEW: interactive CLI entry point (this feature)
    ├── field_match.py            # NEW: shared "classify one manual value against the
    │                              #      reference corpus" logic, reused by check_value.py
    ├── coverage_checks.py         # EXISTING: reused for checkable/not-checkable field split
    └── ...                        # existing suite/similarity/reference-check modules, unchanged

gx/plugins/expectations/
└── expect_column_value_matches_own_field_bucket.py  # EXISTING: nearest-bucket classification
                                                       # logic this feature mirrors for a
                                                       # standalone value (not modified)

src/config.py                      # EXISTING: EMBEDDED_COLUMNS, EMBEDDING_MODEL_NAME, reference
                                    #           corpus table name — read, not modified
```

**Structure Decision**: Single project (matches the rest of the repo — one `src/` tree, no
frontend/backend split). This feature adds two new modules under the existing `src/quality/`
package: `check_value.py` (the interactive loop: list fields, prompt for a field and a value,
print PASS/FAIL) and `field_match.py` (a small, testable function that embeds one string and
classifies it against `legal.lawyer_reference_corpus`, mirroring the nearest-bucket-argmin
approach already implemented in `expect_column_value_matches_own_field_bucket.py`, but keyed on
an in-memory vector rather than a stored row). No changes to existing modules, schema, or the CI
checkpoint are required — this is purely additive, read-only tooling.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

No violations — table not applicable.
