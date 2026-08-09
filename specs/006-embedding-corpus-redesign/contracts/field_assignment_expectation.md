# Contract: field-assignment Great Expectations custom expectation

Replaces `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`. This
document is the input/output contract the checkpoint runner (`src/quality/run_batch_checks.py`)
and the suite builder (`src/quality/suite.py`) code against; implementation lives in the
implementation phase, not here.

## Input

The expectation is configured once per embedded field, same pattern as today
(`src/quality/reference_checks.py`):

| kwarg | type | meaning |
|---|---|---|
| `column` | `str` | the `legal.lawyer` column to validate, e.g. `"title"` |
| `min_reference_examples` | `int` | coverage floor for this field (default from `MIN_REFERENCE_EXAMPLES` in `src/config.py`) |

No `field_name` kwarg is needed (unlike the expectation it replaces) — `column` already names
both the source column and the corpus column pair to compare against, since both now share the
same name by construction (contract: `reference_corpus_schema.md` invariant 1).

No `distance_threshold` kwarg — this expectation is a relative (argmin) check, not an absolute
cosine-distance cutoff, per the original research doc §6.1/§6.2 (T2, "field assignment: argmin
bucket ≠ the column it is stored in — no threshold at all").

## Behavior (per checkpoint run, not per row)

1. Compute coverage for every embedded field (`FieldCoverage` in data-model.md). If `column`'s
   coverage is below `min_reference_examples`, every row is reported `not_checkable` for this
   field and the expectation contributes no failures for it (see Result below).
2. For every row and every embedded field, pull the current text from `legal.lawyer` directly
   (no join, no separate vector table), encode it in one batched pass, write it to the run-scoped
   scratch table (data-model.md `ValidationVector`).
3. For each row's `column` value, compute the nearest distance to every embedded field's corpus
   bucket (cross join + `MIN()`, no vector index — research.md R2). If the nearest bucket is not
   `column` itself, the row is a failure (`FieldAssignmentFinding.is_mismatch = true`).

## Result

Per the project's existing convention (`unexpected_index_column_names` set on the Checkpoint,
not per-expectation — see the module docstring this replaces), a failing row's report MUST
surface:

- the row identifier (`id`)
- the offending value (`column`'s current text)
- `nearest_field` — which field bucket it matched instead
- `nearest_reference_text` — the specific curated example that produced the nearest match
  (this is the FR-002 requirement; the expectation this one replaces could not do this)

A field marked `not_checkable` for this run MUST appear in the checkpoint's console/Data Docs
output as a distinct state, never folded into either the pass count or the fail count (FR-007).

## Compatibility notes

- `catch_exceptions=False` must remain set for this expectation (existing practice, alternatives
  doc §9.2 trap 1) — a bug in the Python-side encoding step must be visible, not silently reported
  as a data failure.
- The overall checkpoint's pass/fail exit code contract (Constitution Principle V) is unchanged:
  any `is_mismatch = true` finding on a checkable field fails the run; `not_checkable` fields
  never do.
