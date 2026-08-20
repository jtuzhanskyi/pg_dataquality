"""Cross-bucket k-th-nearest-neighbor vote between the two fields in `KNN_VOTE_FIELD_PAIR`
(spec 009-cross-bucket-knn-vote, research.md R2/R4, data-model.md `FieldAssignmentVote`).

For a value's vector, each pilot field's bucket is scored by the cosine distance to its k-th
nearest reference example in `legal.lawyer_reference_corpus` (not the single nearest, per
research.md R2 — outlier-resistant, bucket-size-invariant as long as the bucket has >= k
examples). The bucket with the smaller k-th-NN distance wins; a minimum `VOTE_MARGIN` gap between
the two scores is required before calling the result a pass or a mismatch (research.md R4), else
the vote is `not_checkable` (inconclusive).

This module is the single place the k-th-NN SQL and the pass/mismatch/not_checkable decision rule
live (Constitution Principle IV) — the GX expectation
(gx/plugins/expectations/expect_column_value_matches_field_bucket_by_knn_vote.py), the manual CLI
path (src/quality/field_match.py), and the batch-gate detail/summary printers
(src/quality/run_batch_checks.py) all call into it rather than re-deriving the query or the rule.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlalchemy as sa

from src.config import (
    K_NEIGHBORS,
    KNN_VOTE_FIELD_PAIR,
    QUALIFIED_REFERENCE_CORPUS_TABLE,
    QUALIFIED_VALIDATION_VECTOR_TABLE,
    VOTE_MARGIN,
)
from src.quality.encode_batch import to_pgvector_literal


def other_pilot_field(field: str) -> str:
    """The other member of `KNN_VOTE_FIELD_PAIR`, given one of them."""
    if field not in KNN_VOTE_FIELD_PAIR:
        raise ValueError(f"{field!r} is not in KNN_VOTE_FIELD_PAIR {KNN_VOTE_FIELD_PAIR}")
    a, b = KNN_VOTE_FIELD_PAIR
    return b if field == a else a


def kth_nn_distance_sql(field: str, vector_select_sql: str, k_sql: str) -> str:
    """SQL for the k-th-nearest-neighbor cosine distance from a query vector to `field`'s bucket.

    `vector_select_sql` is a full `SELECT ... AS vector` statement yielding the single query
    vector as a one-row derived table, cross-joined against the corpus table (a bind-parameter
    select for the Python-side `kth_nn_distance` below, or a correlated subquery reading
    legal.lawyer_validation_vectors for the GX expectation's per-row condition) — deliberately
    NOT inlined as a scalar expression in the corpus SELECT's own column list: since
    `legal.lawyer_reference_corpus` itself has an `id` column, a vector subquery referencing a
    bare `id` (meaning the outer legal.lawyer row) inlined there would incorrectly correlate to
    the corpus row's own `id` instead of bubbling out past it. Cross-joining it as a sibling,
    non-LATERAL FROM item (same convention as
    expect_column_value_matches_own_field_bucket.py's `_candidate_rankings_sql`) keeps it outside
    the corpus table's own scope, so a bare `id` inside it still resolves to the true outer row.

    `field` is always one of the two hardcoded `KNN_VOTE_FIELD_PAIR` members, never user input,
    so string-interpolating it here is safe.
    """
    return f"""
        SELECT distance FROM (
            SELECT corpus.{field}_vector <=> rv.vector AS distance
            FROM {QUALIFIED_REFERENCE_CORPUS_TABLE} corpus, ({vector_select_sql}) rv
            WHERE corpus.{field}_vector IS NOT NULL
            ORDER BY distance ASC
            LIMIT {k_sql}
        ) kth_neighborhood
        ORDER BY distance DESC
        LIMIT 1
    """


def _as_pgvector_literal(vector) -> str:
    """`vector` is either a raw embedding (numpy array/list, e.g. freshly encoded by the CLI
    path) or already a pgvector literal string (as read back from a `vector`-typed column, e.g.
    legal.lawyer_validation_vectors.vector) — accept either."""
    return vector if isinstance(vector, str) else to_pgvector_literal(vector)


def kth_nn_distance(conn, field: str, vector, k: int = K_NEIGHBORS) -> float:
    """The k-th nearest reference example's cosine distance to `vector` in `field`'s bucket."""
    sql = kth_nn_distance_sql(field, vector_select_sql="SELECT CAST(:v AS vector) AS vector", k_sql=":k")
    row = conn.execute(sa.text(sql), {"v": _as_pgvector_literal(vector), "k": k}).first()
    if row is None:
        raise ValueError(f"{field!r} bucket has no reference examples")
    return row.distance


_NEAREST_REFERENCE_TEXT_SQL_TEMPLATE = """
    SELECT {field} AS reference_text
    FROM {table}
    WHERE {field}_vector IS NOT NULL
    ORDER BY {field}_vector <=> CAST(:v AS vector) ASC
    LIMIT 1
"""


def nearest_reference_text(conn, field: str, vector) -> str:
    """The single closest reference example's source text in `field`'s bucket (debuggability,
    contracts/knn_vote_expectation.md Result — the closest example, not the k-th)."""
    sql = _NEAREST_REFERENCE_TEXT_SQL_TEMPLATE.format(
        field=field, table=QUALIFIED_REFERENCE_CORPUS_TABLE
    )
    row = conn.execute(sa.text(sql), {"v": _as_pgvector_literal(vector)}).first()
    if row is None:
        raise ValueError(f"{field!r} bucket has no reference examples")
    return row.reference_text


@dataclass(frozen=True)
class FieldAssignmentVote:
    own_field: str
    own_field_score: float
    other_field: str
    other_field_score: float
    margin: float
    winning_field: str
    outcome: str  # "pass" | "mismatch" | "not_checkable"
    nearest_reference_text: str | None


def vote(
    conn, vector, own_field: str, k: int = K_NEIGHBORS, margin: float = VOTE_MARGIN
) -> FieldAssignmentVote:
    """The cross-bucket k-th-NN vote for `vector` against `own_field` and its pilot-pair sibling.

    Decision rule (research.md R4 / data-model.md `FieldAssignmentVote`):
    - `margin_val < margin` -> "not_checkable" (inconclusive vote).
    - the smaller score belongs to `own_field` -> "pass".
    - the smaller score belongs to the other field -> "mismatch" (with the winning field's
      single nearest reference example's text, for debuggability).
    """
    other_field = other_pilot_field(own_field)
    own_score = kth_nn_distance(conn, own_field, vector, k)
    other_score = kth_nn_distance(conn, other_field, vector, k)
    margin_val = abs(own_score - other_score)
    winning_field = own_field if own_score <= other_score else other_field

    if margin_val < margin:
        outcome = "not_checkable"
    elif winning_field == own_field:
        outcome = "pass"
    else:
        outcome = "mismatch"

    reference_text = nearest_reference_text(conn, winning_field, vector) if outcome == "mismatch" else None

    return FieldAssignmentVote(
        own_field=own_field,
        own_field_score=own_score,
        other_field=other_field,
        other_field_score=other_score,
        margin=margin_val,
        winning_field=winning_field,
        outcome=outcome,
        nearest_reference_text=reference_text,
    )


def row_vote(conn, lawyer_id: int, field: str, k: int = K_NEIGHBORS, margin: float = VOTE_MARGIN) -> FieldAssignmentVote | None:
    """`vote()` for a row already encoded in legal.lawyer_validation_vectors, looked up by
    `lawyer_id`/`field` the same way `nearest_match()` is looked up for the sibling expectation.
    Returns None if the row has no validation-time-encoded vector for this field."""
    row = conn.execute(
        sa.text(
            f"SELECT vector FROM {QUALIFIED_VALIDATION_VECTOR_TABLE} "
            "WHERE lawyer_id = :lawyer_id AND field_name = :field_name"
        ),
        {"lawyer_id": lawyer_id, "field_name": field},
    ).first()
    if row is None:
        return None
    return vote(conn, row.vector, field, k, margin)


def inconclusive_rows(engine) -> list[dict]:
    """This run's rows for either `KNN_VOTE_FIELD_PAIR` field whose vote is `not_checkable` by
    margin (inconclusive), for run_batch_checks.py's summary line — distinct from the existing
    thin-bucket `not_checkable` reason (contracts/knn_vote_expectation.md Result).

    Reads legal.lawyer_validation_vectors, so must run after encode_batch.encode_current_batch()
    has (re)populated it for the current run.
    """
    rows: list[dict] = []
    with engine.connect() as conn:
        for field in KNN_VOTE_FIELD_PAIR:
            encoded = conn.execute(
                sa.text(
                    f"SELECT lawyer_id, vector FROM {QUALIFIED_VALIDATION_VECTOR_TABLE} "
                    "WHERE field_name = :field_name"
                ),
                {"field_name": field},
            ).fetchall()
            for row in encoded:
                result = vote(conn, row.vector, field)
                if result.outcome == "not_checkable":
                    rows.append(
                        {
                            "lawyer_id": row.lawyer_id,
                            "field": field,
                            "own_field_score": result.own_field_score,
                            "other_field_score": result.other_field_score,
                            "margin": result.margin,
                        }
                    )
    return rows
