# Feature Specification: Reference-Embedding Match Integrity (Decoupled from lawyer.id)

**Feature Branch**: `004-reference-embedding-integrity`

**Created**: 2026-08-05

**Status**: Draft

**Input**: User description: "Review the vector similarity logic and embedding generation logic. Make sure the code doesn't bounds to the lawyer.id column. The idea is to have a curated table of embeddings and during GE check just compare data with embedding values. So if we have a lawyer.title we need to compare with title_embedding column, we should care about id correlation etc."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Curated reference set stays a per-field corpus, not a per-record mirror (Priority: P1)

A data-quality engineer curates a set of known-good embeddings (one bucket per descriptive
field, e.g. `title`, `practice_areas`) that represents "what good looks like" for that field.
When a Great Expectations quality run checks a `legal.lawyer` record's `title`, it must compare
that record's `title_embedding` against the curated `title` bucket as a set — not against any
single lawyer record identified by `id`. Adding, removing, or renumbering `legal.lawyer` rows
must never change which reference vectors a check compares against.

**Why this priority**: This is the core correctness guarantee the user is asking to verify —
without it, "reference match" checks could silently degrade into "matches one specific lawyer
record," which defeats the purpose of a curated reference corpus and breaks the moment that
record is edited, reloaded, or deleted.

**Independent Test**: Truncate and reload `legal.lawyer` (new `id` values for every row) without
touching the curated reference table; every reference-match check must produce the same pass/fail
outcome as before the reload, for the same descriptive field values.

**Acceptance Scenarios**:

1. **Given** a curated reference bucket for field `title` containing N vectors, **When** a
   `legal.lawyer` row's `title_embedding` is within the configured distance threshold of any one
   of those N vectors, **Then** the row passes the check regardless of that row's `id` value.
2. **Given** the same curated reference bucket, **When** `legal.lawyer.id` values are reassigned
   (e.g. via a full reload of the table), **Then** every row's pass/fail outcome for the
   reference-match check is unchanged, because the check never reads or filters by `id`.
3. **Given** a descriptive field (e.g. `title`) and its sibling embedding column (`title_embedding`),
   **When** the reference-match check runs, **Then** it selects the reference bucket to compare
   against by field name (e.g. `field_name = 'title'`) alone, never by joining or matching on
   `lawyer.id`.

---

### User Story 2 - Per-row embedding lookups remain the only place `id` is used, and only for row identity (Priority: P2)

A reviewer auditing the quality-check code needs to distinguish two legitimately different uses
of `id`: (a) joining a lawyer's descriptive columns to that *same* lawyer's own embedding row
(row identity — necessary and correct), versus (b) using `id` to decide which curated reference
vectors are eligible for comparison (row binding — the anti-pattern this feature must rule out).
The review must confirm every embedding-comparison code path falls into bucket (a) or is free of
`id` entirely, and none falls into bucket (b).

**Why this priority**: Distinguishing these two is what makes "don't bind to lawyer.id" a
precise, checkable rule rather than a vague aspiration; without this distinction, a reviewer
could mistakenly "fix" a legitimate row-identity join and break the pipeline.

**Independent Test**: For every SQL query and expectation class involved in similarity or
reference-embedding checks, classify its use of `id`/`lawyer_id` as "row-identity join" or "N/A,"
and confirm none uses `id` to scope, filter, or select which curated reference embeddings apply.

**Acceptance Scenarios**:

1. **Given** the near-duplicate and semantic-outlier similarity checks (which compare one lawyer
   row's embedding to other lawyer rows' embeddings or to a table-wide centroid), **When** they
   join on `lawyer_id`, **Then** that join is classified as row-identity (matching each row to
   its own embedding), not as reference-set binding.
2. **Given** the reference-match expectation, **When** it is inspected for any reference to
   `lawyer.id` or `lawyer_id`, **Then** none is found in the reference-selection logic.

---

### User Story 3 - Any embedded descriptive column can be checked this way, not just `title` (Priority: P3)

A maintainer adds a new embedded descriptive column (following the project's existing
single-source-of-truth column registration process) and expects the same reference-match
pattern — "compare `<column>` via `<column>_embedding` against the curated `<column>` reference
bucket" — to apply uniformly, without column-specific wiring.

**Why this priority**: Confirms the decoupling is a general property of the design, not something
that happens to hold only for the `title` example the user gave.

**Independent Test**: For every embedded column currently registered, confirm a corresponding
reference-match check exists and follows the identical field-name-based comparison pattern with
no per-column special-casing that reintroduces an `id` dependency.

