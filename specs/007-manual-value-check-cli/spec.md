# Feature Specification: Manual Value Field-Match CLI

**Feature Branch**: `007-manual-value-check-cli`

**Created**: 2026-08-10

**Status**: Draft

**Input**: User description: "Create a simple CLI app so I can run it, choose a column and manually provide value. The value should be compared to the vector using GE algorithm and give me PASS or FAIL"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Check a single hand-typed value against its own field (Priority: P1)

A data-quality reviewer suspects a value might belong to the wrong field (e.g., text that reads like a job title was typed into the office-location field) and wants a fast way to check it without editing any data or running the full checkpoint. They start the CLI, pick the field the value is supposed to belong to, type the value in, and immediately see PASS or FAIL.

**Why this priority**: This is the entire feature — a one-shot, ad-hoc check outside of the full batch pipeline. Without it, there is no feature.

**Independent Test**: Run the CLI, select an existing embedded field (e.g. `title`), enter a value that clearly matches that field's kind of content (e.g. "Partner"), and confirm the tool reports PASS.

**Acceptance Scenarios**:

1. **Given** the CLI is running, **When** the reviewer selects field `title` and enters "Partner", **Then** the tool reports PASS.
2. **Given** the CLI is running, **When** the reviewer selects field `office` and enters "Mergers & Acquisitions" (a practice area, not an office), **Then** the tool reports FAIL.
3. **Given** a completed check, **When** the reviewer wants to check another value, **Then** they can pick a field and enter a new value again without restarting the CLI.

---

### User Story 2 - Understand why a check failed (Priority: P2)

After seeing a FAIL, the reviewer wants a hint about which field the value actually looks like it belongs to, so they can decide how to fix the underlying data.

**Why this priority**: Improves usefulness of a FAIL result but the pass/fail verdict alone (User Story 1) already delivers the core value.

**Independent Test**: Enter a value that clearly matches a different field than the one selected, and confirm the tool names the field it actually matched alongside the FAIL result.

**Acceptance Scenarios**:

1. **Given** the reviewer selects field `office` and enters "Mergers & Acquisitions", **When** the check completes, **Then** the tool reports FAIL and names `practice_areas` as the field the value actually matched best.

---

### User Story 3 - Be guided to a valid field choice (Priority: P3)

A reviewer unfamiliar with the schema wants to see the list of fields that can be checked, rather than guessing a valid name.

**Why this priority**: A usability nicety; the check still works if the reviewer already knows field names.

**Independent Test**: Start the CLI with no prior knowledge of field names and confirm the available fields are listed for selection before any value is typed.

**Acceptance Scenarios**:

1. **Given** the CLI has just started, **When** the reviewer is prompted to choose a field, **Then** they see the list of checkable fields to choose from (not an open-ended text prompt for the field name).

---

### Edge Cases

- What happens when the reviewer selects a field that currently has too few curated reference examples to check reliably? The tool must say so instead of returning a misleading PASS/FAIL.
- What happens when the reviewer submits an empty value? The tool must reject it and re-prompt rather than checking a blank value.
- What happens when the reviewer selects a field that isn't eligible for this kind of check at all (e.g. `email` or `phone`, which aren't compared this way)? The tool must exclude such fields from the selectable list.
- How does the tool handle a value tied exactly between two fields' likely matches? The comparison always produces a single nearest field (ties broken consistently), so the result is still a definite PASS or FAIL.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The CLI MUST let the reviewer pick exactly one field to check from the set of fields that are eligible for this comparison (the same fields already covered by the project's existing field-assignment quality check).
- **FR-002**: The CLI MUST let the reviewer manually type in a text value to check, rather than reading it from a database row.
- **FR-003**: The CLI MUST compare the entered value against the same curated reference material and matching logic already used by the project's existing per-row field-assignment check (nearest-match classification across all eligible fields' curated examples), applied to this one manually-entered value instead of a stored row.
- **FR-004**: The CLI MUST report a single, unambiguous result of either PASS (the value's nearest match is the field the reviewer selected) or FAIL (the value's nearest match is a different field).
- **FR-005**: When the result is FAIL, the CLI MUST also state which field the value matched instead.
- **FR-006**: The CLI MUST reject an empty/blank entered value and re-prompt without crashing.
- **FR-007**: The CLI MUST refuse to check a field that has insufficient curated reference examples to check reliably, and MUST tell the reviewer why, instead of returning a PASS or FAIL.
- **FR-008**: The CLI MUST allow the reviewer to run additional checks (new field + new value) in the same session without restarting.
- **FR-009**: The CLI MUST NOT write, modify, or delete any rows in the project's data tables — this is a read-only, throwaway check.

### Key Entities

- **Checkable Field**: One of the project's existing text attributes that has curated reference examples (e.g. name, firm name, title, office, practice areas, experience, education, etc.). Defines what the reviewer may choose from and what the entered value is compared against.
- **Manually-Entered Value**: The free-text string the reviewer types in for the check. Exists only for the duration of the check; not persisted.
- **Check Result**: The outcome of one check — PASS/FAIL, the field the reviewer selected, and (on FAIL) the field the value actually matched best.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A reviewer can go from starting the CLI to seeing a PASS/FAIL result for a hand-typed value in under 30 seconds.
- **SC-002**: 100% of checks against a field with sufficient curated reference examples return a definite PASS or FAIL — never an unhandled error or ambiguous result.
- **SC-003**: A reviewer with no prior knowledge of the schema can identify and select a valid field to check without consulting outside documentation.
- **SC-004**: Running the check never alters stored data — verified by no changes to row counts or values in the project's tables after any number of checks.

## Assumptions

- The CLI reuses the same curated reference material and nearest-match comparison logic that already backs the project's existing per-row field-assignment quality check, rather than defining a new comparison method.
- "GE algorithm" in the request refers to the project's existing Great Expectations-based field-assignment classification (nearest-field match against curated reference examples), not a separate/new algorithm.
- This is a local, single-user, interactive terminal tool for ad-hoc review — no concurrent access, authentication, or remote-access support is required.
- The set of checkable fields matches the project's existing embedded/curated fields; fields not covered by curated reference examples (e.g. email, phone) are out of scope for this check.
- One check covers one field and one value at a time; batch/bulk checking of many values in one run is out of scope for this feature.
