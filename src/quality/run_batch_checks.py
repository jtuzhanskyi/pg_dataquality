"""Run the field-assignment semantic quality gate against legal.lawyer's current contents.

Separate from run_checks.py's whole-table lawyer_checkpoint (untouched by this feature): this
checkpoint validates legal.lawyer's current contents against the standalone reference corpus in
legal.lawyer_reference_corpus (see sql/005_reference_corpus_and_validation_time_encoding.sql,
src/build_reference_corpus.py). No batch/watermark tracking — the operational model is simply:
truncate-and-reload legal.lawyer, then run this checkpoint against whatever's currently in the
table.

The batch source is legal.lawyer directly — no join view. Before building/running the
checkpoint, every embedded field's current text is encoded in one batched pass and written to the
run-scoped legal.lawyer_validation_vectors scratch table (src/quality/encode_batch.py), so the
field-assignment expectation always compares against current text, never a stale persisted
vector (FR-004/FR-005).

Fields whose reference-corpus coverage is below MIN_REFERENCE_EXAMPLES are excluded from the
suite entirely and reported as a distinct "not checkable" state (User Story 3, FR-007) — never
folded into the pass or fail counts.

Prints a pass/fail summary per expectation, writes a Data Docs HTML report, and exits non-zero
if any expectation fails — same CI-gate contract as run_checks.py.

Usage:
    python -m src.quality.run_batch_checks
"""

from __future__ import annotations

import sys
from pathlib import Path

import great_expectations as gx

from src.config import QUALIFIED_TABLE, SCHEMA_NAME, TABLE_NAME
from src.db import get_database_url, get_engine
from src.quality.coverage_checks import INDISTINGUISHABLE_FIELD_PAIRS, checkable_and_not_checkable_fields
from src.quality.encode_batch import encode_current_batch
from src.quality.knn_vote import inconclusive_rows, row_vote
from src.quality.reference_checks import UNEXPECTED_INDEX_COLUMN_NAMES
from src.quality.suite import BATCH_SUITE_NAME, build_batch_suite

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATASOURCE_NAME = "pg_quality"
ASSET_NAME = "lawyer_batch"
BATCH_DEFINITION_NAME = "whole_table"
VALIDATION_DEFINITION_NAME = "lawyer_batch_validation"
CHECKPOINT_NAME = "lawyer_batch_checkpoint"

FIELD_ASSIGNMENT_EXPECTATION_TYPE = "expect_column_value_matches_own_field_bucket"
FIELD_ASSIGNMENT_KNN_VOTE_EXPECTATION_TYPE = "expect_column_value_matches_field_bucket_by_knn_vote"

RESULT_FORMAT = {
    "result_format": "COMPLETE",
    "unexpected_index_column_names": UNEXPECTED_INDEX_COLUMN_NAMES,
}


def _get_or_create_asset(datasource):
    try:
        return datasource.get_asset(ASSET_NAME)
    except LookupError:
        return datasource.add_table_asset(ASSET_NAME, table_name=TABLE_NAME, schema_name=SCHEMA_NAME)


def _get_or_create_batch_definition(asset):
    try:
        return asset.get_batch_definition(BATCH_DEFINITION_NAME)
    except (LookupError, KeyError, ValueError):
        return asset.add_batch_definition_whole_table(BATCH_DEFINITION_NAME)


def _replace_suite(context, checkable_fields):
    try:
        context.suites.delete(BATCH_SUITE_NAME)
    except gx.exceptions.DataContextError:
        pass
    return context.suites.add(build_batch_suite(checkable_fields))


def _replace_validation_definition(context, batch_definition, suite):
    try:
        context.validation_definitions.delete(VALIDATION_DEFINITION_NAME)
    except gx.exceptions.DataContextError:
        pass
    vd = gx.ValidationDefinition(
        name=VALIDATION_DEFINITION_NAME, data=batch_definition, suite=suite
    )
    return context.validation_definitions.add(vd)


def _replace_checkpoint(context, validation_definition):
    try:
        context.checkpoints.delete(CHECKPOINT_NAME)
    except gx.exceptions.DataContextError:
        pass
    checkpoint = gx.Checkpoint(
        name=CHECKPOINT_NAME,
        validation_definitions=[validation_definition],
        result_format=RESULT_FORMAT,
    )
    return context.checkpoints.add(checkpoint)


