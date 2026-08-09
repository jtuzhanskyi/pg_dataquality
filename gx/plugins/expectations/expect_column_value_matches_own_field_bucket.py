"""Custom Great Expectations Expectation: a row's current value for a field must classify,
by nearest-neighbor argmin against the curated reference corpus, into its own field's bucket —
not some other embedded field's bucket (spec 006-embedding-corpus-redesign).

Replaces gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py. There is no
`field_name`/`distance_threshold` kwarg: `column` already names both the legal.lawyer column to
validate and the matching column pair in legal.lawyer_reference_corpus (both share the same name
by construction — contracts/reference_corpus_schema.md invariant 1), and this is a *relative*
argmin check, not an absolute cosine-distance cutoff.

No per-row vector is read off `column`'s row directly (there is none — legal.lawyer holds only
descriptive text). Instead, the row's freshly validation-time-encoded vector is read from
legal.lawyer_validation_vectors (populated once per checkpoint run by
src/quality/encode_batch.py, keyed by lawyer_id/field_name), and correlated back to this row via
its unqualified `id` — the same "unqualified sibling column resolves against the current row"
trick the expectation this replaces relied on for its embedding column.

Classification: for this row's vector, compute the nearest cosine distance to every embedded
field's corpus bucket (CROSS JOIN + MIN() per candidate field, no vector index — research.md R2).
The row passes if the nearest bucket is `column` itself.

catch_exceptions=False must remain set wherever this expectation is added to a suite (existing
project practice) — a bug in the Python-side encoding step must be visible, not silently reported
as a data failure.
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

from src.config import EMBEDDED_COLUMNS, QUALIFIED_REFERENCE_CORPUS_TABLE, QUALIFIED_VALIDATION_VECTOR_TABLE


def _candidate_rankings_sql(lawyer_id_expr: str, field_name_expr: str) -> str:
    """SQL for one row's nearest corpus field, ranked by cosine distance ascending.

    `lawyer_id_expr`/`field_name_expr` are raw SQL fragments identifying which row/field to rank
    (either an unqualified column reference for in-condition use, or a bind parameter for a
    standalone lookup) — see `_condition_sql` and `nearest_match` below.
    """
    row_vector_sql = f"""
        SELECT vector FROM {QUALIFIED_VALIDATION_VECTOR_TABLE}
        WHERE lawyer_id = {lawyer_id_expr} AND field_name = {field_name_expr}
    """
    branches = [
        f"""
        SELECT '{field}' AS candidate_field,
               corpus.{field}_vector <=> rv.vector AS distance,
               corpus.{field} AS reference_text
        FROM {QUALIFIED_REFERENCE_CORPUS_TABLE} corpus, ({row_vector_sql}) rv
        WHERE corpus.{field}_vector IS NOT NULL
        """
        for field in EMBEDDED_COLUMNS
    ]
    return " UNION ALL ".join(branches)


def _condition_sql(column_name: str) -> str:
    rankings = _candidate_rankings_sql(lawyer_id_expr="id", field_name_expr=f"'{column_name}'")
    return f"""
        (SELECT candidate_field FROM ({rankings}) ranked ORDER BY distance ASC LIMIT 1) = '{column_name}'
    """


_NEAREST_MATCH_SQL = f"""
    SELECT candidate_field, distance, reference_text
    FROM ({_candidate_rankings_sql(lawyer_id_expr=":lawyer_id", field_name_expr=":column_name")}) ranked
    ORDER BY distance ASC
    LIMIT 1
"""


def nearest_match(conn, lawyer_id: int, column_name: str) -> dict | None:
    """The nearest corpus field bucket for `lawyer_id`'s current `column_name` value.

    Returns None if the row has no validation-time-encoded vector for this field (e.g. the value
    is null) or no corpus bucket has coverage at all. Used by run_batch_checks.py to surface
    `nearest_field`/`nearest_reference_text` in a failure report (FR-002).
    """
    row = conn.execute(
        sa.text(_NEAREST_MATCH_SQL), {"lawyer_id": lawyer_id, "column_name": column_name}
    ).first()
    if row is None:
        return None
    return {
        "nearest_field": row.candidate_field,
        "nearest_distance": row.distance,
        "nearest_reference_text": row.reference_text,
    }


class ColumnValueMatchesOwnFieldBucket(ColumnMapMetricProvider):
    condition_metric_name = "column_values.matches_own_field_bucket"

    @column_condition_partial(engine=SqlAlchemyExecutionEngine)
    def _sqlalchemy(cls, column, **kwargs):
        column_name = column.name
        return sa.literal_column(f"({_condition_sql(column_name)})", type_=sa.Boolean())


class ExpectColumnValueMatchesOwnFieldBucket(ColumnMapExpectation):
    """Expect a row's current value for `column` to classify into `column`'s own reference
    bucket, not some other embedded field's bucket.

    Args:
        column (str): the legal.lawyer column to validate, e.g. "title". Also names the matching
            column pair in legal.lawyer_reference_corpus and the `field_name` to read this row's
            freshly-encoded vector from in legal.lawyer_validation_vectors.
    """

    map_metric: ClassVar[str] = "column_values.matches_own_field_bucket"
    success_keys: ClassVar[Tuple[str, ...]] = ("mostly",)
    default_kwarg_values: ClassVar[dict] = {"mostly": 1.0}
