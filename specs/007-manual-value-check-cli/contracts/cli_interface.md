# Contract: Manual Value Field-Match CLI

## Invocation

```
python -m src.quality.check_value
```

No arguments, flags, or environment variables beyond the project's existing database connection
config (`src/db.py::get_database_url()`) are required. This is an interactive-only tool (research
R3) — there is no non-interactive/scripted invocation form in this feature's scope.

## Session contract

1. **Startup**: the tool connects to the database, computes the current checkable-field list
   (`coverage_checks.checkable_and_not_checkable_fields`), and prints it as a numbered menu.
   - If a field previously had coverage but currently has none, it simply does not appear —
     no error, no stale entries.
   - If zero fields are currently checkable, the tool prints that explicitly and exits (nothing
     to check) rather than presenting an empty menu.
2. **Field selection**: prompts the reviewer to choose one field from the printed menu (by number
   or by name). An out-of-range or unrecognized selection re-prompts with a message; it does not
   crash or silently default.
3. **Value entry**: prompts for the value to check. An empty/whitespace-only entry re-prompts
   (FR-006) rather than proceeding.
4. **Result**: prints exactly one of:
   - `PASS — "<value>" matches <field>` (nearest field == selected field), or
   - `FAIL — "<value>" looks like <nearest_field>, not <selected field>` (nearest field != selected field, naming the nearest field per FR-005).
5. **Loop or exit**: after a result, prompts whether to check another value. Answering to
   continue returns to step 2 (menu is not re-computed mid-session unless the reviewer restarts
   the tool — coverage is read once per launch, consistent with a single ad hoc review session).
   Answering to stop (or entering `q`/EOF) ends the session cleanly with exit code 0.

## Function contract: `src/quality/field_match.py`

```python
def classify_value(engine: Engine, text: str, model: SentenceTransformer | None = None) -> ClassificationResult:
    """Embed `text` and return its nearest checkable field and that field's cosine distance.

    Reads legal.lawyer_reference_corpus only; writes nothing anywhere.
    Raises ValueError if `text` is empty/whitespace-only.
    """
```

- **Input**: non-empty `text` string; a SQLAlchemy `Engine` for the existing Postgres connection;
  optionally a pre-loaded `SentenceTransformer` (mirrors `encode_batch.encode_current_batch`'s
  signature so a caller running many checks in one process can reuse one loaded model).
- **Output**: `ClassificationResult(nearest_field: str, nearest_distance: float)` — see
  `data-model.md` `CheckResult` (this is the piece of `CheckResult` this function is responsible
  for; the caller in `check_value.py` adds `selected_field` and derives `verdict`).
- **Side effects**: none — no INSERT/UPDATE/DELETE, no writes to `legal.lawyer_validation_vectors`
  or any other table (FR-009). Only ever issues `SELECT` statements against
  `legal.lawyer_reference_corpus`.
- **Errors**: raises rather than returning a sentinel if `text` is blank, or if zero checkable
  fields have any reference-corpus coverage at all (distinct from "one specific field is
  uncheckable" — see below).

## Function contract: `src/quality/coverage_checks.py` (existing, reused unchanged)

`checkable_and_not_checkable_fields(engine, min_reference_examples=MIN_REFERENCE_EXAMPLES) ->
(list[str], list[str])` is reused as-is to drive the CLI's menu (checkable fields only) and to
implement FR-007 (refuse a field with insufficient coverage, with an explanatory message, instead
of ever calling `classify_value` against it as the "selected" side of a comparison).
