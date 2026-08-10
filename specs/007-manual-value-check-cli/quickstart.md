# Quickstart: Manual Value Field-Match CLI

Validates the feature end-to-end using the scenarios from `spec.md`'s User Stories.

## Prerequisites

- Docker Compose stack running with the seeded `legal.lawyer_reference_corpus` populated (same
  environment used by `python -m src.quality.run_checks`).
- Project virtualenv active (`source .venv/bin/activate`) with `requirements.txt` installed.
- `.env` configured with the database connection (see `.env.example`), same as every other
  `src/quality` script.

## Scenario 1 — PASS on a value that matches its selected field (User Story 1, AS1)

```
python -m src.quality.check_value
```

1. From the printed menu, select `title`.
2. Enter the value: `Partner`
3. **Expected**: `PASS — "Partner" matches title`

## Scenario 2 — FAIL, naming the actual match (User Story 1 AS2 + User Story 2 AS1)

Continue the same session (or start a new one):

1. Select `office`.
2. Enter the value: `Mergers & Acquisitions`
3. **Expected**: `FAIL — "Mergers & Acquisitions" looks like practice_areas, not office`

## Scenario 3 — Run a second check without restarting (User Story 1 AS3)

1. After Scenario 2's result, answer "yes" (or equivalent) to the "check another value?" prompt.
2. Confirm the field menu appears again and a new field/value can be entered.
3. Repeat Scenario 1's input and confirm the same PASS result.

## Scenario 4 — Guided field selection for an unfamiliar reviewer (User Story 3)

1. Start the tool fresh.
2. **Expected**: before any value is requested, a numbered list of checkable field names is
   printed (no need to already know a valid field name).

## Scenario 5 — Insufficient coverage is reported, not silently checked (Edge Case)

Requires a test environment where at least one embedded field's reference-corpus coverage has
been dropped below `MIN_REFERENCE_EXAMPLES` (see `src/config.py`), e.g. by truncating that
field's vector column in `legal.lawyer_reference_corpus` in a scratch/test database — do not do
this against a shared environment.

1. Start the tool.
2. **Expected**: the under-covered field does not appear in the selectable menu at all.

## Scenario 6 — Empty value is rejected (Edge Case)

1. Start the tool, select any checkable field.
2. At the value prompt, press Enter without typing anything.
3. **Expected**: the tool re-prompts for a value instead of proceeding or crashing.

## Verifying no data was modified (FR-009 / SC-004)

Before and after running all scenarios above, confirm no rows changed:

```sql
SELECT count(*) FROM legal.lawyer;
SELECT count(*) FROM legal.lawyer_reference_corpus;
SELECT count(*) FROM legal.lawyer_validation_vectors;
```

All three counts must be identical before and after this feature's CLI is exercised.

## Related references

- Interface contract: [contracts/cli_interface.md](./contracts/cli_interface.md)
- Data/entity shapes: [data-model.md](./data-model.md)
- Design rationale: [research.md](./research.md)
