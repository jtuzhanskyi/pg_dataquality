# Feature Specification: Wide Embedding Corpus with Validation-Time Encoding

**Feature Branch**: `006-embedding-corpus-redesign`

**Created**: 2026-08-09

**Status**: Draft

**Input**: User description: "@docs/" — acceptance notes recorded in `docs/vector-data-quality-research.md` (D10–D13) and `docs/vector-data-quality-alternatives.md` (§13, AN1–AN4): (1) the reference corpus table stores data columns and vector columns side by side per field (e.g. `representative_matters` / `representative_matters_vector`); (2) the real lawyer table does not JOIN to a separate vector table — data and vectors live together; (3) the quality-gate run embeds incoming data with the existing model at validation time rather than comparing pre-materialized vectors; and the corpus must cover every text field (gated and decoy-only) to preserve field-assignment accuracy.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Analyst debugs a failing field-assignment finding (Priority: P1)

A data-quality analyst reviewing a failed checkpoint run wants to see, for a flagged row, exactly which reference example the value was compared against — not just a bare distance number — so they can judge whether the finding is a real parser defect or a legitimately unusual value.

**Why this priority**: This is the core debuggability gap identified in the research (a failure could only report "distance 0.83 from nearest reference," never *which* reference). Without it, every finding requires a developer to re-run ad hoc queries before they can be triaged.

**Independent Test**: Can be fully tested by intentionally mis-parsing one field on a synthetic row (e.g. a job title landed in `representative_matters`), running the checkpoint, and confirming the failure report includes the nearest reference example's source text alongside the distance — deliverable and reviewable without any of the other user stories being built.

**Acceptance Scenarios**:

1. **Given** a row with a title mis-parsed into `representative_matters`, **When** the quality checkpoint runs, **Then** the failure report for that row/field shows both the offending value and the nearest reference example's text (not just its distance score).
2. **Given** a clean row where every field matches its own column's reference examples, **When** the checkpoint runs, **Then** no finding is produced for that row.

---

### User Story 2 - Operator runs the checkpoint without a stale-vector risk (Priority: P1)

An operator edits a lawyer record's text (e.g. corrects a typo in `experience`) and re-runs the quality checkpoint immediately, expecting the check to evaluate the corrected text — not a vector computed before the edit.

**Why this priority**: The prior design pre-materialized one vector per row per field and compared against it; if the text changed and the vector wasn't refreshed, the checkpoint silently validated a ghost value. This was observed as a live hazard in the existing negative-dataset generator's update path. Removing this class of bug is foundational — without it, every other guarantee in this feature is unreliable.

**Independent Test**: Can be fully tested by editing a row's text field directly (bypassing any embedding-refresh step), running the checkpoint, and confirming the result reflects the new text — independently verifiable without building User Story 1 or 3.

**Acceptance Scenarios**:

1. **Given** a lawyer record whose `title` field is updated after the record was first created, **When** the quality checkpoint runs without any separate "refresh embeddings" step, **Then** the checkpoint's field-assignment result is based on the current text of `title`, not any previously computed value.
2. **Given** a batch of rows with no separate persisted vector column on the row side, **When** the checkpoint runs, **Then** it completes without needing a prior embedding-generation step for those rows.

---

### User Story 3 - Data curator maintains full field coverage in the reference corpus (Priority: P2)

A data curator adding or reviewing reference examples wants every text field — including fields that are not themselves subject to a hard pass/fail gate — represented in the corpus, so that a value migrating into the wrong column always has a chance to be classified there instead of being forced into a gated bucket by default.

**Why this priority**: Measured evidence shows that omitting non-gated fields from the corpus causes misassigned values to land in whichever gated bucket is available, degrading detection accuracy on the fields that matter most. This is a maintenance/process story, not a runtime path, so it is lower priority than the two runtime-correctness stories above, but it is required before the gate can be trusted.

**Independent Test**: Can be tested by comparing checkpoint accuracy on a fixed set of column-shift scenarios with a corpus that includes all fields versus one that includes only gated fields, and confirming the full-coverage corpus catches strictly more shifts — independently measurable without touching the encoding-time behavior of Story 2.

**Acceptance Scenarios**:

1. **Given** the reference corpus is being built or refreshed, **When** the process completes, **Then** every text field defined for a lawyer record (gated or not) has at least a minimum number of reference examples in the corpus.
2. **Given** a value that has drifted from a non-gated field into a gated field, **When** the checkpoint runs, **Then** the non-gated field's own reference bucket is available as a competing match, reducing (relative to a corpus missing that bucket) the chance the value is wrongly accepted into the gated field's bucket.

