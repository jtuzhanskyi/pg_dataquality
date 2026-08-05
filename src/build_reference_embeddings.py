"""Populate legal.lawyer_embedding from a trusted snapshot of legal.lawyer.

legal.lawyer_embedding is a standalone reference corpus of known-good embeddings, one bucket
per embedded column (tagged by field_name), deliberately decoupled from individual legal.lawyer
records — see sql/003_add_lawyer_embedding.sql. This is a manual, deliberate build step: it is
never invoked automatically by generate_synthetic_data.py, generate_embeddings.py, or the
quality checkpoints, so reloading legal.lawyer later never implicitly touches the reference
corpus.

Usage:
    python -m src.build_reference_embeddings --truncate
"""

from __future__ import annotations

import argparse

from sqlalchemy import text

from src.config import COLUMNS, EMBEDDING_ROW_TABLE, QUALIFIED_TABLE, embedding_column
from src.db import get_engine

INSERT_SQL_TEMPLATE = """
    INSERT INTO legal.lawyer_embedding (field_name, embedding)
    SELECT :field_name, e.{embed_col}
    FROM {table} l
    JOIN {embedding_row_table} e ON e.lawyer_id = l.id
    WHERE e.{embed_col} IS NOT NULL
"""


def build(truncate: bool) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        if truncate:
            conn.execute(text("TRUNCATE legal.lawyer_embedding RESTART IDENTITY"))

        for column in COLUMNS:
            if not column.embed:
                continue
            embed_col = embedding_column(column.name)
            insert_sql = text(
                INSERT_SQL_TEMPLATE.format(
                    embed_col=embed_col,
                    table=QUALIFIED_TABLE,
                    embedding_row_table=EMBEDDING_ROW_TABLE,
                )
            )
            result = conn.execute(insert_sql, {"field_name": column.name})
            print(f"{column.name}: copied {result.rowcount} reference embedding(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Clear legal.lawyer_embedding before (re)building it",
    )
    args = parser.parse_args()
    build(args.truncate)


if __name__ == "__main__":
    main()
