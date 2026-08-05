"""Reference-embedding semantic checks: one custom `ColumnMapExpectation` per embedded column,
comparing each row's embedding against the standalone reference corpus in
legal.lawyer_embedding (see gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py,
sql/003_add_lawyer_embedding.sql, src/build_reference_embeddings.py).

`column` is set to the source descriptive column name (e.g. "title"), not the embedding column —
per-row embeddings no longer live on legal.lawyer (see sql/004_move_row_embeddings.sql) and these
checks run against legal.lawyer_with_embeddings (src/quality/run_batch_checks.py), a view exposing
each descriptive column alongside its `<name>_embedding` sibling on the same row. This makes Great
Expectations' standard renderer show the real attorney data value as "Unexpected value" on failure
instead of a raw vector (spec 003-drop-embeddings-readable-reports).

Note: the failing-rows table's extra columns (`id` + every descriptive attribute, so a failure
always shows the offending value alongside the record identifier) are configured via
`unexpected_index_column_names` on the *Checkpoint* that runs these expectations
(src/quality/run_batch_checks.py), not per-expectation here — GX only honors
`unexpected_index_column_names` when set via `Checkpoint(result_format=...)` /
`batch.validate(..., result_format=...)` at run time; it has no effect as a constructor kwarg on
the Expectation itself (confirmed empirically against this GX version — a single result_format
applies uniformly to every expectation in a checkpoint, so it can't vary per column, but
including every descriptive column's name still surfaces whichever one actually failed).
"""

from __future__ import annotations

import sys
from pathlib import Path

from src.config import COLUMNS

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PLUGINS_DIR = REPO_ROOT / "gx" / "plugins"
if str(PLUGINS_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGINS_DIR))

from expectations.expect_column_embedding_to_match_reference_set import (  # noqa: E402
    ExpectColumnEmbeddingToMatchReferenceSet,
)

# Cosine distance (pgvector `<=>`) beyond which no reference embedding counts as a match —
# same naming style as NAME_DISTANCE_THRESHOLD / OUTLIER_DISTANCE_THRESHOLD in
# similarity_checks.py.
REFERENCE_DISTANCE_THRESHOLD = 0.7

REFERENCE_CHECKS = [
    ExpectColumnEmbeddingToMatchReferenceSet(
        column=col.name,
        field_name=col.name,
        distance_threshold=REFERENCE_DISTANCE_THRESHOLD,
    )
    for col in COLUMNS
    if col.embed
]

# The failing-rows table columns for the Checkpoint's `result_format` in run_batch_checks.py:
# `id` plus every descriptive attribute, so whichever column actually failed is visible.
UNEXPECTED_INDEX_COLUMN_NAMES = ["id"] + [col.name for col in COLUMNS if col.embed]
