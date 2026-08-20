# Feature Specification: Cross-Bucket k-NN Vote for Field-Assignment Checking

**Feature Branch**: `009-cross-bucket-knn-vote`

**Created**: 2026-08-20

**Status**: Draft

**Scope note (2026-08-20)**: This iteration is scoped to a two-field pilot — `practice_areas` and `education` — rather than all eight fields left checkable after spec 008. The remaining checkable fields (`experience`, `representative_matters`, `bar_admissions`, `recognitions`, `publications`, `languages`) are deferred to a later expansion once the vote mechanism is validated on this pair.

**Input**: User description: "Replace the single 'nearest own-bucket' field-assignment check with a cross-bucket k-NN vote. For each checkable embedded field (the fields already in scope after spec 008 — practice_areas, experience, representative_matters, education, bar_admissions, recognitions, publications, languages; scalar fields name/firm_name/title/office stay excluded per spec 008), take the original value, encode it at validation time (per spec 006's validation-time encoding design), and instead of only checking distance to its own field's reference bucket, search across the whole reference corpus (all field buckets) to get, per field bucket, a normalized measure of how many/how strongly its neighbors match (normalized per bucket size, or k-th-nearest-neighbor distance per bucket — not a raw neighbor count, since bucket sizes are uneven, per docs/vector-data-quality-research.md:546 and docs/vector-data-quality-alternatives.md §5.2 Sun et al. kNN OOD detection). The winning bucket is the field with the strongest match. If the value's own recorded field is the winner, it passes; if a different field's bucket wins clearly, it's a field-assignment mismatch finding (showing the competing bucket and its matched reference example text, per spec 006's debuggability requirement); if the vote is inconclusive (near-tied top buckets), report 'not checkable' rather than forcing pass/fail (Chow's-rule-style rejection band, per docs/vector-data-quality-alternatives.md §6.1). This replaces the current single EXISTS-based own-bucket-only check (src/quality/similarity_checks.py, expect_column_embedding_to_match_reference_set) which can never detect a value that is merely 'not implausible' for its own bucket while more likely belonging elsewhere. No new corpus schema needed beyond what spec 006 already established (source text + vector stored together per field bucket in legal.lawyer_embedding)."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Catch a value that is plausible for its own field but stronger elsewhere (Priority: P1)

A data-quality analyst is investigating a suspected column-shift bug where a value could plausibly belong to more than one field — for this pilot, specifically between `practice_areas` (a short list of legal specialties) and `education` (degrees and schools), which is a large enough conceptual gap to prove the mechanism cleanly before expanding to closer field pairs. Today's check only asks "is this value not-implausible for its recorded field?" — it never asks whether the other field's bucket is a stronger match. The analyst wants the check to compare the value against both fields' reference examples at once and report which field actually wins, so a value that passes its own bucket by a thin margin while fitting the other bucket far better is caught instead of silently passing.

**Why this priority**: This is the specific detection gap the whole feature exists to close — without cross-bucket comparison, the check structurally cannot answer "does this value more likely belong somewhere else?" (the core limitation identified in prior research).

**Independent Test**: Construct a synthetic value that clears the existing own-bucket distance threshold for its recorded field but is measurably closer to a different field's reference examples; run the field-assignment check and confirm it now reports a mismatch finding naming the stronger competing field, where the prior design reported a pass.

**Acceptance Scenarios**:

1. **Given** a row whose value narrowly passes its own field's existing distance threshold, **When** a different field's reference bucket is a stronger match by more than the defined margin, **Then** the check reports a field-assignment mismatch naming the winning field and the specific reference example it matched most strongly, not a pass.
2. **Given** a row whose value's own recorded field is the strongest match across all checkable buckets, **When** the check runs, **Then** it reports a pass, consistent with today's outcome for genuinely correct rows.

---

### User Story 2 - Trust the result regardless of uneven bucket sizes (Priority: P1)

A reviewer relying on field-assignment results needs the winning bucket to reflect genuine similarity, not which field happens to have the most curated reference examples. `practice_areas` and `education` are not guaranteed to have equal-sized reference buckets, and a naive "count of neighbors per bucket" vote would systematically favor the larger bucket independent of true match quality.

