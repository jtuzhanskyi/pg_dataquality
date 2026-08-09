"""pgvector-backed semantic data-quality checks.

Near-duplicate detection and semantic outlier detection — see `research.md` ("Wiring similarity
checks into Great Expectations") and `data-model.md` ("Validation Rules Summary") for the design
rationale. Each check is expressed as a raw SQL query returning the rows considered "unexpected";
`{batch}` is substituted by Great Expectations with the table/batch under validation.

Per-row vectors no longer live in a persisted sibling table — they live in
QUALIFIED_VALIDATION_VECTOR_TABLE (legal.lawyer_validation_vectors), a run-scoped scratch table
freshly (re)populated by src/quality/encode_batch.py at the start of every checkpoint run (spec
006-embedding-corpus-redesign), keyed by `(lawyer_id, field_name)`. Every query below joins to
that table, filtered to the relevant `field_name`, instead of reading a persisted embedding
column.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.config import QUALIFIED_VALIDATION_VECTOR_TABLE

# Cosine similarity above which two rows in the same firm are considered a likely duplicate.
NAME_SIMILARITY_THRESHOLD = 0.97
# pgvector's `<=>` operator returns cosine *distance* (1 - similarity).
NAME_DISTANCE_THRESHOLD = 1 - NAME_SIMILARITY_THRESHOLD

# Cosine distance from the table centroid beyond which a practice_areas vector is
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
        "Flags pairs of distinct rows in the same firm whose name vectors are more than "
        f"{NAME_SIMILARITY_THRESHOLD:.0%} cosine-similar (likely duplicate directory entries)."
    ),
    # Per-row vectors live in the run-scoped legal.lawyer_validation_vectors, joined by lawyer_id
    # and filtered to field_name = 'name'. Each side of the self-join gets its own join to that
    # table since vectors are no longer columns on the batch table itself.
    query=f"""
        SELECT a.id AS id_a, b.id AS id_b, a.name AS name_a, b.name AS name_b,
               1 - (va.vector <=> vb.vector) AS similarity
        FROM {{batch}} a
        JOIN {{batch}} b ON a.id < b.id AND a.firm_name = b.firm_name
        JOIN {QUALIFIED_VALIDATION_VECTOR_TABLE} va ON va.lawyer_id = a.id AND va.field_name = 'name'
        JOIN {QUALIFIED_VALIDATION_VECTOR_TABLE} vb ON vb.lawyer_id = b.id AND vb.field_name = 'name'
        WHERE (va.vector <=> vb.vector) < {NAME_DISTANCE_THRESHOLD}
    """,
)


PRACTICE_AREAS_OUTLIER_CHECK = SimilarityCheck(
    name="practice_areas_outliers",
    description=(
        "Flags rows whose practice_areas vector is a semantic outlier — cosine distance "
        f"greater than {OUTLIER_DISTANCE_THRESHOLD} from the table's centroid vector."
    ),
    # NOTE: deliberately a JOIN (not a CTE or comma-join) with `{batch}` appearing exactly
    # once — Great Expectations' placeholder substitution for UnexpectedRowsExpectation only
    # reliably rewrites the simple `FROM {batch} <alias>` / `JOIN {batch} <alias>` shape;
    # CTEs and multiple/comma-joined `{batch}` references were found (empirically) to produce
    # invalid SQL. The centroid subquery and the vector join below intentionally reference the
    # real table name rather than `{batch}` since this project only ever uses a single
    # whole-table batch, and per-row vectors live in the scratch table, not on `{batch}`.
    query=f"""
        SELECT l.id, (v.vector <=> c.centroid) AS distance_from_centroid
        FROM {{batch}} l
        JOIN {QUALIFIED_VALIDATION_VECTOR_TABLE} v ON v.lawyer_id = l.id AND v.field_name = 'practice_areas'
        JOIN (
            SELECT avg(vector) AS centroid FROM {QUALIFIED_VALIDATION_VECTOR_TABLE}
            WHERE field_name = 'practice_areas'
        ) c ON true
        WHERE (v.vector <=> c.centroid) > {OUTLIER_DISTANCE_THRESHOLD}
    """,
)


SIMILARITY_CHECKS: list[SimilarityCheck] = [
    NEAR_DUPLICATE_CHECK,
    PRACTICE_AREAS_OUTLIER_CHECK,
]
