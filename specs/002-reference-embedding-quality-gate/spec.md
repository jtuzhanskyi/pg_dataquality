# Feature Specification: Reference-Embedding Semantic Quality Gate

**Feature Branch**: `002-reference-embedding-quality-gate`

**Created**: 2026-08-04

**Status**: Draft

**Input**: User description: "Add a semantic data-quality gate for the legal.lawyer directory
that validates newly-loaded data against a persistent, standalone reference-embedding corpus,
decoupled from individual lawyer records." (Full technical background: existing per-row pgvector
embeddings on `legal.lawyer`'s descriptive columns; an existing Great Expectations checkpoint
covering structural + similarity checks; new capability needed: a standalone reference corpus of
known-good embeddings built once from a 5000-record trusted baseline, a new checkpoint that
validates the directory's current contents against that corpus per embedded field, using a
custom Expectation so failures render clearly in the Data Docs report; no batch/watermark
tracking — the directory is simply reloaded (truncate + repopulate) between checks.)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Build a trusted reference corpus once (Priority: P1)

A data quality engineer needs a fixed, trustworthy sample of "what a good value looks like" for
each descriptive attribute in the directory (name, firm name, title, practice areas, office,
experience, representative matters, education, bar admissions, recognitions, publications,
languages), so that later checks have something concrete to compare new data against.

**Why this priority**: Nothing in this feature works without a reference corpus to compare
against — it's the foundation every other story depends on.

**Independent Test**: Can be fully tested by running the one-time build process against a large,
known-good baseline directory and confirming a reference sample exists for every descriptive
attribute.

**Acceptance Scenarios**:

1. **Given** a trusted baseline directory of 5000 realistic lawyer records with every
   descriptive attribute already embedded, **When** the reference corpus is built, **Then** the
   corpus contains a reference sample for every descriptive attribute, sourced from that
   baseline.
2. **Given** a reference corpus that was already built, **When** the directory is later emptied
   and reloaded with a new (potentially smaller or differently-seeded) set of records, **Then**
   the reference corpus is completely unaffected — it is not cleared, shrunk, or altered by
   reloading the directory.

---

### User Story 2 - Gate newly-loaded data against the reference corpus (Priority: P1)

A data quality engineer needs to reload the lawyer directory with new data (replacing its
current contents) and then run a check confirming every record's descriptive attributes are
still semantically consistent with what "good" data has looked like historically — catching
subtly wrong or corrupted values that simple presence/format checks would miss.

**Why this priority**: This is the actual quality gate the feature exists to deliver — without
it, the reference corpus from User Story 1 has no consumer.

**Independent Test**: Can be fully tested by reloading the directory with a clean, realistic
dataset and running the check, confirming it passes; then reloading with one corrupted record
and confirming the check fails specifically on that record.

**Acceptance Scenarios**:

1. **Given** a freshly reloaded directory made up entirely of realistic records, **When** the
   semantic quality check runs, **Then** it reports an overall pass.
