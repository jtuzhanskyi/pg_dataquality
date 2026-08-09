# Contract: `legal.lawyer_reference_corpus` schema

This is the schema contract every downstream consumer (corpus build script, field-assignment
expectation, coverage check) codes against. Column set is generated from
`src.config.COLUMNS` (`embed == True`) — do not hand-maintain a duplicate list.

```sql
CREATE TABLE legal.lawyer_reference_corpus (
    id           BIGSERIAL PRIMARY KEY,
    -- one (<field>, <field>_vector) pair per entry in src.config.COLUMNS where embed = True,
    -- e.g. for "representative_matters":
    representative_matters         TEXT,
    representative_matters_vector  vector(384),
    -- ... one pair per remaining embedded field ...
    curated_by   TEXT NOT NULL,
    approved_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Deliberately no vector index (see research.md R2) and no FK to legal.lawyer.id
-- (deliberate decoupling, same rationale as the table this replaces).
```

## Invariants callers may rely on

1. For any embedded field `f`, column `f` is `TEXT` and column `f || '_vector'` is
   `vector(384)`; they are both null or both non-null for a given row (enforced by the build
   script, not a DB constraint).
2. `COUNT(f_vector) FROM legal.lawyer_reference_corpus` is the authoritative "coverage" figure
   for field `f` — nothing else computes or caches this number.
3. No row in this table has a foreign key relationship to `legal.lawyer`. Truncating or
   reloading `legal.lawyer` never affects this table, and vice versa.
4. Rebuilding the corpus (re-running the build script) must be safe to run repeatedly without
   manual cleanup — either truncate-and-reload or an idempotent upsert, per constitution
   Principle II.

## What callers must NOT do

- Must not add a `field_name`-style discriminator column — the field is the column name itself,
  not a row value (this is what distinguishes this table from the EAV shape it replaces).
- Must not read or write a per-row vector for `legal.lawyer` records anywhere else — this table
  and the run-scoped scratch table (see `field_assignment_expectation.md`) are the only two
  places a vector exists in this design.
