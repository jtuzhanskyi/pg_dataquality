# Contract: `ExpectColumnValueMatchesFieldBucketByKnnVote`

New Great Expectations custom expectation, added alongside (not replacing)
`ExpectColumnValueMatchesOwnFieldBucket` (spec 006, contract:
`../006-embedding-corpus-redesign/contracts/field_assignment_expectation.md`). Registered only
for the two fields in `KNN_VOTE_FIELD_PAIR` (`src/config.py`); every other checkable field keeps
using the existing expectation, untouched.

## Input

| kwarg | type | meaning |
|---|---|---|
| `column` | `str` | the `legal.lawyer` column to validate — must be one of `KNN_VOTE_FIELD_PAIR` (`"practice_areas"` or `"education"`) |
| `k` | `int` | neighbors to use for the k-th-NN score (default `K_NEIGHBORS` from `src/config.py`) |
| `margin` | `float` | minimum score gap to call a clear win (default `VOTE_MARGIN` from `src/config.py`) |

No `field_name` kwarg (same rationale as the expectation it complements — `column` already names
both the source column and the matching corpus column pair). No absolute distance-threshold kwarg
— like its predecessor, this is a relative (margin-based) check, not a cutoff.

## Behavior (per checkpoint run, then per row)

1. Coverage precheck (unchanged, reused from spec 006): if either field in `KNN_VOTE_FIELD_PAIR`
   has fewer than `k` reference examples, that field is excluded from the suite entirely for this
   run and reported `not_checkable` for the existing "insufficient coverage" reason — no vote is
   attempted, same as today's `MIN_REFERENCE_EXAMPLES` gate.
2. For each row, pull the row's already validation-time-encoded vector for `column` from
   `legal.lawyer_validation_vectors` (same lookup as the expectation it complements — no new
   encoding step).
3. Compute `own_field_score` = cosine distance to the k-th nearest example in `column`'s own
   bucket; `other_field_score` = cosine distance to the k-th nearest example in the other field in
   `KNN_VOTE_FIELD_PAIR`'s bucket (both via `ORDER BY vector <=> :v ASC LIMIT :k`, no vector
   index — same deliberate choice as the rest of `legal.lawyer_reference_corpus`).
4. Apply the decision rule (`research.md` R4 / `data-model.md` `FieldAssignmentVote.outcome`):
   - `margin < margin_kwarg` → inconclusive → row does **not** count as a failure, but is flagged
     `not_checkable` in the run's report (a third, distinct state — see Result below).
   - `own_field_score` wins by at least `margin_kwarg` → row passes.
   - the other field's score wins by at least `margin_kwarg` → row fails (mismatch).

## Result

Reusing the project's existing `unexpected_index_column_names`-on-the-Checkpoint convention (not
per-expectation), a failing row's report MUST surface:

- the row identifier (`id`)
- the offending value (`column`'s current text)
- `winning_field` — the other pilot field that won the vote
- `nearest_reference_text` — the single closest reference example's source text within
  `winning_field`'s bucket (not the k-th — the closest one is what a human reviewer wants to see)
- `own_field_score` / `other_field_score` / `margin` — so a reviewer can judge how close the call
  was, not just that it happened

Inconclusive (`not_checkable`-by-margin) rows MUST be reported in a way distinguishable from
`not_checkable`-by-thin-bucket (Step 1 above) — different reason string — and MUST NOT be counted
as either a pass or a fail in the checkpoint's success/failure determination, consistent with
Constitution Principle V's "unambiguous pass/fail" requirement applying to the checkable
population, not to rows explicitly carved out as not-checkable.

## Compatibility notes

- `catch_exceptions=False` must remain set wherever this expectation is added to a suite (same
  existing-practice requirement as `ExpectColumnValueMatchesOwnFieldBucket`).
- This expectation coexists in the same suite/checkpoint as `ExpectColumnValueMatchesOwnFieldBucket`
  for the other ten embedded fields — `src/quality/reference_checks.py::build_reference_checks()`
  is the single place that decides, per field, which of the two expectation types to emit.
- The overall checkpoint's pass/fail exit-code contract is unchanged: any `mismatch` finding for
  `practice_areas` or `education` fails the run, exactly as a mismatch on any other checkable
  field already does; a `not_checkable` result (either reason) never does.
