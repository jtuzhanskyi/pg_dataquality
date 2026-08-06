# Feature Specification: Negative Test Dataset for Quality Gate Validation

**Feature Branch**: `005-negative-dataset-ge-validation`

**Created**: 2026-08-05

**Status**: Draft

**Input**: User description: "create a negative dataset with mixed good and wrong records, lets say 25 wrong and 75 good, so we can insert into the db and run GE checks"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Prove the quality gate catches bad records (Priority: P1)

A data quality engineer wants to verify that the lawyer directory quality checks — specifically the reference-embedding quality gate that flags records whose semantic content doesn't match anything in the curated reference corpus — actually fail when bad data is present, not just pass silently on clean data. They need a dataset that is mostly valid records with a known, deliberate minority of invalid records mixed in, so that running that check against it produces a predictable set of failures they can compare against expectations.

**Why this priority**: Without a negative dataset, the quality checks have never been proven to detect real defects — a suite that always passes is unfalsifiable and provides false confidence. This is the core value of the feature.

**Independent Test**: Generate the dataset, load it into the lawyer directory table, run the existing quality checks, and confirm the run reports failures attributable to the known-bad records and passes for the known-good records.

**Acceptance Scenarios**:

1. **Given** an empty or disposable lawyer directory table, **When** the negative dataset is generated and inserted, **Then** the table contains exactly 100 records: 75 that satisfy all current data quality rules and 25 that each violate at least one rule.
2. **Given** the negative dataset has been inserted, **When** the quality checks are run against it, **Then** the run reports validation failures, and the number and nature of failures are traceable back to the 25 deliberately invalid records.
3. **Given** the negative dataset has been inserted, **When** the quality checks are run, **Then** none of the 75 good records are flagged as failing.

---

### User Story 2 - Reproduce and inspect which records are "wrong" and why (Priority: P2)

The engineer needs to know, after a validation run, exactly which inserted records were intentionally bad and which rule each one was designed to break — so failures can be matched against expectations instead of guessed at.

**Why this priority**: Without traceability, a failing check result is just as ambiguous as no test data at all — the engineer can't tell whether the gate worked correctly or coincidentally.

**Independent Test**: After generation, inspect the dataset (or an accompanying record) and confirm each of the 25 bad records is labeled with the specific rule violation it represents, and this matches what the quality check run actually flags.

**Acceptance Scenarios**:

1. **Given** the dataset generation step has completed, **When** the engineer reviews the output, **Then** each of the 25 invalid records is identifiable and annotated with the specific rule it violates (e.g., disallowed title value, or a name/firm-name/practice-area value semantically unmatched to anything in the reference corpus).
2. **Given** the same generation inputs (e.g., a fixed seed), **When** the dataset is regenerated, **Then** the same 75/25 split and the same violations are produced, enabling repeatable test runs.

---

### User Story 3 - Reuse the same generation approach for future rule changes (Priority: P3)

As new data quality rules are added over time, the engineer wants to extend the negative dataset with new categories of bad records without redesigning the whole approach.

**Why this priority**: This is a maintainability nicety rather than something needed for the first successful validation run; the dataset is still useful without it.

**Independent Test**: Add a new kind of intentional violation to the bad-record set and confirm the total counts, labeling, and insert/validate flow continue to work without changes elsewhere.

**Acceptance Scenarios**:

1. **Given** a new data quality rule exists, **When** a new violation type is added to the bad-record generation, **Then** the overall dataset composition (good vs. wrong counts) remains configurable and the new violation is exercised by the quality check run.

---

### Edge Cases