**Why this priority**: Without this guarantee, the feature would trade one systematic bias (own-bucket-only, §User Story 1) for another (bigger-bucket-wins), producing results that look more rigorous than they are — this must be solved before the cross-bucket vote can be trusted at all.

**Independent Test**: Take a fixed test value, then double the number of curated examples in a competing field's bucket without changing their content's actual similarity to the test value; confirm the vote outcome (which bucket wins, and by what margin) is unchanged.

**Acceptance Scenarios**:

1. **Given** two field buckets of different sizes, **When** a test value is compared against both, **Then** the reported match strength for each bucket reflects similarity, not bucket size — resizing one bucket's example count alone (without changing which examples are closest) does not change which bucket wins.

---

### User Story 3 - Report an inconclusive vote honestly (Priority: P2)

A reviewer looking at a borderline case — where two or more field buckets match a value nearly equally well — wants the check to say so plainly, rather than arbitrarily declaring a pass or a fail based on a razor-thin margin that could flip on the next run's data.

**Why this priority**: A forced pass/fail on a near-tie is worse than no answer — it manufactures false confidence. This is a refinement on top of the core vote mechanism (User Stories 1–2), not required for the MVP detection capability, so it is lower priority.

**Independent Test**: Construct a synthetic value equally similar to two different field buckets' reference examples (within the defined inconclusiveness margin) and confirm the check reports "not checkable" for that row/field, distinct from both pass and fail, and names the competing buckets.

**Acceptance Scenarios**:

1. **Given** a value whose top two matching buckets are within the defined margin of each other, **When** the check runs, **Then** it reports "not checkable" for that row/field rather than pass or fail, and the report names both competing buckets.
2. **Given** a value with a clear single winning bucket (outside the margin), **When** the check runs, **Then** it reports pass or fail as in User Story 1, never "not checkable."

---

### Edge Cases

- What happens to the other six fields left checkable after spec 008 (`experience`, `representative_matters`, `bar_admissions`, `recognitions`, `publications`, `languages`)? They are out of scope for this pilot — not compared against, not competed against, and not reported on by this feature. Their existing own-bucket-only check (if any) is unaffected.
- What happens for the scalar fields (`name`, `firm_name`, `title`, `office`) excluded by spec 008? They remain out of scope for this check entirely; the cross-bucket vote does not reintroduce them.
- What happens to similarity checks with a different purpose (near-duplicate-name detection, practice-areas semantic-outlier detection)? They are unaffected — this feature only changes the field-assignment ("which bucket does this value belong to") check, and only for the `practice_areas`/`education` pair.
- What happens when a field's reference bucket is too thin to be statistically meaningful (per spec 006's "not checkable" threshold)? That bucket MUST NOT compete in the vote, and if the value's own recorded field is the thin one, the row/field is reported "not checkable" for that reason, consistent with existing behavior — not conflated with an inconclusive-vote "not checkable."
- What happens when a field's value is null/empty on a given row? No comparison is attempted, same as today — it is not a finding.
- What happens if the winning bucket is the value's own recorded field but by a thin (not inconclusive, but not dominant) margin? It still reports a pass — "not checkable" is reserved for ties between competing buckets, not for a weak-but-clear win.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The field-assignment check MUST, for `practice_areas` and `education` only, compare each field's encoded value against the reference examples of both fields' buckets, not only against the value's own recorded field bucket.
- **FR-002**: The per-bucket match measure produced by this comparison MUST be normalized so that a bucket's size (its number of curated reference examples) does not by itself change which bucket wins for a fixed input value.
- **FR-003**: The check MUST determine a single winning bucket per row/field, between `practice_areas` and `education`, as the bucket with the strongest normalized match.
- **FR-004**: If the winning bucket is the value's own recorded field, the check MUST report a pass.
- **FR-005**: If the winning bucket differs from the value's own recorded field by more than a defined margin, the check MUST report a field-assignment mismatch finding that names the winning bucket and shows the source text of the reference example that contributed most to that bucket's win.
- **FR-006**: If the top two competing buckets are within a defined margin of each other, the check MUST report "not checkable" for that row/field instead of forcing a pass or fail, and the report MUST name the competing buckets.
- **FR-007**: This feature is scoped to `practice_areas` and `education` only for this iteration. The other six fields left checkable after spec 008 (`experience`, `representative_matters`, `bar_admissions`, `recognitions`, `publications`, `languages`) and the scalar fields excluded by spec 008 (`name`, `firm_name`, `title`, `office`) are out of scope and unaffected; expanding the vote to additional fields is deferred to a later iteration.
- **FR-008**: This feature MUST NOT require any new reference-corpus schema or storage beyond what spec 006 established (source text and vector stored together per field bucket).
- **FR-009**: This feature applies uniformly to both the whole-table field-assignment quality gate and the manual value-check CLI (spec 007), for the `practice_areas`/`education` pair only.
- **FR-010**: Any similarity check whose purpose is not field-assignment classification (near-duplicate-name detection, practice-areas semantic-outlier detection) MUST continue to run unchanged.
- **FR-011**: A field bucket that falls below the minimum-reference-example threshold (per spec 006) MUST NOT compete in the vote; if the value's own recorded field is the thin bucket, the row/field MUST be reported "not checkable" for that reason, distinguishable in the report from an inconclusive-vote "not checkable."
- **FR-012**: The margin used to decide "clear win" versus "inconclusive vote" MUST be an explicit, documented parameter rather than an implicit side effect of the scoring formula.

