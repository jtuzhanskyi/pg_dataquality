# Feature Specification: Drop Stored Lawyer Embeddings and Readable Quality Reports

**Feature Branch**: `003-drop-embeddings-readable-reports`

**Created**: 2026-08-05

**Status**: Draft

**Input**: User description: "Drop all embedding columns from 'legal.lawyer'. Update GE Report to replace vector value in 'Unexpected value' with actual value from incoming data."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Remove stored embedding columns from the lawyer directory (Priority: P1)

As the team operating the lawyer directory database, I want the per-row vector embedding columns removed from the `legal.lawyer` table so that the table only stores the descriptive attorney data it is the system of record for, and storage/maintenance overhead from persisting one vector per embedded attribute per attorney is eliminated.

**Why this priority**: This is the structural change the rest of the feature depends on; without it there is nothing for the report-readability improvement to apply to.

**Independent Test**: Can be fully tested by inspecting the `legal.lawyer` table definition after the change and confirming no vector/embedding columns or their indexes remain, while every non-embedding attribute (name, firm_name, title, email, office, practice_areas, phone, experience, representative_matters, education, bar_admissions, recognitions, publications, languages) is still present and unaffected.

**Acceptance Scenarios**:

1. **Given** the `legal.lawyer` table currently has a vector embedding column for every embedded attribute, **When** the change is applied, **Then** none of those embedding columns (or indexes built on them) exist on `legal.lawyer` any longer.
2. **Given** existing attorney records with populated descriptive attributes, **When** the embedding columns are removed, **Then** every descriptive attribute's data is preserved unchanged.
3. **Given** semantic/similarity data-quality checks that previously compared stored embeddings, **When** the embedding columns are removed, **Then** those checks continue to run and produce results using embeddings computed at check time, without requiring the vectors to be persisted on `legal.lawyer`.

---

### User Story 2 - Human-readable "Unexpected value" in quality reports (Priority: P2)

As someone reviewing a Great Expectations data-quality report, I want a failing check's "Unexpected value" to show the actual attorney data that caused the failure (e.g. the name, firm name, or other source text) instead of an unreadable raw vector, so I can understand and act on the failure without decoding embedding numbers.

**Why this priority**: Delivers the readability improvement the report currently lacks; depends on User Story 1 being in place (or at least assumes vectors are no longer the reported artifact) but is independently verifiable via report output.

**Independent Test**: Can be fully tested by intentionally triggering a semantic/embedding-based quality check failure and confirming the generated report's "Unexpected value" field displays the incoming source data value (e.g. the text of the field that was embedded) rather than a vector/array of numbers.

**Acceptance Scenarios**:

1. **Given** a data-quality check that fails because an attorney's embedded attribute doesn't match its expected reference, **When** the validation report is generated, **Then** the "Unexpected value" shown for that failure is the actual incoming text/data value, not a vector.
2. **Given** a batch of records with several failing rows across different attributes, **When** the report is generated, **Then** each failing row's "Unexpected value" reflects that row's own actual data value, correctly matched to the row and attribute that failed.
3. **Given** a report generated before this change (showing a raw vector), **When** compared to a report generated after this change for an equivalent failure, **Then** the only visible difference in the "Unexpected value" field is the switch from vector to actual data value — the failure is still correctly identified and located (same row, same attribute).

### Edge Cases

- What happens when the source attribute value that caused a semantic check failure is itself null or empty (e.g. an optional attribute like `languages`)? The report must still show a meaningful representation (e.g. explicitly indicate "no value") rather than an empty or misleading cell.
- How does the report handle a failing row where the actual source value is very long (e.g. a long narrative field like `representative_matters`)? The value must still be shown in a usable way rather than being silently dropped.
- What happens to any dashboard, export, or downstream consumer that previously depended on reading vector values directly from `legal.lawyer` rows? These must be identified and confirmed not to require the removed columns, or updated accordingly.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST remove every stored vector embedding column from the `legal.lawyer` table (all columns holding a vector representation of a descriptive attribute), along with any indexes built specifically on those columns.
- **FR-002**: System MUST preserve all non-embedding descriptive attribute data on `legal.lawyer` (name, firm_name, title, email, office, practice_areas, phone, experience, representative_matters, education, bar_admissions, recognitions, publications, languages) unchanged by the removal.
- **FR-003**: System MUST continue to support existing semantic/similarity data-quality checks (near-duplicate detection, embedding/text consistency, semantic outlier detection, and reference-embedding matching) after the embedding columns are removed, computing any embeddings needed for these checks without requiring them to be persisted as columns on `legal.lawyer`.
- **FR-004**: The standalone reference-embedding corpus used as the "known good" comparison set for quality checks MUST remain available and usable after this change (it is a separate table from `legal.lawyer` and is not affected by this removal).
- **FR-005**: When a data-quality check fails, the generated quality report MUST show the actual incoming data value (the real attorney record's field value) in the "Unexpected value" field rather than a vector/array representation.
- **FR-006**: The report's "Unexpected value" MUST correctly correspond to the specific row and attribute that caused the failure being reported.
- **FR-007**: When the actual value that caused a failure is null or empty, the report MUST display an explicit, unambiguous indication of that (rather than leaving the field blank or showing raw vector artifacts).
- **FR-008**: System MUST NOT lose the ability to identify which record (e.g. by identifier) a reported failure belongs to, when moving from vector-based to actual-value-based reporting.

### Key Entities

- **Attorney Record (`legal.lawyer` row)**: A directory entry for one attorney; retains its descriptive attributes (name, firm, title, contact/office info, practice areas, experience narrative, credentials, recognitions, publications, languages) but no longer stores per-attribute vector embeddings.
- **Reference Embedding Corpus**: The existing standalone "known good" embedding sample per field, used to evaluate whether an attorney record's data is semantically consistent; unaffected by this change and remains the comparison baseline for semantic checks.
- **Quality Report / Validation Result**: The output of a data-quality check run, including per-failure detail; after this change, its "Unexpected value" reflects real record data instead of a vector.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The lawyer directory's storage schema contains zero vector/embedding columns after the change, verified by a schema inspection.
- **SC-002**: 100% of existing attorney records retain their full descriptive data (no data loss) after the embedding columns are removed.
- **SC-003**: All semantic data-quality checks that existed before the change still produce pass/fail results after the change, with no reduction in the checks' ability to catch the same categories of data-quality problems.
- **SC-004**: In 100% of generated quality-check failure reports, the "Unexpected value" field shows a human-readable data value rather than a vector/numeric-array representation.
- **SC-005**: A reviewer reading a failure report can identify, without any additional lookup, both which record failed and what its actual offending value was.

## Assumptions

- Embedding vectors are only needed transiently to power semantic quality checks and similarity search; they do not need to be persisted per-row on `legal.lawyer` to satisfy any other business need. Any embedding computation the checks still require will happen without adding new persistent vector columns back onto `legal.lawyer`.
- The standalone reference-embedding corpus table (holding "what good looked like" per field) is a separate, already-independent store and is explicitly out of scope for removal — only the per-row embedding columns on `legal.lawyer` itself are being dropped.
- No other system or report currently reads the vector values directly out of `legal.lawyer` for a purpose other than the quality checks covered here; if such a consumer exists, it is expected to be updated as part of this change rather than blocking it.
- "Incoming data" in the report requirement refers to the attorney record's own real attribute value (e.g. the name or firm name text) at the time the check ran, not a separately stored copy.
