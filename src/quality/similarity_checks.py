"""pgvector-backed semantic data-quality checks.

Near-duplicate detection, embedding/text null-consistency, and semantic outlier detection —
see `research.md` ("Wiring similarity checks into Great Expectations") and `data-model.md`
("Validation Rules Summary") for the design rationale. Each check is expressed as a raw SQL
query returning the rows considered "unexpected"; `{batch}` is substituted by Great
Expectations with the table/batch under validation.

Per-row embeddings no longer live as columns on `{batch}` itself (legal.lawyer) — they live in
EMBEDDING_ROW_TABLE (legal.lawyer_embedding_row), joined by `lawyer_id` (see
sql/004_move_row_embeddings.sql, spec 003-drop-embeddings-readable-reports). Every query below
joins to that table explicitly rather than reading an embedding column directly off `{batch}`.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.config import EMBEDDED_COLUMNS, EMBEDDING_ROW_TABLE, embedding_column

# Cosine similarity above which two rows in the same firm are considered a likely duplicate.
NAME_SIMILARITY_THRESHOLD = 0.97
# pgvector's `<=>` operator returns cosine *distance* (1 - similarity).
NAME_DISTANCE_THRESHOLD = 1 - NAME_SIMILARITY_THRESHOLD

# Cosine distance from the table centroid beyond which a practice_areas embedding is
# considered a semantic outlier (e.g. a failed/garbage embedding).
OUTLIER_DISTANCE_THRESHOLD = 0.9


@dataclass(frozen=True)
class SimilarityCheck:
    name: str
    description: str
    query: str


NEAR_DUPLICATE_CHECK = SimilarityCheck(
    name="near_duplicate_names",
    description=(
        "Flags pairs of distinct rows in the same firm whose name embeddings are more than "
        f"{NAME_SIMILARITY_THRESHOLD:.0%} cosine-similar (likely duplicate directory entries)."
    ),
    # Per-row embeddings live in EMBEDDING_ROW_TABLE (legal.lawyer_embedding_row), joined by id —
    # see sql/004_move_row_embeddings.sql. Each side of the self-join gets its own join to that
    # table since the embeddings are no longer columns on the batch table itself.
    query=f"""
        SELECT a.id AS id_a, b.id AS id_b, a.name AS name_a, b.name AS name_b,
               1 - (ea.name_embedding <=> eb.name_embedding) AS similarity
        FROM {{batch}} a
        JOIN {{batch}} b ON a.id < b.id AND a.firm_name = b.firm_name
        JOIN {EMBEDDING_ROW_TABLE} ea ON ea.lawyer_id = a.id
        JOIN {EMBEDDING_ROW_TABLE} eb ON eb.lawyer_id = b.id
        WHERE ea.name_embedding IS NOT NULL AND eb.name_embedding IS NOT NULL
          AND (ea.name_embedding <=> eb.name_embedding) < {NAME_DISTANCE_THRESHOLD}
    """,
)


def _consistency_query_for(column: str) -> str:
    embed_col = embedding_column(column)
    return f"""
        SELECT l.id, '{column}' AS column_name
        FROM {{batch}} l
        LEFT JOIN {EMBEDDING_ROW_TABLE} e ON e.lawyer_id = l.id
        WHERE (l.{column} IS NOT NULL) IS DISTINCT FROM (e.{embed_col} IS NOT NULL)
    """


EMBEDDING_CONSISTENCY_CHECK = SimilarityCheck(
    name="embedding_text_consistency",
    description=(
        "Flags rows where an embedded column's text and its vector embedding disagree on "
        "presence — text without an embedding, or an embedding without source text."
    ),
    query=" UNION ALL ".join(_consistency_query_for(c) for c in EMBEDDED_COLUMNS),
)


PRACTICE_AREAS_OUTLIER_CHECK = SimilarityCheck(
    name="practice_areas_outliers",
    description=(
        "Flags rows whose practice_areas embedding is a semantic outlier — cosine distance "
        f"greater than {OUTLIER_DISTANCE_THRESHOLD} from the table's centroid embedding."
    ),
    # NOTE: deliberately a JOIN (not a CTE or comma-join) with `{batch}` appearing exactly
    # once — Great Expectations' placeholder substitution for UnexpectedRowsExpectation only
    # reliably rewrites the simple `FROM {batch} <alias>` / `JOIN {batch} <alias>` shape;
    # CTEs and multiple/comma-joined `{batch}` references were found (empirically) to produce
    # invalid SQL. The centroid subquery and the embedding join below intentionally reference
    # the real table names rather than `{batch}` since this project only ever uses a single
    # whole-table batch, and per-row embeddings live in EMBEDDING_ROW_TABLE, not on `{batch}`.
    query=f"""
        SELECT l.id, (e.practice_areas_embedding <=> c.centroid) AS distance_from_centroid
        FROM {{batch}} l
        JOIN {EMBEDDING_ROW_TABLE} e ON e.lawyer_id = l.id
        JOIN (SELECT avg(practice_areas_embedding) AS centroid FROM {EMBEDDING_ROW_TABLE}) c ON true
        WHERE e.practice_areas_embedding IS NOT NULL
          AND (e.practice_areas_embedding <=> c.centroid) > {OUTLIER_DISTANCE_THRESHOLD}
    """,
)


SIMILARITY_CHECKS: list[SimilarityCheck] = [
    NEAR_DUPLICATE_CHECK,
    EMBEDDING_CONSISTENCY_CHECK,
    PRACTICE_AREAS_OUTLIER_CHECK,
]