- What happens when a "wrong" record accidentally also happens to be a valid value under some other rule (e.g., a record built to fail the email check but which coincidentally also has a null required field)? The record should still count once toward the "wrong" total and be labeled with its primary intended violation.
- How does the dataset handle wrong records that violate rules only detectable after embeddings are generated (e.g., reference-embedding mismatches), since those checks depend on a separate embedding step? These cases must be clearly identified as needing the embedding step to run before validation will surface them.
- What happens if the target lawyer directory table already has existing data? The dataset generation/insertion must not silently corrupt or become indistinguishable from pre-existing records — it must be possible to identify and remove exactly the inserted test records afterward.
- What happens if the good/bad counts or ratio are changed from the default 75/25? The approach must support different counts and totals without requiring rule-by-rule rework.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST be able to generate a dataset of lawyer directory records consisting of a configurable number of "good" records (default 75) that satisfy every currently defined data quality rule, and a configurable number of "wrong" records (default 25) that each deliberately violate at least one currently defined data quality rule.
- **FR-002**: System MUST produce "wrong" records that cover a representative spread of the reference-embedding quality gate's rule types, including at minimum: a value outside the allowed set for a constrained field (e.g., title), and — for at least three distinct embedded fields (e.g., name, firm name, practice areas) — a value whose semantic embedding does not match anything in that field's curated reference corpus.
- **FR-003**: System MUST label or otherwise make identifiable, for every "wrong" record, which specific rule it is intended to violate, so that generated failures can be matched against expectations after a validation run.
- **FR-004**: System MUST support inserting the generated dataset into the target lawyer directory storage so that the existing quality check process can run against it without modification to the checks themselves.
- **FR-005**: System MUST produce "good" records that are realistic and pass all currently defined data quality rules, using the same style/shape of data already used for other synthetic records in this system.
- **FR-006**: System MUST allow the generated dataset (and only the generated dataset) to be identified and removed after use, without requiring the target table to be empty beforehand.
- **FR-007**: System MUST produce the same dataset composition and content on repeated runs given the same generation inputs (e.g., a fixed seed), to support repeatable validation testing.
- **FR-008**: System MUST allow the good/wrong counts (and thus total size and ratio) to be configured rather than hard-coded to 75/25.

### Key Entities *(include if feature involves data)*

- **Negative Test Dataset**: A generated collection of lawyer directory records combining a majority of rule-compliant ("good") records and a minority of deliberately rule-violating ("wrong") records, used to validate that the quality check process correctly distinguishes valid from invalid data.
- **Violation Label**: Metadata associated with each "wrong" record identifying which specific data quality rule it was constructed to break, used to reconcile expected vs. actual validation failures.
- **Lawyer Directory Record**: The existing entity being tested — an individual lawyer's directory entry with required and optional attributes, already defined by the current system.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A dataset of 100 records (75 good / 25 wrong, by default) can be generated and inserted into the target storage in a single operation, with zero manual data entry.
- **SC-002**: Running the existing quality checks against the inserted dataset produces validation failures for 100% of the "wrong" records and zero failures for the "good" records.
- **SC-003**: For every reported validation failure, the specific rule violated is traceable to the corresponding wrong record's intended violation label with no ambiguity.
- **SC-004**: Regenerating the dataset with the same inputs reproduces an identical set of records and violations, verified by comparing two consecutive generation runs.
- **SC-005**: The inserted test records can be fully removed from the target storage after a validation run, leaving no residual test data, verified by a before/after row count check.

## Assumptions

- The "existing data quality rules" of primary interest are those in `lawyer_batch_suite` (run via `src/quality/run_batch_checks.py`), specifically `expect_column_embedding_to_match_reference_set` for each embedded column, plus that same suite's structural `expect_column_values_to_be_in_set` check on title for comparison. The separate `lawyer_suite`/`run_checks.py` checkpoint (whole-table structural + similarity checks) is out of scope for this feature — this feature does not add, change, or specifically target its rules.
- Checks that depend on vector embeddings (i.e., the reference-embedding match check) will only surface their intended failures if the embedding-generation step is run on the inserted records before validation; this feature is responsible for producing records capable of triggering those failures once embeddings exist, not for running the embedding step itself.
- The default 75 good / 25 wrong split and total of 100 records is a reasonable starting point for a first validation trial run and can be adjusted later; no specific statistical sample-size requirement was given.
- "Insert into the db" refers to the same lawyer directory storage already used by the existing synthetic data generation process, not a separate table or schema.
- Generated test data does not need to represent real people, firms, or law offices — synthetic/fictitious values consistent with the existing synthetic data generator's style are acceptable and expected.
