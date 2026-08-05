# Feature Specification: Lawyer Directory Data Quality Service

**Feature Branch**: `001-lawyer-directory-quality`

**Created**: 2026-08-04

**Status**: Draft

**Input**: User description: "Build a data quality service on a Postgres DB with a single schema/table called `lawyer`, modeled on real law-firm attorney profile pages (fields: name, firm_name, title, practice_areas, email, representative_matters, experience, office, etc.). Populate it with 1000 synthetic-but-realistic records. Build a semantic (vector) representation per column. Add a data-quality test component (not-null checks and similarity checks) with clear acceptance criteria, designed so the directory and its checks can be extended with new columns later."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Populate a realistic lawyer directory (Priority: P1)

A data engineer needs a non-trivial, realistic dataset of lawyer profiles to validate the
directory's structure and downstream tooling, without using any real person's data.

**Why this priority**: Nothing else (quality checks, similarity search) can be built or
validated without a populated directory. This is the foundation.

**Independent Test**: Can be fully tested by running the population process once and
confirming a directory of the target size exists with every required attribute filled in.

**Acceptance Scenarios**:

1. **Given** an empty directory, **When** the population process runs with a target size of
   1000, **Then** the directory contains exactly 1000 lawyer records, each with all required
   attributes populated.
2. **Given** a directory that was already populated, **When** the population process is run
   again with the same configuration, **Then** the resulting dataset is identical (same
   records), so results are reproducible.

---

### User Story 2 - Detect broken or incomplete records (Priority: P2)

A data quality engineer needs to run a repeatable check that catches records missing required
information (e.g., no name, no email, no firm) before the directory is used downstream.

**Why this priority**: Structural completeness is the cheapest, highest-value check and the
minimum bar for calling the directory "usable."

**Independent Test**: Can be fully tested by intentionally blanking a required field on one
record, running the check, and confirming it is reported as a failure with the specific
record and field identified.

**Acceptance Scenarios**:

1. **Given** a fully populated, uncorrupted directory, **When** the completeness checks run,
   **Then** all checks pass with zero flagged records.
2. **Given** a directory with one record missing a required field (e.g., email), **When** the
   completeness checks run, **Then** that record is reported as a failure and the run's
   overall result is "failed."
3. **Given** a directory with a duplicated email across two records, **When** the uniqueness
   check runs, **Then** both records are reported as violating the uniqueness rule.

---

### User Story 3 - Detect near-duplicate or semantically inconsistent records (Priority: P3)

A data quality engineer needs to catch records that are not exact duplicates but are
suspiciously similar in meaning (e.g., the same lawyer entered twice with slightly reworded
text), or records whose descriptive text is a nonsensical outlier — problems exact-match
checks cannot catch.

**Why this priority**: This is the most differentiated capability of the service (semantic,
not just structural, quality) but depends on the directory and basic checks already existing.

**Independent Test**: Can be fully tested by inserting a record that is a near-duplicate of an
existing one (same firm, same practice focus, reworded bio) and confirming the similarity
check flags the pair.

**Acceptance Scenarios**:

1. **Given** a directory where every record is meaningfully distinct, **When** the similarity
   checks run, **Then** the number of flagged near-duplicate pairs is at/near zero (within an
   agreed tolerance, see Assumptions).
2. **Given** a directory with an intentionally inserted near-duplicate record, **When** the
   similarity checks run, **Then** that pair is reported as a candidate duplicate.
3. **Given** a record whose descriptive attribute failed to get a semantic representation
   (e.g., pipeline gap), **When** the similarity checks run, **Then** that record is reported
   as an inconsistency (text present without a comparable representation, or vice versa).

---

### Edge Cases

- What happens when a required attribute (name, firm, title, email, office) is missing on a
  generated record? → Must be caught by User Story 2's checks.
- What happens when a multi-value attribute (practice areas) is empty for a record?
- What happens when two distinct, real-world-plausible lawyers legitimately share very similar
  attributes (e.g., same firm, same city, same practice area, different name)? → Similarity
  checks must key on more than one attribute to avoid over-flagging legitimate look-alikes.
