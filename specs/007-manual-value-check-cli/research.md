# Research: Manual Value Field-Match CLI

No `NEEDS CLARIFICATION` markers remained in the Technical Context — this feature is a small,
additive extension of an existing, well-understood mechanism (the
`ExpectColumnValueMatchesOwnFieldBucket` classification). The items below record the decisions
made in filling out the plan, for traceability.

## R1: How to classify a manually-entered value that has no row/`lawyer_id`

**Decision**: Embed the entered string in-process with the same shared
`sentence-transformers` model (`EMBEDDING_MODEL_NAME`, `all-MiniLM-L6-v2`) used everywhere else in
the project, then run a single ad hoc SQL query that computes, for every checkable field, the
minimum cosine distance (`<=>`) between the entered vector and that field's non-null vector
column in `legal.lawyer_reference_corpus`, and picks the field with the smallest distance.

**Rationale**: `nearest_match()` in
`gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py` already implements
this exact "nearest corpus field bucket" ranking, but it is wired to look up a row's
already-persisted vector from `legal.lawyer_validation_vectors` by `(lawyer_id, field_name)`. A
manually-typed value has neither — it must be embedded fresh and compared directly, without ever
being written to a table. The comparison math (cosine distance across every checkable field's
corpus bucket, argmin wins) is identical; only where the query's own vector comes from differs
(a bind parameter cast to `vector` instead of a `legal.lawyer_validation_vectors` lookup).

**Alternatives considered**:
- *Insert a throwaway row into `legal.lawyer` and reuse `run_batch_checks.py` end-to-end.*
  Rejected: violates FR-009 (no writes) and is far slower (encodes the whole batch, runs a full
  checkpoint) for a single ad hoc value.
- *Insert into `legal.lawyer_validation_vectors` only, then call `nearest_match()` unchanged.*
  Rejected: still a write (even if to a scratch table), and races with any concurrent checkpoint
  run truncating/repopulating that same run-scoped table (see `encode_batch.py`'s
  `TRUNCATE`/repopulate cycle) — not safe for an interactive tool that outlives a single
  checkpoint run.
- *Duplicate the ranking SQL as a one-off inline query in `check_value.py`.* Adopted, but as a
  small shared helper (`field_match.py`) rather than inline in the CLI script, since the same
  "classify one vector" logic is worth keeping in one place per Constitution Principle IV, even
  though it isn't wired through `EMBEDDED_COLUMNS`-shaped config.

## R2: Which fields are selectable

**Decision**: Reuse `src/quality/coverage_checks.py`'s `checkable_and_not_checkable_fields()` to
split `EMBEDDED_COLUMNS` into checkable vs. not-checkable by `MIN_REFERENCE_EXAMPLES` coverage,
and only offer the checkable ones in the CLI's selection prompt (FR-001, FR-007, edge case on
insufficient coverage).

**Rationale**: This is the exact function `run_batch_checks.py` already uses to decide which
fields get a field-assignment expectation at all — reusing it guarantees the CLI's notion of
"checkable" never drifts from the batch pipeline's.

**Alternatives considered**: Recomputing coverage inline — rejected as duplicated logic.

## R3: Interactive loop style

**Decision**: A plain stdlib `input()`-driven REPL (`python -m src.quality.check_value`): print
the numbered list of checkable fields, prompt for a selection, prompt for a value, print the
verdict, then loop (prompt again or exit on blank/`q`).

**Rationale**: Matches the project's existing "no CLI framework" style
(`python -m src.quality.run_checks` takes no flags at all) and needs no new dependency. The spec
requires no scripting/non-interactive mode (User Story 3, FR-008), just an interactive session.

**Alternatives considered**: `argparse`/`click` single-shot invocation (`--field title --value
"Partner"`). Rejected as unnecessary for the stated need (SC-003: a reviewer with no schema
knowledge should be *guided* to a valid field, which favors an interactive prompt over
memorizing flags) — nothing in the spec asks for a non-interactive/scriptable mode, so it's out
of scope rather than a default worth building now.
