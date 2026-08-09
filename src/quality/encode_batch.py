"""Encode every embedded field's current text on legal.lawyer, at validation time.

This is the single shared implementation of "encode at validation time" (research.md R3): given
the current contents of legal.lawyer, pull every embedded column's text, batch-encode it in one
pass with the shared sentence-transformers model, and (re)populate
legal.lawyer_validation_vectors — a run-scoped scratch table, truncated and repopulated on every
call, never relied upon across runs. Every check needing a per-row vector (the field-assignment
expectation, the near-duplicate and practice-areas-outlier similarity checks) reads from this
table instead of a persisted per-row vector column, so there is no stale-vector risk (FR-004/
FR-005).
"""

from __future__ import annotations

from sentence_transformers import SentenceTransformer
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import (
    COLUMNS,
    EMBEDDING_MODEL_NAME,
    QUALIFIED_TABLE,
    QUALIFIED_VALIDATION_VECTOR_TABLE,
)

BATCH_SIZE = 256


def to_pgvector_literal(vector) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vector) + "]"


def _row_text(value, is_array: bool) -> str | None:
    if value is None:
        return None
    if is_array:
        return ", ".join(value) if len(value) > 0 else None
    return value


def encode_current_batch(engine: Engine, model: SentenceTransformer | None = None) -> int:
    """(Re)populate legal.lawyer_validation_vectors from legal.lawyer's current contents.

    Returns the number of (lawyer_id, field_name) vectors written.
    """
    model = model or SentenceTransformer(EMBEDDING_MODEL_NAME)
    embedded_columns = [c for c in COLUMNS if c.embed]

    ids: list[int] = []
    field_names: list[str] = []
    texts: list[str] = []

    with engine.connect() as conn:
        for column in embedded_columns:
            rows = conn.execute(
                text(f"SELECT id, {column.name} AS value FROM {QUALIFIED_TABLE}")
            ).fetchall()
            for row in rows:
                value = _row_text(row.value, column.is_array)
                if value is None:
                    continue
                ids.append(row.id)
                field_names.append(column.name)
                texts.append(value)

    written = 0
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {QUALIFIED_VALIDATION_VECTOR_TABLE}"))

        insert_sql = text(
            f"""
            INSERT INTO {QUALIFIED_VALIDATION_VECTOR_TABLE} (lawyer_id, field_name, vector)
            VALUES (:lawyer_id, :field_name, CAST(:vector AS vector))
            """
        )
        for start in range(0, len(texts), BATCH_SIZE):
            batch_ids = ids[start : start + BATCH_SIZE]
            batch_field_names = field_names[start : start + BATCH_SIZE]
            batch_texts = texts[start : start + BATCH_SIZE]
            vectors = model.encode(batch_texts, show_progress_bar=False)
            for lawyer_id, field_name, vector in zip(batch_ids, batch_field_names, vectors):
                conn.execute(
                    insert_sql,
                    {
                        "lawyer_id": lawyer_id,
                        "field_name": field_name,
                        "vector": to_pgvector_literal(vector),
                    },
                )
                written += 1

    return written