**Acceptance Scenarios**:

1. **Given** the set of descriptive columns marked as embedded, **When** the reference-match
   checks are enumerated, **Then** each embedded column has exactly one corresponding check, and
   all checks share the same id-free comparison logic differing only by field name.

### Edge Cases

- What happens when the curated reference bucket for a field is empty (no reference vectors
  loaded yet)? The check must fail closed (no reference vector = no match), not silently pass.
- What happens when a descriptive column's embedding is `NULL` on a given row (e.g. missing
  source text)? This is already covered by a separate null-consistency check and must not be
  conflated with the reference-match check's own pass/fail logic.
- What happens if two different embedded columns happen to have numerically similar reference
  vectors? Reference buckets are selected strictly by field name, so cross-field bleed must not
  occur regardless of vector similarity.
- What happens when the curated reference table is rebuilt from a fresh snapshot of
  `legal.lawyer` (whose `id` values differ from the previous snapshot)? Downstream checks must be
  unaffected by the source rows' `id` values, since the reference table itself does not retain
  `id`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The reference-embedding comparison logic MUST select which curated reference
  vectors to compare against using only the descriptive field's name (e.g. `title`), never
  `legal.lawyer.id` or any per-record identifier.
- **FR-002**: The curated reference-embedding table MUST NOT store or require a foreign key to
  `legal.lawyer.id`, and MUST remain valid and unchanged across reloads, truncations, or
  renumbering of `legal.lawyer`.
- **FR-003**: For each embedded descriptive column, the quality check MUST compare that column's
  row-level embedding (e.g. `title_embedding`) against the curated reference bucket for that same
  field name, and report the source column's real value (not a raw vector) on failure.
- **FR-004**: Row-level joins that associate a lawyer record with its own per-row embedding
  (row-identity joins) are permitted to use `lawyer_id`/`id`, and MUST be documented as distinct
  from reference-bucket selection so future reviewers do not conflate the two.
- **FR-005**: A row MUST pass the reference-match check only if at least one reference vector in
  that field's curated bucket is within the configured similarity threshold; an empty bucket for
  that field MUST result in every row failing (fail closed), not an automatic pass.
- **FR-006**: The set of reference-match checks MUST cover every column currently marked as
  embedded in the project's column registry, with no column-specific exceptions to the id-free
  comparison rule.
- **FR-007**: The review MUST produce a documented audit (covering every similarity/reference SQL
  query and expectation class) that explicitly classifies each use of `id`/`lawyer_id` as
  row-identity or reference-binding, and confirms no reference-binding use exists.

### Key Entities

- **Curated reference embedding**: A known-good vector for one descriptive field (identified by
  field name, e.g. `title`), grouped into a per-field bucket; not tied to any specific lawyer
  record.
- **Lawyer record**: A descriptive attorney entry (`legal.lawyer`), identified by `id`, that owns
  exactly one per-row embedding set.
- **Per-row embedding**: The vector representation of one lawyer record's own descriptive field
  values, associated with that record via row identity only.
- **Reference-match check**: A per-embedded-column quality check comparing a lawyer record's
  per-row embedding for a field against that field's curated reference bucket.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of embedded descriptive columns have a reference-match check whose reference
  selection logic contains zero references to `lawyer.id`/`lawyer_id`.
- **SC-002**: Reloading `legal.lawyer` with entirely new `id` values produces identical
  reference-match pass/fail results for unchanged descriptive field values, verified for every
  embedded column.
- **SC-003**: The audit produced by this review classifies 100% of `id`/`lawyer_id` references
  across the similarity and reference-embedding code paths as row-identity, with zero classified
  as reference-binding.
- **SC-004**: An empty curated reference bucket for any field causes every row to fail that
  field's reference-match check (fail closed), verified for every embedded column.

## Assumptions

- The existing per-row embedding table (keyed by `lawyer_id`) and its join to `legal.lawyer` for
  row identity is out of scope for removal — this feature reviews and, where needed, hardens the
  *reference-bucket* comparison path, not the row-identity join itself.
- "GE check" refers to the project's existing Great Expectations reference-embedding expectation
  (comparing a descriptive column's embedding against a curated per-field reference set), not a
  new quality-check framework.
- The curated reference table already exists as a standalone corpus grouped by field name; this
  feature is a verification/hardening pass over that design plus any gaps found, not a from-scratch
  rebuild.
- No new embedded columns are being added as part of this feature; the "any embedded column"
  requirement (FR-006) applies to the currently registered set of columns.
