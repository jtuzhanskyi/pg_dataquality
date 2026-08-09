"""Per-field reference-corpus coverage: how many curated examples exist for each embedded field,
and which fields fall below the minimum needed to be checkable this run (data-model.md
`FieldCoverage`, research.md R4, FR-007).

Also documents the known indistinguishable field pairs (FR-008): fields whose content can be
genuinely ambiguous even to a careful human reviewer, so the absence of swap-detection between
them is a documented limitation rather than a silent gap.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import EMBEDDED_COLUMNS, MIN_REFERENCE_EXAMPLES, QUALIFIED_REFERENCE_CORPUS_TABLE

# Field pairs known to hold indistinguishable content even under careful review — per the
# original research doc §8.2. Swap-detection between the two members of a pair cannot be
# guaranteed by field-assignment classification alone.
INDISTINGUISHABLE_FIELD_PAIRS: list[tuple[str, str]] = [
    ("experience", "representative_matters"),
]


def field_coverage(engine: Engine) -> dict[str, int]:
    """COUNT(<field>_vector) per embedded field in legal.lawyer_reference_corpus."""
    select_list = ", ".join(f"COUNT({field}_vector) AS {field}" for field in EMBEDDED_COLUMNS)
    with engine.connect() as conn:
        row = conn.execute(text(f"SELECT {select_list} FROM {QUALIFIED_REFERENCE_CORPUS_TABLE}")).one()
    return {field: getattr(row, field) for field in EMBEDDED_COLUMNS}


def checkable_and_not_checkable_fields(
    engine: Engine, min_reference_examples: int = MIN_REFERENCE_EXAMPLES
) -> tuple[list[str], list[str]]:
    """Split embedded fields into (checkable, not_checkable) by reference-corpus coverage."""
    coverage = field_coverage(engine)
    checkable = [f for f in EMBEDDED_COLUMNS if coverage[f] >= min_reference_examples]
    not_checkable = [f for f in EMBEDDED_COLUMNS if coverage[f] < min_reference_examples]
    return checkable, not_checkable
