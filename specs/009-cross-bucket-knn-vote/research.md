# Phase 0 Research: Cross-Bucket k-NN Vote for Field-Assignment Checking

All items below resolve the Technical Context; no `NEEDS CLARIFICATION` markers remain.

## R1 — What the current mechanism actually does (correcting the original pitch's premise)

**Finding**: The feature's original framing ("replace the single EXISTS-based own-bucket-only
check") describes the *pre-006* design. The currently implemented mechanism
(`gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py`,
`src/quality/field_match.py`) is already a **cross-bucket 1-nearest-neighbor argmin**: for a
row's value, it computes the nearest single reference example across *every* embedded field's
bucket (`UNION ALL` + `ORDER BY distance ASC LIMIT 1`) and passes only if the winning bucket is
the value's own field. It already answers "does this value more likely belong somewhere else?"
at the single-nearest-neighbor level.

**What is actually new in this feature**: upgrading from a **single** nearest neighbor to a
**k-th-nearest-neighbor** score per bucket. The 1-NN argmin is sensitive to one unusual curated
example placed in the wrong-looking part of embedding space — the k-NN version is meant to be
outlier-resistant (this is exactly Sun et al.'s motivation, §5.2 of
`docs/vector-data-quality-alternatives.md`) and it prevents a bucket that has many good matches
but happens to have a slightly-closer single outlier from being edged out incorrectly. The spec's
FR-002/SC-003 (bucket-size invariance) is not a new problem introduced by this feature — 1-NN
argmin is already bucket-size-invariant (per `docs/vector-data-quality-research.md:546`) — but it
is a requirement that a naive k-NN *count* vote (raw votes within a radius) would silently violate
if implemented carelessly, which is why the design below uses k-th-NN *distance*, not a vote
count.

**Decision**: Frame the implementation as a targeted upgrade of the classification rule for two
fields, not a rebuild of the classification architecture. Reuse the existing corpus tables,
validation-time encoding step, and suite-building/checkpoint-running scaffolding; change only the
distance computation and decision rule for `practice_areas`/`education`.

## R2 — Scoring formula: k-th-nearest-neighbor distance, not a neighbor-count vote

**Decision**: For a value's vector `v` and a candidate bucket `B` (one of `practice_areas` or
`education`'s reference examples), the bucket's score is the cosine distance from `v` to its
**k-th nearest** reference example in `B`:

```sql
SELECT vector <=> :v AS distance
FROM <bucket>
ORDER BY distance ASC
LIMIT :k
-- score = the k-th (last) row's distance
```

The winning bucket is the one with the **smaller** k-th-NN distance (closer neighborhoods win).

**Rationale**: This is Sun et al.'s literal method (ICML 2022, "Out-of-Distribution Detection
with Deep Nearest Neighbors" — already cited in the spec's Assumptions and in
`docs/vector-data-quality-alternatives.md` §5.2), chosen there as a strict upgrade over both a
single nearest-prototype/centroid *and* over cosine-threshold approaches, and reported to reduce
FPR@TPR95 by ~25% versus a Mahalanobis baseline. It is non-parametric, survives multi-modal
buckets (relevant here since `education` itself has at least two content modes — a J.D.-line mode
and a university-name mode, per `docs/vector-data-quality-alternatives.md` §5.2), and — critically
for FR-002/SC-003 — a fixed `k` makes the score's scale independent of how many total examples a
bucket has, as long as the bucket has at least `k` examples.

**Alternatives considered**:
- *Raw neighbor count within a fixed radius, per bucket* (the literal "count of similar" framing
  from the original pitch) — rejected: this is exactly the formulation
  `docs/vector-data-quality-research.md:546` warns would be biased by bucket-size disparity unless
  separately normalized, adding a normalization step (divide by bucket size) that k-th-NN distance
  gets for free.
- *Proportion of neighbors within a fixed radius, normalized by bucket size* — a workable
  alternative, rejected only because it requires picking both a radius *and* a normalization
  constant (two parameters) where k-th-NN distance requires only `k` (one parameter), and the
  published benchmark exists for the k-th-NN form specifically.
- *Mahalanobis distance / per-class Gaussian* (§5.1 of the alternatives doc) — a legitimate
  alternative upgrade, not chosen here because it assumes a roughly unimodal class distribution
  and needs covariance-shrinkage machinery (Ledoit-Wolf) to stay well-conditioned at ~1,000
  examples in 384 dimensions; k-NN is simpler to implement as a targeted two-field pilot and the
  spec's Assumptions already anchor on the k-NN citation.

## R3 — Choice of `k`

