"""Build the Great Expectations suite for legal.lawyer.

Structural checks (User Story 2): not-null, uniqueness, format, in-set, row count.
Similarity checks (User Story 3, see similarity_checks.py): near-duplicate detection,
embedding/text consistency, semantic outliers — added additively to the same suite so a
single checkpoint run covers both, per Constitution Principle V (Quality-Gated).
"""

from __future__ import annotations

import great_expectations as gx

from src.config import REQUIRED_COLUMNS, TITLES
from src.quality.reference_checks import build_reference_checks
from src.quality.similarity_checks import SIMILARITY_CHECKS

SUITE_NAME = "lawyer_suite"
BATCH_SUITE_NAME = "lawyer_batch_suite"

EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def build_suite() -> gx.ExpectationSuite:
    suite = gx.ExpectationSuite(name=SUITE_NAME)

    # --- Structural expectations (User Story 2) ---------------------------------
    for column in REQUIRED_COLUMNS:
        suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column=column))

    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column="email"))
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToMatchRegex(column="email", regex=EMAIL_REGEX)
    )
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeInSet(column="title", value_set=TITLES)
    )
    suite.add_expectation(gx.expectations.ExpectTableRowCountToBeBetween(min_value=1))

    # --- Similarity expectations (User Story 3) ----------------------------------
    for check in SIMILARITY_CHECKS:
        suite.add_expectation(
            gx.expectations.UnexpectedRowsExpectation(
                unexpected_rows_query=check.query,
                description=check.description,
            )
        )

    return suite


def build_batch_suite(checkable_fields: list[str] | None = None) -> gx.ExpectationSuite:
    """Suite for the field-assignment semantic quality gate (spec 006).

    Deliberately separate from build_suite()/lawyer_suite: structural checks reused here are the
    fast, cheap pre-checks; the semantic checks classify each row's value against
    legal.lawyer_reference_corpus (a standalone reference corpus) rather than the directory's own
    near-duplicate/centroid checks. Email uniqueness is intentionally NOT repeated here — it must
    be checked against the whole table, which build_suite()/lawyer_suite already does.

    `checkable_fields` (default: every embedded field) restricts which fields get a
    field-assignment expectation this run — fields below the reference-corpus coverage floor are
    excluded entirely, so they never contribute a pass or fail (User Story 3, FR-007); the caller
    is responsible for reporting them separately as "not checkable".
    """
    suite = gx.ExpectationSuite(name=BATCH_SUITE_NAME)

    for column in REQUIRED_COLUMNS:
        suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column=column))

    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeInSet(column="title", value_set=TITLES)
    )
    suite.add_expectation(gx.expectations.ExpectTableRowCountToBeBetween(min_value=1))

    for exp in build_reference_checks(checkable_fields):
        suite.add_expectation(exp)

    return suite