2. **Given** a freshly reloaded directory containing one record with a nonsensical or garbled
   value in a descriptive attribute (e.g. a title that isn't a recognizable job title), **When**
   the semantic quality check runs, **Then** it reports an overall failure and identifies which
   record and which attribute is the problem.
3. **Given** the directory has just been reloaded (not appended to), **When** the semantic
   quality check runs, **Then** it evaluates the directory's entire current contents — there is
   no separate notion of "which rows are new" to track between runs.

---

### User Story 3 - See exactly what failed, in plain terms (Priority: P2)

A data quality engineer reviewing a failed quality-check run needs the report to clearly show
which specific record and attribute triggered the failure and why, rather than a bare pass/fail
count, so they can act on it without re-running ad hoc queries.

**Why this priority**: A quality gate that fails without explaining why isn't actionable —
this makes the other two stories usable in practice, but the check itself (Story 2) still
provides value even before this polish.

**Independent Test**: Can be fully tested by intentionally triggering a failure (as in User
Story 2, Scenario 2) and inspecting the generated report to confirm the failing record's
identifier and attribute value are both visible without extra investigation.

**Acceptance Scenarios**:

1. **Given** a semantic quality check run that failed on one record, **When** the report is
   opened, **Then** it shows the affected record's identifier and the offending attribute's
   value alongside the failure, not just a raw failure count.
2. **Given** the existing (unrelated) data-quality report that already covers structural and
   near-duplicate checks, **When** the new semantic checks are introduced, **Then** that
   existing report and its checks are unaffected — this is an additional, separate report.

---

### Edge Cases

- What happens when a descriptive attribute's value is missing (null) on a record? → It should
  not be flagged by the semantic check (there's nothing to compare), consistent with how the
  existing completeness checks already treat required-field absence separately.
- What happens when the reference corpus hasn't been built yet and the semantic check is run? →
  The check should fail clearly (nothing to compare against) rather than silently pass or error
  unhelpfully.
- What happens when a legitimate but rare/novel value (e.g., a newly-coined job title) is
  loaded? → It may be flagged as a false positive; the comparison is a similarity threshold, not
  an exact vocabulary match, so some tolerance for edge cases is expected and tunable.
- What happens if the directory is reloaded with a completely different size (e.g., far fewer or
  far more records than the reference baseline)? → The semantic check still runs against
  whatever is currently present; corpus size is independent of directory size.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST maintain a reference corpus of known-good semantic samples, one
  bucket per descriptive attribute, independent of any individual directory record (i.e., not
  tied to a specific record's identity or lifecycle).
- **FR-002**: The system MUST be able to (re)build the reference corpus from a designated trusted
  baseline of realistic records in a single run.
- **FR-003**: The reference corpus MUST persist unchanged when the directory's records are
  cleared and reloaded — reloading directory data must never clear, resize, or otherwise mutate
  the reference corpus as a side effect.
- **FR-004**: The system MUST run a repeatable semantic quality check, separate from the existing
  structural/near-duplicate quality checks, that evaluates the directory's current contents
  against the reference corpus.
- **FR-005**: The semantic quality check MUST cover every descriptive attribute that has a
  semantic (meaning-based) representation, not only a hand-picked subset.
- **FR-006**: For a given record and attribute, the semantic quality check MUST flag the record
  if its value is not sufficiently similar to any sample in that attribute's reference corpus
  bucket, and MUST NOT flag records where the attribute's value is absent.
- **FR-007**: The semantic quality check MUST run against the directory's entire current
  contents on each invocation, without requiring any tracked state (e.g., a watermark or "last
  checked" marker) between runs.
- **FR-008**: The semantic quality check's report MUST show, for each flagged record, the
  record's identifier and the offending attribute's value — a bare pass/fail count is
  insufficient.
- **FR-009**: The semantic quality check run MUST produce a single overall pass/fail result, and
  MUST be runnable unattended (e.g., from an automated pipeline) with a machine-detectable
  failure signal.
- **FR-010**: Introducing the semantic quality check MUST NOT alter the behavior, results, or
  report output of the existing structural/near-duplicate quality checks.

### Key Entities

- **Reference Embedding Sample**: one known-good semantic sample for one descriptive attribute,
  drawn from the trusted baseline; independent of any specific directory record; grouped by
  attribute name.
- **Semantic Quality Check Run**: a point-in-time execution of the new check against the
  directory's current contents, producing an overall pass/fail result and, for any flagged
  records, the record identifier + attribute value responsible.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The reference corpus can be built from a 5000-record trusted baseline in a single,
  unattended run.
- **SC-002**: After the directory is cleared and reloaded with new data, the reference corpus
  still contains 100% of its original samples, unchanged.
- **SC-003**: Running the semantic quality check against a freshly reloaded, uncorrupted
  directory yields a 100% pass rate.
- **SC-004**: When one record with a semantically nonsensical attribute value is introduced, the
  very next semantic quality check run detects and reports it, identifying the specific record
  and attribute, with zero missed detections in this scenario.
- **SC-005**: A reviewer can identify which record and attribute caused a failure directly from
  the generated report, without running any additional ad hoc queries.
- **SC-006**: Before and after this feature is introduced, the existing structural/near-duplicate
  quality check run produces identical pass/fail results on the same data.

## Assumptions

- The reference corpus's trusted baseline (5000 records) is a one-time or infrequently-refreshed
  setup step, not something rebuilt on every directory reload.
- "Semantically similar enough" is evaluated per attribute independently (e.g., a title compared
  only to other reference titles), consistent with how the directory's existing semantic
  representations are already organized per attribute.
- The directory's normal day-to-day size (its existing default population size) is smaller than
  the trusted baseline used to build the reference corpus; the two are intentionally decoupled.
- This feature adds a new, additional quality report; it does not replace or merge with the
  existing quality report.
- No end-user-facing UI is in scope — this remains a backend data-quality service consumed by
  automated scripts/checks, consistent with the existing directory quality service.