### Key Entities

- **Field-Assignment Vote**: The result of comparing one row's `practice_areas` or `education` value against both fields' buckets — holds the normalized match measure per bucket, the winning bucket, the margin between the two buckets, and the resulting outcome (pass, mismatch, or not-checkable).
- **Reference Corpus Field Bucket**: The existing curated example values/vectors for `practice_areas` and `education` (established in spec 006); unchanged in structure by this feature, only in how it is queried (compared against each other rather than checked in isolation).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the existing column-shift measurement scenarios (spec 006's 9-of-9 baseline) restricted to `practice_areas` and `education`, the cross-bucket vote matches or exceeds prior detection, and additionally detects at least one new scenario class — a value that clears its own bucket's existing threshold but is a stronger match in the other field — that the prior design structurally could not detect.
- **SC-002**: On an unchanged, known-clean dataset, neither `practice_areas` nor `education`'s pass outcomes flip to mismatch or not-checkable as a side effect of switching from own-bucket-only to cross-bucket voting.
- **SC-003**: Doubling the other bucket's curated example count, without changing which of its examples are nearest to a fixed test value, does not change the vote's winning bucket or reported margin for that test value.
- **SC-004**: Every row/field whose two competing buckets fall within the defined margin is reported as "not checkable," with zero such cases forced into pass or fail.

## Assumptions

- This feature builds directly on spec 006 (validation-time encoding, source text stored with each reference vector) and spec 008 (scalar-field exclusion); it does not revisit either decision.
- `practice_areas` and `education` were chosen as the pilot pair because they are conceptually distant (specialty list vs. degrees/schools), making them a clean first test of the vote mechanism before expanding to closer, more overlap-prone pairs.
- The exact normalization formula (e.g., per-bucket proportion of near neighbors, or k-th-nearest-neighbor distance per bucket) and the numeric margins for "clear win" and "inconclusive" are implementation decisions to be made during planning, informed by the kNN-based out-of-distribution detection approach already surveyed in `docs/vector-data-quality-alternatives.md` §5.2 — this specification only requires that some such normalized, margin-based decision rule exists.
- The reference corpus continues to be curated and human-verified before use; corpus-poisoning concerns remain out of scope, consistent with prior decisions.
- Expanding this vote mechanism to the remaining six checkable fields — including the pair already documented as content-overlapping (`experience`/`representative_matters`, per spec 006), which is expected to produce more frequent "not checkable" outcomes than this pilot pair — is deferred to a future iteration and is not part of this spec's success criteria.
