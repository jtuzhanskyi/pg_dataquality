"""Custom Great Expectations Expectation: a row's embedding for a given field must be within a
cosine distance threshold of at least one reference embedding for that field, sourced from
legal.lawyer_embedding — a standalone reference corpus, decoupled from individual legal.lawyer
records (see sql/003_add_lawyer_embedding.sql, src/build_reference_embeddings.py).

Implemented as a ColumnMapExpectation rather than the project's existing UnexpectedRowsExpectation
pattern (src/quality/similarity_checks.py) because UnexpectedRowsExpectation's non-standard result
shape does not render in Data Docs (no partial_unexpected_list/unexpected_count), whereas
ColumnMapExpectation gets the standard "N% unexpected + failing-row table" renderer for free —
see specs/002-reference-embedding-quality-gate/research.md.

`column` names the *source descriptive column* (e.g. "title"), not the embedding column, so that
GX's standard renderer shows the real attorney data value as "Unexpected value" for a failing row
instead of a raw vector (spec 003-drop-embeddings-readable-reports). The row's embedding is read
from the sibling column `<field_name>_embedding` on the same row — both are exposed as plain
columns of legal.lawyer_with_embeddings (see sql/004_move_row_embeddings.sql), a view joining
legal.lawyer (descriptive columns) to legal.lawyer_embedding_row (per-row embeddings, no longer
stored directly on legal.lawyer). Because both columns come from the same underlying row, no join
or correlated subquery is needed here — a bare, unqualified reference to the embedding column
resolves against that same row, exactly like `column` itself does.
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

from src.config import embedding_column


class ColumnEmbeddingMatchesReferenceSet(ColumnMapMetricProvider):
    condition_metric_name = "column_values.embedding_matches_reference_set"
    condition_value_keys = ("field_name", "distance_threshold")

    @column_condition_partial(engine=SqlAlchemyExecutionEngine)
    def _sqlalchemy(cls, column, field_name, distance_threshold, **kwargs):
        ref = sa.table(
            "lawyer_embedding",
            sa.column("field_name"),
            sa.column("embedding"),
            schema="legal",
        )
        row_embedding = sa.column(embedding_column(field_name))
        return sa.exists(
            sa.select(sa.literal(1))
            .select_from(ref)
            .where(ref.c.field_name == field_name)
            .where(ref.c.embedding.op("<=>")(row_embedding) < distance_threshold)
        )


class ExpectColumnEmbeddingToMatchReferenceSet(ColumnMapExpectation):
    """Expect a row's embedding for a source column to be within `distance_threshold` cosine
    distance of at least one vector in legal.lawyer_embedding tagged with `field_name`.

    Args:
        column (str): the source descriptive column to check, e.g. "title" (not the embedding
            column — used only so Great Expectations reports the real data value on failure; the
            batch must also expose a sibling `<field_name>_embedding` column on the same row, as
            legal.lawyer_with_embeddings does).
        field_name (str): the field_name bucket in legal.lawyer_embedding to compare against,
            e.g. "title"; also determines the sibling embedding column name via
            `embedding_column(field_name)`.
        distance_threshold (float): pgvector cosine distance (`<=>`) threshold; a row passes if
            at least one reference embedding for `field_name` is closer than this. Default 0.7.
    """

    field_name: str
    distance_threshold: float = 0.7

    map_metric: ClassVar[str] = "column_values.embedding_matches_reference_set"
    success_keys: ClassVar[Tuple[str, ...]] = (
        "field_name",
        "distance_threshold",
        "mostly",
    )
    default_kwarg_values: ClassVar[dict] = {
        "distance_threshold": 0.7,
        "mostly": 1.0,
    }
