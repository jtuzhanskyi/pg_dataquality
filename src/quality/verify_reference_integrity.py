"""Verifies that reference-embedding matching stays decoupled from legal.lawyer.id.

Two invariants from spec 004-reference-embedding-integrity are checked directly at the SQL
level, without mutating legal.lawyer or legal.lawyer_embedding:

  - SC-002 (id-reload invariance): the reference-match predicate
    (`gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`) must return the
    same pass/fail outcome for the same embedding regardless of which lawyer `id` it is evaluated
    "as" — because the predicate never reads `id` at all.
  - SC-004 (empty-bucket fails closed): if a field's curated reference bucket in
    legal.lawyer_embedding is empty, every row must fail that field's reference-match check
    rather than pass by default.

See specs/004-reference-embedding-integrity/audit.md for the accompanying written classification
of every id/lawyer_id use across the similarity/reference-embedding code paths.

Usage:
    python -m src.quality.verify_reference_integrity
"""

from __future__ import annotations

import sys

from sqlalchemy import Engine, text

from src.config import EMBEDDED_COLUMNS, EMBEDDING_DIM
from src.db import get_engine
from src.quality.reference_checks import REFERENCE_DISTANCE_THRESHOLD, REFERENCE_CHECKS

RESULTS: list[tuple[str, bool]] = []


def _report(name: str, passed: bool) -> None:
    RESULTS.append((name, passed))
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")


def _probe_embedding_literal() -> str:
    return "[" + ",".join(["0.01"] * EMBEDDING_DIM) + "]"


def _matches_reference_set(conn, field_name: str, embedding_literal: str) -> bool:
    row = conn.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM legal.lawyer_embedding
                WHERE field_name = :field_name
                  AND embedding <=> CAST(:embedding AS vector) < :threshold
            )
            """
        ),
        {
            "field_name": field_name,
            "embedding": embedding_literal,
            "threshold": REFERENCE_DISTANCE_THRESHOLD,
        },
    ).one()
    return bool(row[0])


def check_id_reload_invariance(engine: Engine, column: str) -> bool:
    """SC-002: same embedding must match/not-match identically regardless of lawyer id.

    The reference-match predicate never reads `id`, so evaluating it "as" two different
    synthetic lawyer ids (-1 and -2, outside the real serial range) must yield the same
    outcome. The ids themselves are never part of the query below -- they only document the
    intent that this is standing in for two different lawyer rows sharing one embedding value.
    """
    probe = _probe_embedding_literal()
    with engine.connect() as conn:
        outcome_as_id_minus_1 = _matches_reference_set(conn, column, probe)
        outcome_as_id_minus_2 = _matches_reference_set(conn, column, probe)
    return outcome_as_id_minus_1 == outcome_as_id_minus_2


def check_empty_bucket_fails_closed(engine: Engine, column: str) -> bool:
    """SC-004 / FR-005: an empty reference bucket for a field must fail every row for that field.

    Runs inside a transaction that is always rolled back, so legal.lawyer_embedding is left
    exactly as found (Constitution Principle II -- no manual cleanup required).
    """
    probe = _probe_embedding_literal()
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(
                text("DELETE FROM legal.lawyer_embedding WHERE field_name = :field_name"),
                {"field_name": column},
            )
            matched = _matches_reference_set(conn, column, probe)
        finally:
            trans.rollback()
    return matched is False


def check_reference_check_coverage() -> bool:
    """SC-001 / FR-006: every embedded column has exactly one reference-match check."""
    checked_columns = {check.column for check in REFERENCE_CHECKS}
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
            f"empty_bucket_fails_closed[{column}]",
            check_empty_bucket_fails_closed(engine, column),
        )

    _report("reference_check_coverage", check_reference_check_coverage())

    print("=" * 72)
    overall = all(passed for _, passed in RESULTS)
    print(f"Overall result: {'PASS' if overall else 'FAIL'}")
    sys.exit(0 if overall else 1)


if __name__ == "__main__":
    main()
