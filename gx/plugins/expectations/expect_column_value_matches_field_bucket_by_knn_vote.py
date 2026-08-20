"""Custom Great Expectations Expectation: for the two fields in `KNN_VOTE_FIELD_PAIR`
(`practice_areas`/`education`), a row's current value must win a cross-bucket k-th-nearest-
neighbor vote against its own field's reference-corpus bucket rather than the other pilot field's
bucket, with a minimum score margin required to call the vote either way (spec
009-cross-bucket-knn-vote, research.md R2/R4, contracts/knn_vote_expectation.md).

Mirrors expect_column_value_matches_own_field_bucket.py's shape (same
legal.lawyer_validation_vectors row-vector lookup by unqualified `id`, same
`catch_exceptions=False` requirement wherever this is added to a suite), but scores each of the
two pilot buckets by k-th-NN distance (`src.quality.knn_vote.kth_nn_distance_sql`) instead of a
single nearest-neighbor argmin across all twelve fields, and adds a third condition outcome:
inconclusive votes (`|own_score - other_score| < margin`) must not count as a failure.

Empirical finding (verified live against a real inconclusive row inserted into legal.lawyer and
run through python -m src.quality.run_batch_checks — quickstart.md Step 5/T013): Great
Expectations' `ColumnMapExpectation`/`ColumnMapMetricProvider` machinery treats a NULL condition
result as *not unexpected*. The confirmed run showed this expectation reporting PASS (not FAIL)
for a row whose vote was inconclusive by margin, and that same row appearing only in
run_batch_checks.py's separate "INCONCLUSIVE VOTE" summary line — i.e. GX's `NOT <condition>`
unexpected-row filtering evaluates to SQL NULL (not TRUE) when `<condition>` itself is NULL, so a
NULL condition result is excluded from the unexpected count rather than counted as a failure.
This condition is written to rely on that behavior directly (the SQL expression evaluates to
NULL, not FALSE, when the vote is inconclusive) rather than pre-filtering inconclusive rows out of
the metric domain, since the built-in exclusion already satisfies Constitution Principle V (a
`not_checkable` row must never count as a failure).
"""

from __future__ import annotations

from typing import ClassVar, Tuple

import sqlalchemy as sa
from great_expectations.execution_engine import SqlAlchemyExecutionEngine
from great_expectations.expectations.expectation import ColumnMapExpectation
from great_expectations.expectations.metrics.map_metric_provider import (
    ColumnMapMetricProvider,
    column_condition_partial,
)

from src.config import K_NEIGHBORS, KNN_VOTE_FIELD_PAIR, VOTE_MARGIN
from src.quality.knn_vote import kth_nn_distance_sql, other_pilot_field


def _row_vector_select_sql(lawyer_id_expr: str, field_name_expr: str) -> str:
    from src.config import QUALIFIED_VALIDATION_VECTOR_TABLE

    return f"""
        SELECT vector FROM {QUALIFIED_VALIDATION_VECTOR_TABLE}
        WHERE lawyer_id = {lawyer_id_expr} AND field_name = {field_name_expr}
    """


def _condition_sql(column_name: str, k: int, margin: float) -> str:
    if column_name not in KNN_VOTE_FIELD_PAIR:
        raise ValueError(f"{column_name!r} is not in KNN_VOTE_FIELD_PAIR {KNN_VOTE_FIELD_PAIR}")
    other_field = other_pilot_field(column_name)
    vector_select_sql = _row_vector_select_sql(lawyer_id_expr="id", field_name_expr=f"'{column_name}'")

    own_score_sql = kth_nn_distance_sql(column_name, vector_select_sql=vector_select_sql, k_sql=str(k))
    other_score_sql = kth_nn_distance_sql(other_field, vector_select_sql=vector_select_sql, k_sql=str(k))

    # NULL (not FALSE) when the vote is inconclusive (|own - other| < margin) — see module
    # docstring: GX excludes NULL condition results from the unexpected count, which is exactly
    # the "not_checkable, never a failure" behavior this expectation needs.
    return f"""
        (CASE
            WHEN ABS(({own_score_sql}) - ({other_score_sql})) < {margin} THEN NULL
            ELSE ({own_score_sql}) <= ({other_score_sql})
        END)
    """


class ColumnValueMatchesFieldBucketByKnnVote(ColumnMapMetricProvider):
    condition_metric_name = "column_values.matches_field_bucket_by_knn_vote"
    condition_value_keys: ClassVar[Tuple[str, ...]] = ("k", "margin")

    @column_condition_partial(engine=SqlAlchemyExecutionEngine)
    def _sqlalchemy(cls, column, **kwargs):
        column_name = column.name
        k = kwargs.get("k") or K_NEIGHBORS
        margin = kwargs.get("margin") if kwargs.get("margin") is not None else VOTE_MARGIN
        return sa.literal_column(f"({_condition_sql(column_name, k, margin)})", type_=sa.Boolean())


class ExpectColumnValueMatchesFieldBucketByKnnVote(ColumnMapExpectation):
    """Expect a row's current value for `column` (one of `KNN_VOTE_FIELD_PAIR`) to win a
    cross-bucket k-th-NN vote against its own field's reference-corpus bucket rather than the
    other pilot field's bucket.

    Args:
        column (str): the legal.lawyer column to validate — must be one of `KNN_VOTE_FIELD_PAIR`
            ("practice_areas" or "education").
        k (int): neighbors used for the k-th-NN score (default `K_NEIGHBORS`).
        margin (float): minimum score gap required to call a clear win (default `VOTE_MARGIN`);
            below this, the vote is inconclusive and does not count as a failure.
    """

    map_metric: ClassVar[str] = "column_values.matches_field_bucket_by_knn_vote"
    success_keys: ClassVar[Tuple[str, ...]] = ("mostly", "k", "margin")
    default_kwarg_values: ClassVar[dict] = {
        "mostly": 1.0,
        "k": K_NEIGHBORS,
        "margin": VOTE_MARGIN,
    }