**Decision**: `k = MIN_REFERENCE_EXAMPLES` (currently `10`, `src/config.py`), exposed as a new
named constant (`K_NEIGHBORS`) defaulting to that value rather than hard-coded, so the two stay
intentionally in sync — a bucket can never be asked for its k-th neighbor when it wouldn't even
be considered checkable.

**Rationale**: `MIN_REFERENCE_EXAMPLES` already establishes the smallest bucket size the project
considers statistically meaningful (spec 006, FR-007). Reusing it as `k` guarantees the k-th
nearest neighbor always exists for any bucket that reaches the checkable floor, with no separate
threshold to reason about. A larger `k` would smooth the score further at the cost of needing a
larger coverage floor than the project already enforces elsewhere; a smaller `k` degenerates
toward the existing 1-NN behavior. Revisiting `k` independently of `MIN_REFERENCE_EXAMPLES` is
left as a future tuning knob, not required for this pilot.

## R4 — Margin / decision rule (Chow's-rule-style rejection band)

**Decision**: Define `VOTE_MARGIN` (a new named constant in `src/config.py`, distance units,
default `0.05` — a round number a fifth of the existing 1-NN check's implicit ~0.7 similarity-era
threshold scale, deliberately conservative pending real measurement) such that:

- Let `d_own` = k-th-NN distance to the value's own recorded field's bucket, `d_other` = k-th-NN
  distance to the other pilot field's bucket.
- If `d_own <= d_other` and `d_other - d_own >= VOTE_MARGIN`: **pass** (own bucket clearly wins).
- If `d_other < d_own` and `d_own - d_other >= VOTE_MARGIN`: **mismatch** (other bucket clearly
  wins) — report the winning field and, for debuggability (carrying forward spec 006's FR-002),
  the source text of the single nearest reference example within the winning bucket (not the
  k-th — the closest one is the more useful thing for a human to look at).
- Otherwise (`|d_own - d_other| < VOTE_MARGIN`): **not checkable** (inconclusive vote) — report
  both buckets' scores.

**Rationale**: This is the spec's FR-006/FR-012 requirement made concrete — an explicit,
documented, single scalar parameter rather than an implicit side effect of the scoring formula,
directly modeled on Chow's rule (reject when the decision margin is below a calibrated
threshold), as surveyed for classifier rejection options in
`docs/vector-data-quality-alternatives.md` §4.4/§6.1. `VOTE_MARGIN`'s specific numeric value is
explicitly a placeholder default in need of empirical tuning once real pass/fail data is observed
(see quickstart.md Step 3) — the spec only requires that the parameter exist and be documented,
not that its value be perfectly calibrated in this iteration.

## R5 — Where this plugs into the existing suite

**Decision**: Add one new GX expectation,
`ExpectColumnValueMatchesFieldBucketByKnnVote(column=...)`, mirroring
`ExpectColumnValueMatchesOwnFieldBucket`'s shape (same `catch_exceptions=False` requirement, same
row-vector lookup from `legal.lawyer_validation_vectors`, same `unexpected_index_column_names`
convention). `src/quality/reference_checks.py`'s `build_reference_checks()` is extended to emit
this expectation for `practice_areas` and `education` and the existing expectation for every other
checkable field — both expectation types coexist in the same suite/checkpoint run.

**Rationale**: Keeps the change additive and reversible (deleting the two new lines in
`build_reference_checks()` reverts to the pre-009 behavior for these fields with zero other code
changes), matches the project's established pattern of one expectation class per classification
rule (the precedent set when `ExpectColumnValueMatchesOwnFieldBucket` itself replaced
`ExpectColumnEmbeddingToMatchReferenceSet` in spec 006), and avoids touching the ten other fields'
code path at all, directly satisfying FR-007/FR-010.

**Alternatives considered**: Parameterizing the *existing* expectation with a `candidate_fields`
kwarg to restrict its argmin to a subset, reused with a different scoring mode for the pilot pair
— rejected because it would conflate two different scoring rules (1-NN argmin vs. k-th-NN margin
decision, which also has a third outcome state) inside one expectation class, making the existing,
already-shipped expectation harder to reason about for the ten unaffected fields.

## R6 — Manual value-check CLI (spec 007) parity

**Decision**: `src/quality/field_match.classify_value()` gains a k-NN-vote code path used only
when the selected field is `practice_areas` or `education`; `check_value.py`'s existing flow
(`get_checkable_fields` → `prompt_for_field` → `run_one_check`) is otherwise unchanged, and its
printed PASS/FAIL line gains a third possible outcome ("INCONCLUSIVE") for these two fields only.

**Rationale**: FR-009 requires parity between the batch gate and the CLI; both already share
`field_match.py`/`coverage_checks.py`, so extending that shared module is the natural (and only)
place to add the new logic once, per Constitution Principle IV.
