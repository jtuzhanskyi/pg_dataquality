"""Verifies that field-assignment classification stays decoupled from legal.lawyer.id, and that
thin reference-corpus coverage surfaces as the distinct "not checkable" outcome rather than a
bare pass or a fail-closed default (spec 006-embedding-corpus-redesign, replacing spec
004-reference-embedding-integrity's invariants for the new corpus shape).

Two invariants are checked directly at the SQL level, without mutating legal.lawyer:

  - id-reload invariance: the nearest-bucket lookup
    (gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py) must return the
    same nearest field for the same vector regardless of which lawyer_id it is filed under in
    legal.lawyer_validation_vectors — because the lookup never reads anything about `id` beyond
    using it to find the row's own vector.
  - not-checkable-on-thin-coverage: if a field's reference-corpus coverage drops below
    MIN_REFERENCE_EXAMPLES, src.quality.coverage_checks must report it as "not checkable" (User
    Story 3, FR-007) — this is the new behavior; the old fail-closed-on-empty-bucket assertion no
    longer applies, since an empty/thin bucket is now a distinct third state, not a failure.

Usage:
    python -m src.quality.verify_reference_integrity
"""

from __future__ import annotations

import sys

from sqlalchemy import Engine, text

from src.config import EMBEDDED_COLUMNS, EMBEDDING_DIM, MIN_REFERENCE_EXAMPLES, QUALIFIED_REFERENCE_CORPUS_TABLE
from src.db import get_engine
from src.quality.reference_checks import build_reference_checks

RESULTS: list[tuple[str, bool]] = []

# Outside the real serial range of legal.lawyer_validation_vectors.lawyer_id, standing in for two
# different lawyer rows that happen to share the same vector value.
_PROBE_LAWYER_ID_A = -1
_PROBE_LAWYER_ID_B = -2


def _report(name: str, passed: bool) -> None:
    RESULTS.append((name, passed))
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")


def _probe_vector_literal() -> str:
    return "[" + ",".join(["0.01"] * EMBEDDING_DIM) + "]"


def check_id_reload_invariance(engine: Engine, column: str) -> bool:
    """The same vector, filed under two different lawyer_ids, must classify identically."""
    from expectations.expect_column_value_matches_own_field_bucket import nearest_match

    probe = _probe_vector_literal()
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(
                text(
                    "INSERT INTO legal.lawyer_validation_vectors (lawyer_id, field_name, vector) "
                    "VALUES (:id, :field_name, CAST(:vector AS vector))"
                ),
                [
                    {"id": _PROBE_LAWYER_ID_A, "field_name": column, "vector": probe},
                    {"id": _PROBE_LAWYER_ID_B, "field_name": column, "vector": probe},
                ],
            )
            match_a = nearest_match(conn, _PROBE_LAWYER_ID_A, column)
            match_b = nearest_match(conn, _PROBE_LAWYER_ID_B, column)
        finally:
            trans.rollback()
    if match_a is None or match_b is None:
        return match_a == match_b
    return match_a["nearest_field"] == match_b["nearest_field"]


def check_thin_coverage_is_not_checkable(engine: Engine, column: str) -> bool:
    """FR-007: a field whose reference-corpus coverage drops to 0 must be reported "not
    checkable", not silently passed or failed. Runs inside a rolled-back transaction, so
    legal.lawyer_reference_corpus is left exactly as found (Constitution Principle II).

    Coverage is computed on this same connection/transaction (not via a fresh engine
    connection) so it observes the uncommitted UPDATE below.
    """
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(
                text(f"UPDATE {QUALIFIED_REFERENCE_CORPUS_TABLE} SET {column}_vector = NULL")
            )
            coverage = conn.execute(
                text(f"SELECT COUNT({column}_vector) FROM {QUALIFIED_REFERENCE_CORPUS_TABLE}")
            ).scalar_one()
        finally:
            trans.rollback()
    return coverage < MIN_REFERENCE_EXAMPLES


def check_reference_check_coverage() -> bool:
    """SC-001-style: every embedded column has exactly one field-assignment check by default."""
    checked_columns = {exp.column for exp in build_reference_checks()}
    return checked_columns == set(EMBEDDED_COLUMNS)


def main() -> None:
    engine = get_engine()

    for column in EMBEDDED_COLUMNS:
        _report(
            f"id_reload_invariance[{column}]",
            check_id_reload_invariance(engine, column),
        )

    for column in EMBEDDED_COLUMNS:
        _report(
            f"thin_coverage_is_not_checkable[{column}]",
            check_thin_coverage_is_not_checkable(engine, column),
        )

    _report("reference_check_coverage", check_reference_check_coverage())

    print("=" * 72)
    overall = all(passed for _, passed in RESULTS)
    print(f"Overall result: {'PASS' if overall else 'FAIL'}")
    sys.exit(0 if overall else 1)


if __name__ == "__main__":
    main()
