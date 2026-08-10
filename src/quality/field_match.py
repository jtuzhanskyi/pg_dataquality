"""Classify one hand-typed value against the curated reference corpus.

Mirrors the nearest-corpus-field-bucket ranking already implemented in
gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py, but for a value that
has no `lawyer_id`/row of its own: the value is embedded in-process and compared directly against
every embedded field's bucket in legal.lawyer_reference_corpus (spec 007-manual-value-check-cli,
research.md R1). Read-only — issues SELECT statements only, never writes to any table.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlalchemy as sa
from sentence_transformers import SentenceTransformer
from sqlalchemy.engine import Engine

from src.config import EMBEDDED_COLUMNS, EMBEDDING_MODEL_NAME, QUALIFIED_REFERENCE_CORPUS_TABLE
from src.quality.encode_batch import to_pgvector_literal


@dataclass(frozen=True)
class ClassificationResult:
    nearest_field: str
    nearest_distance: float


def _rankings_sql() -> str:
    branches = [
        f"""
        SELECT '{field}' AS candidate_field, {field}_vector <=> CAST(:vector AS vector) AS distance
        FROM {QUALIFIED_REFERENCE_CORPUS_TABLE}
        WHERE {field}_vector IS NOT NULL
        """
        for field in EMBEDDED_COLUMNS
    ]
    return " UNION ALL ".join(branches)


_NEAREST_FIELD_SQL = f"""
    SELECT candidate_field, distance
    FROM ({_rankings_sql()}) ranked
    ORDER BY distance ASC
    LIMIT 1
"""


def classify_value(
    engine: Engine, text: str, model: SentenceTransformer | None = None
) -> ClassificationResult:
    """Embed `text` and return the checkable field whose reference-corpus bucket is nearest.

    Raises ValueError if `text` is empty/whitespace-only.
    """
    stripped = text.strip()
    if not stripped:
        raise ValueError("text must not be empty")

    model = model or SentenceTransformer(EMBEDDING_MODEL_NAME)
    vector = model.encode([stripped], show_progress_bar=False)[0]

    with engine.connect() as conn:
        row = conn.execute(
            sa.text(_NEAREST_FIELD_SQL), {"vector": to_pgvector_literal(vector)}
        ).first()

    if row is None:
        raise ValueError("no checkable field has any reference-corpus coverage")

    return ClassificationResult(nearest_field=row.candidate_field, nearest_distance=row.distance)
