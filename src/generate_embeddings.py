"""Populate per-column pgvector embeddings using a local sentence-transformers model.

Idempotent: only rows whose embedding column is still NULL (and whose source text is
non-null) are (re-)encoded on each run.

Usage:
    python -m src.generate_embeddings
"""

from __future__ import annotations

from sentence_transformers import SentenceTransformer
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import (
    COLUMNS,
    Column,
    EMBEDDING_MODEL_NAME,
    EMBEDDING_ROW_TABLE,
    QUALIFIED_TABLE,
    embedding_column,
)
from src.db import get_engine

BATCH_SIZE = 256


def to_pgvector_literal(vector) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vector) + "]"


def _row_text(value, is_array: bool) -> str | None:
    if value is None:
        return None
    if is_array:
        return ", ".join(value) if len(value) > 0 else None
    return value


def _ensure_embedding_rows(engine: Engine) -> None:
    """Create a legal.lawyer_embedding_row row for every lawyer that doesn't have one yet."""
    with engine.begin() as conn:
        conn.execute(
            text(
                f"""
                INSERT INTO {EMBEDDING_ROW_TABLE} (lawyer_id)
                SELECT id FROM {QUALIFIED_TABLE}
                ON CONFLICT (lawyer_id) DO NOTHING
                """
            )
        )


def embed_column(engine: Engine, model: SentenceTransformer, column: Column) -> int:
    embed_col = embedding_column(column.name)
    select_sql = text(
        f"""
        SELECT l.id, l.{column.name} AS value
        FROM {QUALIFIED_TABLE} l
        JOIN {EMBEDDING_ROW_TABLE} e ON e.lawyer_id = l.id
        WHERE e.{embed_col} IS NULL AND l.{column.name} IS NOT NULL
        """
    )
    update_sql = text(
        f"UPDATE {EMBEDDING_ROW_TABLE} SET {embed_col} = CAST(:embedding AS vector) "
        f"WHERE lawyer_id = :id"
    )

    updated = 0
    with engine.begin() as conn:
        rows = conn.execute(select_sql).fetchall()

        ids, texts = [], []
        for row in rows:
            value = _row_text(row.value, column.is_array)
            if value is None:
                continue
            ids.append(row.id)
            texts.append(value)

        for start in range(0, len(texts), BATCH_SIZE):
            batch_ids = ids[start : start + BATCH_SIZE]
            batch_texts = texts[start : start + BATCH_SIZE]
            vectors = model.encode(batch_texts, show_progress_bar=False)
            for row_id, vector in zip(batch_ids, vectors):
                conn.execute(
                    update_sql,
                    {"id": row_id, "embedding": to_pgvector_literal(vector)},
                )
                updated += 1

    return updated


def main() -> None:
    model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    engine = get_engine()
    _ensure_embedding_rows(engine)
    for column in COLUMNS:
        if not column.embed:
            continue
        updated = embed_column(engine, model, column)
        print(f"{column.name}: embedded {updated} row(s)")


if __name__ == "__main__":
    main()