---

### Edge Cases

- What happens when a text field has too few curated reference examples to be statistically meaningful (a "thin bucket")? The checkpoint must report that field/row combination as **not checkable**, distinct from pass or fail, rather than silently passing or failing it.
- How does the system handle a field whose value is empty/null on a given row? No comparison is attempted for that field on that row, and it does not count as a finding.
- What happens if the encoding model is unavailable or fails at validation time? The checkpoint run MUST fail loudly (non-zero exit, visible error) rather than silently skipping the affected checks — per the existing quality-gate principle that failures must be unambiguous.
- What happens when two adjacent fields are known to hold indistinguishable content (e.g. `experience` vs. `representative_matters` on real data)? This is a documented limitation, not a defect: the specification does not require detecting swaps between fields that are inherently content-overlapping; this must be recorded rather than hidden.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The reference corpus MUST store, for each text field it covers, both the source text of each reference example and its corresponding vector representation, associated together (not as separate lookups that can drift apart).
- **FR-002**: A failure report for a field-assignment finding MUST include the source text of the nearest reference example that was compared against, not only a numeric distance.
- **FR-003**: The system MUST NOT require a join between the table holding a lawyer record's descriptive data and a separate table holding that record's vectors in order to run the quality checkpoint — descriptive data and its comparison vector data MUST be readable together.
- **FR-004**: The quality checkpoint MUST derive the vector used to evaluate an incoming field's value at validation time, using the same encoding model used to build the reference corpus, rather than reading a vector that was computed and stored at an earlier time.
- **FR-005**: The system MUST NOT persist a per-row vector for validated fields that requires a separate refresh step to stay in sync with edits to the underlying text — eliminating the class of stale-vector defect where edited text is validated against an outdated vector.
- **FR-006**: The reference corpus MUST include reference examples for every text field defined on a lawyer record, including fields that are not subject to a hard pass/fail gate, so that every field is available as a competing match during field-assignment classification.
- **FR-007**: The system MUST track, per text field, how many reference examples exist, and MUST report a field as "not checkable" (a distinct outcome from pass/fail) for any row where that field's reference count falls below a defined minimum.
- **FR-008**: The system MUST report which pairs of fields are known to hold indistinguishable content, so that the absence of swap-detection between those fields is documented rather than silently assumed to be covered.
- **FR-009**: Rebuilding or extending the reference corpus MUST be repeatable without corrupting or duplicating existing curated reference examples.

### Key Entities *(include if feature involves data)*

- **Lawyer record**: A single lawyer's descriptive data (name, title, office, practice areas, experience narrative, representative matters, education, bar admissions, recognitions, publications, languages, etc.), stored without a separate vector-only table for that same data.
- **Reference corpus entry**: A curated, human-verified example for one text field, consisting of a source text value and its vector representation stored together, used as the comparison basis during validation.
- **Field-assignment finding**: The result of comparing an incoming field's value (encoded at validation time) against the reference corpus, recording which field's reference set is the closest match, the source text of that nearest match, and whether that match corresponds to the field the value was actually stored in.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every field-assignment failure report produced by the checkpoint identifies the specific reference example (source text) it was compared against, with zero reports containing only a bare distance number.
- **SC-002**: Editing a lawyer record's text and re-running the checkpoint immediately reflects the updated text in 100% of cases, with no separate refresh step required and no observed instance of validation against outdated content.
- **SC-003**: On the existing column-shift measurement scenarios (single mis-parsed column), the redesigned corpus (all fields covered) matches or exceeds the previously measured 9-of-9 detection rate; removing non-gated fields from the corpus must not be done without re-measuring this rate.
- **SC-004**: 100% of text fields defined for a lawyer record have a reference corpus bucket populated before the checkpoint is considered ready to run, with any field below the minimum example threshold explicitly flagged as not-checkable rather than silently omitted.

## Assumptions

- The encoding model used at validation time is the same single model used to build the reference corpus (no model-versioning/provenance concerns), consistent with the existing decision to never swap embedding models.
- The reference corpus continues to be curated and human-verified before use, so corpus-poisoning and 1-of-N matching concerns remain out of scope, consistent with prior decisions.
- Validation-time encoding runs within the same process/environment as the rest of the quality checkpoint and does not require network access to an external embedding API (offline-first embedding constraint is preserved).
- A "minimum reference example count" threshold per field will be defined during planning; this specification only requires that such a threshold exists and that falling below it produces a distinct "not checkable" outcome.
- Batch encoding of multiple rows/fields in a single validation run is preferred over per-row encoding for performance, but the specific batching mechanism is an implementation detail left to the planning phase.
