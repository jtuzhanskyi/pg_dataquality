# Phase 0 Research: Reference-Embedding Semantic Quality Gate

No `NEEDS CLARIFICATION` markers remained in the Technical Context — every technology/design
choice was already resolved through direct investigation and user decisions during the
preceding conversation (including reading the installed `great_expectations==1.2.5` source
directly). This document records the rationale and alternatives considered for each decision.

## Reference corpus shape: standalone table, no foreign key

- **Decision**: `legal.lawyer_embedding(id, field_name, embedding vector(384))`, with no
  `lawyer_id` column and no foreign key back to `legal.lawyer`.
- **Rationale**: The user explicitly rejected a per-record mirror ("it doesn't make sense to keep
  reference embedding → lawyer on record level"). A decoupled table is also what structurally
  guarantees the corpus survives `TRUNCATE legal.lawyer` — verified directly against
  `src/generate_synthetic_data.py:142` (`TRUNCATE legal.lawyer RESTART IDENTITY`, no `CASCADE`):
  with no FK pointing at `lawyer`, truncating it cannot touch `lawyer_embedding` even without
  extra defensive code.
- **Alternatives considered**:
  - *1:1 mirror table keyed by `lawyer_id`* — rejected: ties the reference set's lifecycle to
    individual records that may later be deleted/reloaded, and was explicitly the shape the user
    asked to move away from.
  - *EAV table `(lawyer_id, field_name, embedding)`* — an earlier draft of this design; rejected
    once the user clarified the corpus should not reference `lawyer` records at all, individually
    or otherwise.

## Reference corpus population: real sampled embeddings, not a curated string list

- **Decision**: Build the corpus by copying already-computed `<column>_embedding` values from a
  5000-record trusted baseline directly into `legal.lawyer_embedding`, tagged by `field_name` —
  one row per baseline record per embedded column.
- **Rationale**: An earlier draft used a small hand-picked vocabulary per categorical column
  (e.g. `title` → `["Partner", "Of Counsel", ...]`) encoded on the fly. That only works for
  columns with a genuinely fixed vocabulary and explicitly excludes free-text narrative columns
  (`experience`, `education`, etc.) where no such fixed list exists. Sampling real embeddings from
  a real (larger-than-normal) baseline generalizes to every embedded column uniformly and needs
  no per-column special-casing in `config.py`.
- **Alternatives considered**:
  - *Curated string list per categorical column* — rejected for the reason above (doesn't
    generalize to narrative columns).
  - *Centroid-only reference (single averaged vector per column)* — rejected: collapses the
    corpus to one point per column, losing the ability to match "close to any one of several
    legitimate variants," which is exactly what the existing `PRACTICE_AREAS_OUTLIER_CHECK`
    (single-centroid distance) already does and what this feature is meant to improve on by using
    a same-shape-but-richer nearest-neighbor comparison instead.
- **Baseline size (5000, not the directory's normal 1000)**: user-specified, to give the corpus
  more representative coverage per field than the day-to-day directory's default population size
  would.

## Batch scoping: none — truncate-and-reload is the operational model

- **Decision**: No `batch_id` column, no watermark/state table. The new checkpoint always
  validates whatever is currently in `legal.lawyer`. The expected operator workflow is
  truncate-then-reload (`generate_synthetic_data.py --truncate`) before each check run.
- **Rationale**: Two more elaborate alternatives were investigated and explicitly rejected by the
  user in favor of this simpler model:
  - *A `legal.quality_watermark` table tracking `last_checked_id`*, with the new checkpoint
    scoped to a `WHERE id > watermark` query asset — worked, but added a stateful table and
    "did the last run succeed" bookkeeping the user judged unnecessary.
  - *A `batch_id` column + GX's native `PartitionerColumnValue` partitioner*, resolving "latest"
    via `SELECT max(batch_id)` and `checkpoint.run(batch_parameters={"batch_id": ...})` — this was
    confirmed technically feasible by reading
    `great_expectations/datasource/fluent/sql_datasource.py` directly (`PartitionerColumnValue`
    maps to `SqlPartitionerColumnValue`; `_SQLAsset.add_batch_definition(..., validate_partitioner=False)`
    is required to bypass the date-only assertion in `validate_batch_definition`), and is a more
    "GX-native" mechanism than a hand-rolled watermark — but the user still preferred the simpler
    truncate-and-reload model with no partitioning concept at all.
  - Both alternatives are recorded here in case incremental (non-truncating) loads become a real
    requirement later; the truncate-and-reload model is deliberately the simplest option that
    satisfies the current spec.

## Custom Expectation vs. the existing `UnexpectedRowsExpectation` pattern

- **Decision**: Implement the new semantic check as a custom `ColumnMapExpectation`
  (`ExpectColumnEmbeddingToMatchReferenceSet`) backed by a `ColumnMapMetricProvider` using
  `@column_condition_partial(engine=SqlAlchemyExecutionEngine)`, rather than the existing
  project's `UnexpectedRowsExpectation`/raw-SQL pattern (`src/quality/similarity_checks.py`).
- **Rationale**: Directly verified against this project's own generated Data Docs report
  (`gx/uncommitted/data_docs/local_site/validations/lawyer_suite/__none__/.../pg_quality-lawyer.html`)
  that the existing 3 `UnexpectedRowsExpectation`-based checks run and pass/fail correctly in the
  raw validation JSON but render as literally `content_block_type | styling | markdown` —
  unrendered dict keys — in the HTML report; zero information about *why* a check failed reaches
  a human reader. Root cause, read directly from
  `great_expectations/expectations/core/unexpected_rows_expectation.py`: this expectation type's
  `_validate` returns a non-standard result shape (no `partial_unexpected_list` /
  `unexpected_count`), so GX's built-in `_diagnostic_unexpected_table_renderer` (which draws the
  failing-rows table for every other expectation type) finds nothing to render. This is
  structural, not a `result_format` misconfiguration, and is exactly the "GX docs don't show
  anything about semantic checks" gap the user found and asked to fix.
- **How the custom Expectation gets a better report for free**: `ColumnMapExpectation` requests
  `unexpected_count`/`unexpected_index_list`/`unexpected_index_query` automatically based on
  `result_format` (confirmed in `great_expectations/expectations/expectation.py`,
  `get_validation_dependencies` + `_format_map_output`), which the generic
  `_diagnostic_unexpected_table_renderer` *does* know how to draw — no custom renderer code
  needed. `unexpected_index_column_names` (confirmed present in this GX version) additionally
  lets the failing-rows table show the row's `id` and the original source text (e.g. `title`)
  instead of the raw 384-float embedding — directly satisfying the spec's requirement that a
  failure show "which record and attribute," not a bare count.
- **Where the SQL condition comes from**: confirmed via
  `great_expectations/expectations/metrics/map_metric_provider/column_condition_partial.py` that
  the decorated `_sqlalchemy` function receives the real batch selectable (`_table`) and the
  actual SQLAlchemy column, not just a fixed expression shape — so an arbitrary derived condition
  (a correlated `EXISTS` subquery against `legal.lawyer_embedding`, filtered by `field_name` and
  pgvector's `<=>` cosine-distance operator) is fully expressible, following the same
  parameter-passing pattern the built-in `ColumnValuesInSet` metric already uses for its
  `value_set` parameter.
- **Alternatives considered**:
  - *Keep using `UnexpectedRowsExpectation`* — rejected: this is precisely the mechanism that
    produces the blank/broken Data Docs rendering the user asked to fix.
  - *`QueryExpectation`/`BatchExpectation`* — rejected: table-level only (same category as
    `UnexpectedRowsExpectation`), no automatic per-row unexpected-list/index rendering.
  - *Custom Data Docs renderer for `UnexpectedRowsExpectation`* — rejected as more effort for a
    worse result than switching expectation types: would require hand-writing renderer code to
    reconstruct what `ColumnMapExpectation` already provides for free.
- **Where the class lives**: `gx/plugins/expectations/` (new directory). Confirmed by reading
  `abstract_data_context.py` and `render/renderer/site_builder.py` that GX does **not**
  auto-discover custom Expectation classes from `plugins_directory` — it only adds that path to
  `sys.path`, and separately scans `plugins/custom_data_docs/{styles,views}` for Data-Docs
  CSS/template overrides. The class must still be imported explicitly wherever the suite is built
  (`src/quality/reference_checks.py` / `src/quality/suite.py`), exactly like
  `UnexpectedRowsExpectation` is imported today.

## Cosine-distance threshold

- **Decision**: `0.7` (pgvector `<=>` cosine distance; lower = more similar).
- **Rationale**: User-specified, revising an initial `0.5` starting point upward after review.
  Kept as a single named constant (`REFERENCE_DISTANCE_THRESHOLD`) in `reference_checks.py`,
  matching the existing project's convention of naming and co-locating its similarity thresholds
  (`NAME_SIMILARITY_THRESHOLD` / `OUTLIER_DISTANCE_THRESHOLD` in `similarity_checks.py`) so it's
  easy to find and tune later.
- **Alternatives considered**: A per-column threshold (categorical columns like `title` might
  reasonably warrant a tighter threshold than narrative columns like `experience`) — rejected for
  this iteration as unnecessary complexity; a single global threshold is simpler and can be
  revisited if false-positive/negative rates in practice warrant per-column tuning.
