"""Populate legal.lawyer_reference_corpus with curated reference profiles.

Replaces src/build_reference_embeddings.py. legal.lawyer_reference_corpus is a standalone,
wide reference corpus — one row per curated profile, one (<field>, <field>_vector) column pair
per embedded field in src.config.COLUMNS — deliberately decoupled from individual legal.lawyer
records (see sql/005_reference_corpus_and_validation_time_encoding.sql,
contracts/reference_corpus_schema.md). This is a manual, deliberate build step: it is never
invoked automatically by generate_synthetic_data.py or the quality checkpoints, so reloading
legal.lawyer later never implicitly touches the reference corpus.

Curated profiles are generated the same way legal.lawyer's synthetic data is (src.
generate_synthetic_data.build_record), using a seed range disjoint from the default synthetic
dataset, so this is a plausible, grounded-in-the-same-domain "curated by a human reviewer"
stand-in (Constitution Principle I). Every embedded field gets a populated (<field>,
<field>_vector) pair — including fields not themselves hard-gated — so misassigned values always
have their true field available as a competing match (FR-006).

Usage:
    python -m src.build_reference_corpus --truncate
"""

from __future__ import annotations

import argparse
import random

from faker import Faker
from sentence_transformers import SentenceTransformer
from sqlalchemy import text

from src.config import COLUMNS, EMBEDDING_MODEL_NAME, QUALIFIED_REFERENCE_CORPUS_TABLE
from src.db import get_engine
from src.generate_synthetic_data import build_record
from src.quality.encode_batch import to_pgvector_literal

DEFAULT_PROFILE_COUNT = 300
DEFAULT_SEED = 9001
CURATED_BY = "synthetic-corpus-builder"


def _field_text(value, is_array: bool) -> str | None:
    if value is None:
        return None
    if is_array:
        return ", ".join(value) if len(value) > 0 else None
    return value


def build_profiles(count: int, seed: int) -> list[dict]:
    faker = Faker()
    faker.seed_instance(seed)
    rng = random.Random(seed)
    return [build_record(faker, rng, i) for i in range(count)]


def build(count: int, seed: int, truncate: bool) -> None:
    engine = get_engine()
    model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    embedded_columns = [c for c in COLUMNS if c.embed]

    profiles = build_profiles(count, seed)

    field_rows: dict[str, list[tuple[int, str]]] = {c.name: [] for c in embedded_columns}
    for profile_index, profile in enumerate(profiles):
        for column in embedded_columns:
            value = _field_text(profile.get(column.name), column.is_array)
            if value is not None:
                field_rows[column.name].append((profile_index, value))

    vectors: dict[str, dict[int, str]] = {c.name: {} for c in embedded_columns}
    for column in embedded_columns:
        rows = field_rows[column.name]
        if not rows:
            continue
        texts = [text_value for _, text_value in rows]
        encoded = model.encode(texts, show_progress_bar=False)
        for (profile_index, _), vector in zip(rows, encoded):
            vectors[column.name][profile_index] = to_pgvector_literal(vector)

    with engine.begin() as conn:
        if truncate:
            conn.execute(text(f"TRUNCATE {QUALIFIED_REFERENCE_CORPUS_TABLE} RESTART IDENTITY"))

        column_names = [c.name for c in embedded_columns]
        insert_columns = ["curated_by"]
        insert_values = [":curated_by"]
        for name in column_names:
            insert_columns.extend([name, f"{name}_vector"])
            insert_values.extend([f":{name}", f"CAST(:{name}_vector AS vector)"])

        insert_sql = text(
            f"""
            INSERT INTO {QUALIFIED_REFERENCE_CORPUS_TABLE}
                ({", ".join(insert_columns)})
            VALUES
                ({", ".join(insert_values)})
            """
        )

        params = []
        for profile_index, profile in enumerate(profiles):
            row = {"curated_by": CURATED_BY}
            for column in embedded_columns:
                row[column.name] = _field_text(profile.get(column.name), column.is_array)
                row[f"{column.name}_vector"] = vectors[column.name].get(profile_index)
            params.append(row)

        conn.execute(insert_sql, params)

    for column in embedded_columns:
        print(f"{column.name}: inserted {len(vectors[column.name])} reference example(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--count", type=int, default=DEFAULT_PROFILE_COUNT, help="Number of curated profiles to generate"
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Random seed for reproducibility")
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Clear legal.lawyer_reference_corpus before (re)building it",
    )
    args = parser.parse_args()
    build(args.count, args.seed, args.truncate)


if __name__ == "__main__":
    main()