- What happens when the directory is regenerated after already containing 1000 records — are
  prior records replaced, or does the run fail/duplicate?
- What happens when a new attribute is added to the directory after records already exist —
  do existing records need a value and a semantic representation for it before checks pass?
- What happens when a descriptive attribute's text is unusually long or contains characters
  outside standard English text?

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST store one record per lawyer with a fixed set of profile
  attributes: name, firm name, title, practice areas (multi-value), email, office location,
  phone, experience/focus narrative, representative matters, education, bar admissions,
  professional recognitions, and publications.
- **FR-002**: The system MUST require name, firm name, title, email, and office to be present
  on every record; all other attributes may be absent for a given record.
- **FR-003**: The system MUST enforce that each record's email is unique across the entire
  directory.
- **FR-004**: The system MUST be able to populate the directory with a configurable number of
  synthetic-but-realistic records (default: 1000) in a single run, with attribute values
  modeled on the structure and style of real law-firm attorney profile pages.
- **FR-005**: Running the population process again with the same configuration (including a
  fixed random seed) MUST produce the same dataset, so results are reproducible.
- **FR-006**: The population process MUST be safely re-runnable — re-running it must not
  require manual cleanup and must not leave the directory in a partially-populated state.
- **FR-007**: The system MUST maintain a semantic (meaning-based) representation of each
  descriptive attribute, comparable independently of exact wording, for every record.
- **FR-008**: The system MUST be able to identify pairs of records whose semantic
  representation for a given attribute is highly similar, to support near-duplicate detection.
- **FR-009**: The system MUST run a repeatable suite of data quality checks covering, at
  minimum: required-attribute completeness, email uniqueness, and semantic
  near-duplicate/outlier detection.
- **FR-010**: A data quality check run MUST produce a single overall pass/fail result plus a
  breakdown of which individual checks failed and on which records.
- **FR-011**: A data quality check run MUST be runnable unattended (e.g., from an automated
  pipeline) and MUST signal failure in a way an automated caller can detect.
- **FR-012**: The set of profile attributes MUST be extensible: adding a new attribute (and
  its semantic representation and quality checks) must be achievable as a scoped, additive
  change that does not require rewriting the population or checking logic for existing
  attributes.

### Key Entities

- **Lawyer**: a single attorney profile in the directory. Attributes per FR-001; identified
  uniquely by email.
- **Data Quality Check Run**: a point-in-time execution of the quality suite against the
  directory, producing an overall pass/fail result and a per-check breakdown.
- **Similarity Flag**: a derived finding produced during a check run identifying two records
  (or one record's text/representation pairing) as suspicious under a specific check.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A directory of 1000 lawyer records can be generated from empty in a single,
  unattended run in under 5 minutes.
- **SC-002**: 100% of generated records have every required attribute populated and a
  semantic representation for every descriptive attribute they contain.
- **SC-003**: Running the quality checks against a freshly generated, uncorrupted directory
  yields a 100% pass rate across all checks.
- **SC-004**: When a required attribute is blanked or a near-duplicate record is intentionally
  introduced, the very next quality check run detects and reports it — zero missed detections
  in this test scenario.
- **SC-005**: A new profile attribute can be added to the directory, along with its quality
  checks, as a single additive change, verified by re-running the full check suite without
  modifying checks for pre-existing attributes.

## Assumptions

- The directory contains only synthetic data structurally modeled on publicly available
  law-firm attorney profile pages — no real individuals' personal data is stored.
- "Semantic similarity" is evaluated per attribute (e.g., practice-area text compared to
  practice-area text), not as a single similarity score across an entire record.
- A small nonzero rate of near-duplicate flags is acceptable on synthetic data given a limited
  pool of realistic firms/titles/offices/practice areas is reused across records; the
  tolerance for User Story 3 / SC-003 is refined during planning rather than fixed here.
- Single, self-contained directory in scope (no multi-tenant separation, no historical
  versioning of records) for this feature.
- Default dataset size is 1000 records; the population mechanism must support other sizes, but
  1000 is the target used to validate this feature.
- No end-user-facing UI is in scope — this is a backend data service consumed by automated
  scripts, checks, and future analyst/search tooling.
