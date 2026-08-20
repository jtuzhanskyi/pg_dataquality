"""Field-assignment semantic checks: one `ExpectColumnValueMatchesOwnFieldBucket` per embedded
column, classifying each row's current value against legal.lawyer_reference_corpus by nearest-
bucket argmin (see gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py,
sql/005_reference_corpus_and_validation_time_encoding.sql, src/build_reference_corpus.py).

`column` is the source descriptive column name (e.g. "title") — column name and corpus column
pair now match by construction, so no separate `field_name` kwarg is needed (see
contracts/field_assignment_expectation.md). These checks run directly against legal.lawyer
(src/quality/run_batch_checks.py) — no join view.

Note: the failing-rows table's extra columns (`id` + every descriptive attribute, so a failure
always shows the offending value alongside the record identifier) are configured via
`unexpected_index_column_names` on the *Checkpoint* that runs these expectations
(src/quality/run_batch_checks.py), not per-expectation here — same GX constraint documented in
the module this replaces.
"""

from __future__ import annotations

import sys
from pathlib import Path

from src.config import EMBEDDED_COLUMNS, KNN_VOTE_FIELD_PAIR

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PLUGINS_DIR = REPO_ROOT / "gx" / "plugins"
if str(PLUGINS_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGINS_DIR))

from expectations.expect_column_value_matches_own_field_bucket import (  # noqa: E402
    ExpectColumnValueMatchesOwnFieldBucket,
)
from expectations.expect_column_value_matches_field_bucket_by_knn_vote import (  # noqa: E402
    ExpectColumnValueMatchesFieldBucketByKnnVote,
)


def build_reference_checks(
    fields: list[str] | None = None,
) -> list[ExpectColumnValueMatchesOwnFieldBucket | ExpectColumnValueMatchesFieldBucketByKnnVote]:
    """One field-assignment expectation per field in `fields` (default: every embedded column).

    `fields` is narrowed to just the checkable ones (coverage >= MIN_REFERENCE_EXAMPLES) by
    src/quality/coverage_checks.py before a checkpoint run — see run_batch_checks.py. Fields in
    `KNN_VOTE_FIELD_PAIR` (spec 009-cross-bucket-knn-vote) get the cross-bucket k-th-NN vote
    expectation instead of the 1-NN argmin expectation every other field keeps using.
    """
    target_fields = EMBEDDED_COLUMNS if fields is None else fields
    # `description` is set (and made unique per field) because Great Expectations' suite
    # membership check (ExpectationSuite._expectations_are_equalish) compares expectation field
    # values only — it does not include the expectation's type/class — so an
    # ExpectColumnValueMatchesOwnFieldBucket(column="name") is otherwise indistinguishable from
    # an ExpectColumnValuesToNotBeNull(column="name") already in the suite (both have every
    # other field at its default) and gets silently dropped as a "duplicate".
    checks = []
    for field in target_fields:
        if field in KNN_VOTE_FIELD_PAIR:
            checks.append(
                ExpectColumnValueMatchesFieldBucketByKnnVote(
                    column=field, description=f"Cross-bucket k-NN vote field-assignment check for '{field}'"
                )
            )
        else:
            checks.append(
                ExpectColumnValueMatchesOwnFieldBucket(
                    column=field, description=f"Field-assignment check for '{field}'"
                )
            )
    return checks


# Default: every embedded field checkable. run_batch_checks.py rebuilds this per run with only
# the fields that currently have sufficient reference-corpus coverage (User Story 3).
REFERENCE_CHECKS = build_reference_checks()

# The failing-rows table columns for the Checkpoint's `result_format` in run_batch_checks.py:
# `id` plus every descriptive attribute, so whichever column actually failed is visible.
UNEXPECTED_INDEX_COLUMN_NAMES = ["id"] + EMBEDDED_COLUMNS