def _print_field_assignment_detail(conn, expectation_result) -> None:
    """Print, per failing row, the offending value alongside the nearest reference example's
    source text (FR-002) — resolved with a targeted lookup rather than as a batch column, since
    nearest_field/nearest_reference_text are computed, not columns on legal.lawyer (FR-003)."""
    from expectations.expect_column_value_matches_own_field_bucket import nearest_match

    column = expectation_result.expectation_config.kwargs.get("column")
    unexpected_index_list = expectation_result.result.get("unexpected_index_list") or []
    for entry in unexpected_index_list:
        lawyer_id = entry.get("id")
        value = entry.get(column)
        match = nearest_match(conn, lawyer_id, column)
        if match is None:
            print(f"    id={lawyer_id} {column}={value!r}: no nearest match found")
            continue
        print(
            f"    id={lawyer_id} {column}={value!r} -> nearest_field={match['nearest_field']} "
            f"nearest_distance={match['nearest_distance']:.4f} "
            f"nearest_reference_text={match['nearest_reference_text']!r}"
        )


def _print_knn_vote_detail(conn, expectation_result) -> None:
    """Print, per failing row, the offending value alongside the cross-bucket k-th-NN vote's
    winning field and both buckets' scores (contracts/knn_vote_expectation.md Result), parallel
    to `_print_field_assignment_detail` above but for the pilot pair's vote-based expectation."""
    column = expectation_result.expectation_config.kwargs.get("column")
    unexpected_index_list = expectation_result.result.get("unexpected_index_list") or []
    for entry in unexpected_index_list:
        lawyer_id = entry.get("id")
        value = entry.get(column)
        result = row_vote(conn, lawyer_id, column)
        if result is None:
            print(f"    id={lawyer_id} {column}={value!r}: no encoded vector found")
            continue
        print(
            f"    id={lawyer_id} {column}={value!r} -> winning_field={result.winning_field} "
            f"own_field_score={result.own_field_score:.4f} "
            f"other_field_score={result.other_field_score:.4f} margin={result.margin:.4f} "
            f"nearest_reference_text={result.nearest_reference_text!r}"
        )


def run() -> bool:
    engine = get_engine()

    checkable_fields, not_checkable_fields = checkable_and_not_checkable_fields(engine)
    encode_current_batch(engine)

    context = gx.get_context(mode="file", project_root_dir=str(REPO_ROOT))

    datasource = context.data_sources.add_or_update_postgres(
        DATASOURCE_NAME, connection_string=get_database_url()
    )
    asset = _get_or_create_asset(datasource)
    batch_definition = _get_or_create_batch_definition(asset)

    suite = _replace_suite(context, checkable_fields)
    validation_definition = _replace_validation_definition(context, batch_definition, suite)
    checkpoint = _replace_checkpoint(context, validation_definition)

    result = checkpoint.run()

    print(f"\nField-Assignment Quality Gate against {QUALIFIED_TABLE} (suite: {BATCH_SUITE_NAME})")
    print("=" * 72)
    with engine.connect() as conn:
        for run_result in result.run_results.values():
            for expectation_result in run_result.results:
                status = "PASS" if expectation_result.success else "FAIL"
                exp_type = expectation_result.expectation_config.type
                detail = ""
                if not expectation_result.success and expectation_result.result:
                    unexpected_count = expectation_result.result.get("unexpected_count")
                    column = expectation_result.expectation_config.kwargs.get("column")
                    if unexpected_count is not None:
                        detail = f" -> {column}: {unexpected_count} unexpected"
                    else:
                        detail = f" -> {expectation_result.result}"
                print(f"[{status}] {exp_type}{detail}")
                if not expectation_result.success and exp_type == FIELD_ASSIGNMENT_EXPECTATION_TYPE:
                    _print_field_assignment_detail(conn, expectation_result)
                elif not expectation_result.success and exp_type == FIELD_ASSIGNMENT_KNN_VOTE_EXPECTATION_TYPE:
                    _print_knn_vote_detail(conn, expectation_result)

    print("=" * 72)
    if not_checkable_fields:
        print(f"NOT CHECKABLE (insufficient reference-corpus coverage): {', '.join(not_checkable_fields)}")
    else:
        print("NOT CHECKABLE: none — every embedded field has sufficient reference-corpus coverage")
    print(
        "Known indistinguishable field pairs (no swap-detection between these): "
        + ", ".join(f"{a}/{b}" for a, b in INDISTINGUISHABLE_FIELD_PAIRS)
    )

    vote_not_checkable = inconclusive_rows(engine)
    if vote_not_checkable:
        print(f"INCONCLUSIVE VOTE (margin below threshold): {len(vote_not_checkable)} row(s) — see Data Docs for detail")
        for row in vote_not_checkable:
            print(
                f"    lawyer_id={row['lawyer_id']} field={row['field']} "
                f"own_field_score={row['own_field_score']:.4f} "
                f"other_field_score={row['other_field_score']:.4f} margin={row['margin']:.4f}"
            )
    else:
        print("INCONCLUSIVE VOTE (margin below threshold): none")

    print("=" * 72)
    print(f"Overall result: {'PASS' if result.success else 'FAIL'}")

    context.build_data_docs()
    for site in context.get_docs_sites_urls():
        print(f"Data Docs: {site['site_url']}")

    return result.success


def main() -> None:
    success = run()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
