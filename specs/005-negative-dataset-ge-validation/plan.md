# Implementation Plan: Negative Test Dataset for Quality Gate Validation

**Branch**: `005-negative-dataset-ge-validation` | **Date**: 2026-08-05 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-negative-dataset-ge-validation/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Add a standalone, seeded CLI script that generates a mixed dataset of lawyer directory
records — 75 "good" records that satisfy every current `lawyer_batch_suite` rule and 25 "wrong"
records that each deliberately violate exactly one rule (disallowed title, or a name/firm-name/
practice-areas value whose embedding matches nothing in the curated reference corpus) — inserts
them into `legal.lawyer`, and writes a manifest recording which inserted record maps to which
intended violation. This exercises `src/quality/run_batch_checks.py`'s
`expect_column_embedding_to_match_reference_set` check (the user's specific area of interest) as
a genuine negative test of the existing quality gate, per Constitution Principle V and the
Development Workflow's regression-test requirement, without adding new columns, tables, or
expectations. The separate `lawyer_suite`/`run_checks.py` checkpoint is explicitly out of scope
(see spec Assumptions) — an earlier iteration targeted it instead; see `research.md`'s "Mid-
implementation scope pivot" note.

## Technical Context

**Language/Version**: Python 3.9 (matches existing `.venv`)

**Primary Dependencies**: SQLAlchemy + psycopg2 (via `src.db.get_engine`), Faker (existing,
reused from `src.generate_synthetic_data`), Great Expectations (existing, unmodified —
consumed only by running `src/quality/run_batch_checks.py` against the inserted data)

**Storage**: PostgreSQL (`legal.lawyer`, existing table) via the existing `src/db.py` engine
helper; no schema change

**Testing**: Manual/scripted validation via `quickstart.md` (generate → insert → run existing
GX checkpoint → inspect manifest vs. checkpoint output); no new automated test framework
introduced, consistent with this repo's existing scripts (`generate_synthetic_data.py`,
`generate_embeddings.py`) which are also validated this way

**Target Platform**: Local/CI Linux or macOS shell, same as the rest of the project

**Project Type**: Single Python project — CLI/data-generation script, no new service or API

**Performance Goals**: N/A (single batch of 100 rows; no performance requirement beyond "runs
in a single invocation," per SC-001)

**Constraints**: MUST NOT modify `src/quality/suite.py`, the GX expectations, or the schema
(FR-004: exercise existing checks unmodified); MUST be seed-reproducible (FR-007); MUST NOT
require the target table to be empty beforehand and MUST leave the inserted rows individually
identifiable/removable (FR-006)

**Scale/Scope**: 100 records by default (75 good / 25 wrong), counts configurable via CLI flags
(FR-008); one new script, one new manifest artifact format, no changes to existing modules

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Grounded Realism** — PASS. Good records reuse `build_record`/value pools from
  `src.generate_synthetic_data` and `src.config` unchanged. Wrong records reuse the same pools
  for every field except the one field deliberately corrupted to trigger a specific rule, so
  they remain otherwise realistic. No new columns are introduced.
- **II. Reproducibility** — PASS. Generation is seeded (`--seed`, default matches existing
  generator's `42`), and the script is safely re-runnable: `--truncate` empties the table first
  (matching the existing generator's convention), and a `--cleanup` mode removes exactly the
  tagged rows this script inserted, without requiring the table to have been empty beforehand.
- **III. Offline-First Embeddings** — PASS. Unaffected; the script does not touch embedding
  generation. The plan documents (per spec Assumptions) that embedding-dependent wrong-record
  categories (near-duplicate name, semantic outlier) only surface as GX failures after
  `src.generate_embeddings` is run on the inserted rows — this is an explicit, existing,
  separate step, not something this feature re-implements.
- **IV. Extensibility via Single Source of Truth** — PASS. No new column is added. The script
  imports `COLUMNS`/value pools from `src/config.py` rather than duplicating them.
- **V. Quality-Gated (NON-NEGOTIABLE)** — PASS. This feature exists specifically to prove
  Principle V's checkpoint actually fails on bad data — it runs the *existing*, unmodified
  checkpoint (`src/quality/run_checks.py`) against the generated data; it does not add, remove,
  or weaken any expectation.

No violations. Complexity Tracking table is not needed.

## Project Structure

### Documentation (this feature)

```text
specs/005-negative-dataset-ge-validation/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

No `contracts/` directory: this feature adds an internal generation script, not a public
API/interface for other systems to call — skipped per the Phase 1 guidance.

### Source Code (repository root)

```text
src/
├── config.py                       # existing, unmodified — read for COLUMNS/value pools
├── db.py                            # existing, unmodified — reused for the engine
├── generate_synthetic_data.py       # existing, unmodified — build_record() reused for good rows
├── generate_negative_dataset.py     # NEW — CLI: generates + inserts + tags + manifests + cleans up
└── quality/
    ├── suite.py                     # existing, unmodified
    └── run_checks.py                # existing, unmodified — run as-is against the inserted data

gx/uncommitted/
└── negative_dataset_manifest.json   # NEW artifact (generated, not committed) — violation labels
```

**Structure Decision**: Single project (this repo has no frontend/backend split). One new
script added alongside the existing `generate_synthetic_data.py`/`generate_embeddings.py`
CLIs, following the same pattern (argparse, `src.db.get_engine`, `src.config` value pools). No
existing file is modified — this keeps the change additive and matches the "small, localized
change" expectation of Constitution Principle IV, since no column or expectation changes.

## Complexity Tracking

*No violations — table intentionally omitted.*
