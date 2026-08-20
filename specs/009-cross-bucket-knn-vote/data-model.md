# Data Model: Cross-Bucket k-NN Vote for Field-Assignment Checking

No schema changes. This feature introduces one new in-memory/result-shape entity, computed at
validation time from existing tables (`legal.lawyer_reference_corpus`,
`legal.lawyer_validation_vectors`, both established by spec 006 — see that feature's
`data-model.md` for their column-level shape, unchanged here).

## FieldAssignmentVote

The result of comparing one row's `practice_areas` or `education` value against both pilot
fields' reference buckets.

| Field | Type | Meaning |
|---|---|---|
| `lawyer_id` | `int` | the row being evaluated (absent for a manual CLI check — see `ManualVoteResult` below) |
| `own_field` | `str` | the field the value is actually stored in (`"practice_areas"` or `"education"`) |
| `own_field_score` | `float` | k-th-nearest-neighbor cosine distance from the value's vector to `own_field`'s bucket |
| `other_field` | `str` | the other pilot field (whichever of the two `own_field` is not) |
| `other_field_score` | `float` | k-th-nearest-neighbor cosine distance to `other_field`'s bucket |
| `margin` | `float` | `abs(own_field_score - other_field_score)` |
| `winning_field` | `str` | whichever of `own_field`/`other_field` has the smaller score |
| `outcome` | `enum {pass, mismatch, not_checkable}` | decision rule from `research.md` R4 |
| `nearest_reference_text` | `str \| None` | present only when `outcome = mismatch`: the single closest reference example's source text within `winning_field`'s bucket, for debuggability (carries forward spec 006 FR-002) |

**Validation / derivation rules** (from `research.md` R4):

- `outcome = pass` iff `winning_field == own_field` and `margin >= VOTE_MARGIN`.
- `outcome = mismatch` iff `winning_field != own_field` and `margin >= VOTE_MARGIN`.
- `outcome = not_checkable` iff `margin < VOTE_MARGIN` (inconclusive vote), **or** either bucket
  has fewer than `K_NEIGHBORS` reference examples (thin-bucket case, distinct reason — see
  `ThinBucketNotCheckable` below, carried forward unchanged from spec 006).
- A row/field with a null/empty value produces no `FieldAssignmentVote` at all (no comparison
  attempted, unchanged from existing behavior).

## ManualVoteResult

Same shape as `FieldAssignmentVote` but without `lawyer_id` (the manual CLI value has no row of
its own — mirrors the existing `ClassificationResult` dataclass in `src/quality/field_match.py`,
which this extends rather than replaces for the pilot pair).

| Field | Type | Meaning |
|---|---|---|
| `selected_field` | `str` | the field the reviewer chose to check against (renamed from `FieldAssignmentVote.own_field` for the CLI's framing) |
| *(all other fields same as `FieldAssignmentVote`, minus `lawyer_id`)* | | |

## Reused, unchanged entities (from spec 006)

- **Reference Corpus Field Bucket** (`legal.lawyer_reference_corpus.<field>` /
  `<field>_vector`): read-only in this feature, queried with `ORDER BY ... LIMIT :k` instead of
  the existing `MIN()`/argmin query, for `practice_areas` and `education` only.
- **Validation Vector** (`legal.lawyer_validation_vectors`): read-only in this feature, same
  lookup key (`lawyer_id`, `field_name`) as the existing expectation.
- **ThinBucketNotCheckable**: the existing spec 006 "insufficient coverage" reason
  (`checkable_and_not_checkable_fields()` in `src/quality/coverage_checks.py`). Unchanged — a
  pilot field below `MIN_REFERENCE_EXAMPLES` (equivalently, below `K_NEIGHBORS`, since the two are
  kept equal per `research.md` R3) is excluded from the suite entirely before any vote is
  attempted, the same way it is today.

## New configuration constants (`src/config.py`)

| Name | Type | Default | Meaning |
|---|---|---|---|
| `KNN_VOTE_FIELD_PAIR` | `tuple[str, str]` | `("practice_areas", "education")` | the two fields this pilot's vote runs between |
| `K_NEIGHBORS` | `int` | `MIN_REFERENCE_EXAMPLES` (`10`) | k in "k-th nearest neighbor" — see `research.md` R3 |
| `VOTE_MARGIN` | `float` | `0.05` | cosine-distance margin below which the vote is inconclusive — see `research.md` R4 (explicitly a placeholder pending empirical tuning) |
