# Implementation Plan: Cross-Bucket k-NN Vote for Field-Assignment Checking

**Branch**: `009-cross-bucket-knn-vote` | **Date**: 2026-08-20 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/009-cross-bucket-knn-vote/spec.md`

## Summary

For `practice_areas` and `education` only, replace the existing 1-nearest-neighbor argmin
classification (`ExpectColumnValueMatchesOwnFieldBucket`, spec 006) with a bucket-size-invariant
k-th-nearest-neighbor vote between just those two buckets: score each bucket by the distance to
its k-th nearest reference example (Sun et al., ICML 2022, already surveyed in
`docs/vector-data-quality-alternatives.md` §5.2), pick the bucket with the smaller k-th-NN
distance as the winner, and require a minimum margin between the two buckets' scores before
calling the result a pass or a mismatch — otherwise report "not checkable" (inconclusive vote).
The other ten embedded fields keep using the existing 1-NN argmin expectation unchanged. No new
corpus schema or storage: this reads the same `legal.lawyer_reference_corpus` /
`legal.lawyer_validation_vectors` tables spec 006 already built.

## Technical Context

**Language/Version**: Python 3.9 (repo `.venv`), matching the rest of `src/quality`

**Primary Dependencies**: SQLAlchemy 2.0 (raw SQL via `sa.text`), Great Expectations 1.2.5
(`ColumnMapExpectation`/`ColumnMapMetricProvider`), sentence-transformers 3.2.1 (`all-MiniLM-L6-v2`,
384-dim, validation-time encoding per spec 006), psycopg2, pgvector (`<=>` cosine distance)

**Storage**: PostgreSQL + pgvector. Reads only from existing tables:
`legal.lawyer_reference_corpus` (wide table, one `<field>`/`<field>_vector` column pair per
embedded field — spec 006) and `legal.lawyer_validation_vectors` (run-scoped scratch table of
validation-time-encoded vectors, repopulated by `src/quality/encode_batch.py` each run). No
migration in this feature.

**Testing**: No automated test suite exists in this repo (no `tests/` directory); the project's
established verification pattern (constitution "Development Workflow") is: run the checkpoint
against freshly generated/current data and confirm it passes, then deliberately corrupt one row
(e.g. copy `practice_areas`'s text into `education`) and confirm the relevant expectation now
fails, then restore the row. This feature follows that same pattern (see `quickstart.md`).

**Target Platform**: Local Docker Compose PostgreSQL (Colima-managed Docker daemon), Linux/macOS
dev/CI environment — same as the rest of the project.

**Project Type**: Single project — a Python data-quality CLI/pipeline (`src/`) plus a Great
Expectations plugin directory (`gx/plugins/`), no frontend/backend split.

**Performance Goals**: No regression versus the existing field-assignment checkpoint's measured
runtime (~2.9s for all embedded fields per `docs/vector-data-quality-alternatives.md` §2.2); the
k-NN vote for two fields touches a strict subset of that work (`ORDER BY ... LIMIT k` over two
~1,000-row buckets instead of one `MIN()` scan over twelve), so no new performance goal is
introduced.

**Constraints**: Offline-first embeddings (Constitution Principle III) — validation-time
encoding already satisfies this (spec 006) and is unchanged here. No new reference-corpus schema
or storage (FR-008). Scoped to `practice_areas`/`education` only (FR-007) — must not alter
behavior for the other ten embedded fields or for the near-duplicate-name / practice-areas-outlier
similarity checks (FR-010).

**Scale/Scope**: Reference corpus is ~1,000 curated example rows per field (per
`docs/vector-data-quality-alternatives.md` §2.1, 11,644 rows across 12 fields pre-006 wide-table
migration); this feature's k-NN lookup runs `ORDER BY vector <=> $1 LIMIT k` against two such
per-field buckets, still small enough for an exact (non-indexed) scan — consistent with the
existing deliberate choice to keep no vector index on `legal.lawyer_reference_corpus`
(`sql/005_reference_corpus_and_validation_time_encoding.sql`).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|---|---|---|
| I. Grounded Realism | No new columns/fields added; reuses existing `practice_areas`/`education` real-world-modeled fields. | PASS |
| II. Reproducibility | No new generation step; the k-NN vote is a pure read-time computation over existing deterministic embeddings and the existing seeded corpus. | PASS |
| III. Offline-First Embeddings | Reuses spec 006's validation-time encoding via the same local `sentence-transformers` model; no new encoding path, no network calls. | PASS |
| IV. Extensibility via Single Source of Truth | The pilot's field pair (`practice_areas`, `education`) and the k/margin parameters are defined once in `src/config.py`, read by the new expectation and the CLI, per existing convention (`EMBEDDED_COLUMNS`, `MIN_REFERENCE_EXAMPLES`). | PASS |
| V. Quality-Gated (NON-NEGOTIABLE) | The new expectation still produces an unambiguous pass/fail (or explicitly-distinct not-checkable) per row, still fails the checkpoint's exit code on any mismatch — same CI-gate contract as the expectation it partially replaces. | PASS |

No violations — Complexity Tracking is not needed.

**Post-Phase-1 re-check**: `research.md` and `data-model.md` confirm the design stays read-only
against existing tables, adds exactly one new expectation class plus one shared scoring module,
and keeps the new `KNN_VOTE_FIELD_PAIR`/`K_NEIGHBORS`/`VOTE_MARGIN` constants in `src/config.py`
as the single source of truth (Principle IV). No new violations introduced by the Phase 1 design;
all five principles remain PASS.

## Project Structure

### Documentation (this feature)

```text
specs/009-cross-bucket-knn-vote/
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
├── config.py                              # add: KNN_VOTE_FIELD_PAIR, K_NEIGHBORS, VOTE_MARGIN
└── quality/
    ├── knn_vote.py                        # NEW: k-th-NN distance per bucket + margin decision, shared by the expectation and the CLI
    ├── field_match.py                     # unchanged for other fields; classify_value gains a knn-vote path for the pilot pair
    ├── reference_checks.py                # build_reference_checks: swap in the new expectation for practice_areas/education only
    ├── run_batch_checks.py                # print the k-NN vote's per-bucket scores/margin on a mismatch or not-checkable finding
    └── check_value.py                     # unaffected CLI flow; classify_value's new behavior surfaces automatically

gx/plugins/expectations/
└── expect_column_value_matches_field_bucket_by_knn_vote.py   # NEW: GX ColumnMapExpectation, only registered for practice_areas/education

sql/
└── (none — no migration; reads existing legal.lawyer_reference_corpus / legal.lawyer_validation_vectors)
```

**Structure Decision**: Single project, following the existing `src/quality` layout used by
specs 006–008. This feature adds one new module (`src/quality/knn_vote.py`) holding the scoring/
decision logic shared between the batch GX expectation and the manual CLI, one new GX expectation
plugin, and small edits to the existing suite-builder/checkpoint-runner files to route
`practice_areas`/`education` through the new expectation while every other embedded field keeps
using `ExpectColumnValueMatchesOwnFieldBucket` unchanged. No new top-level directories, no test
suite added (per this project's existing no-automated-tests convention — verification is the
manual checkpoint-run pattern in `quickstart.md`).

## Complexity Tracking

Not applicable — no Constitution Check violations.
