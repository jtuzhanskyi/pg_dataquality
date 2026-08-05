"""Run the reference-embedding semantic quality gate against legal.lawyer's current contents.

Separate from run_checks.py's whole-table lawyer_checkpoint (untouched by this feature): this
checkpoint validates legal.lawyer's current contents against the standalone reference corpus in
legal.lawyer_embedding (see sql/003_add_lawyer_embedding.sql,
src/build_reference_embeddings.py). No batch/watermark tracking — the operational model is
simply: truncate-and-reload legal.lawyer, then run this checkpoint against whatever's currently
in the table.

Prints a pass/fail summary per expectation, writes a Data Docs HTML report, and exits non-zero
if any expectation fails — same CI-gate contract as run_checks.py.

Usage:
    python -m src.quality.run_batch_checks
"""

from __future__ import annotations

import sys
from pathlib import Path

import great_expectations as gx

from src.config import EMBEDDING_VIEW_TABLE, EMBEDDING_VIEW_TABLE_NAME, SCHEMA_NAME
from src.db import get_database_url
from src.quality.reference_checks import UNEXPECTED_INDEX_COLUMN_NAMES
from src.quality.suite import BATCH_SUITE_NAME, build_batch_suite

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATASOURCE_NAME = "pg_quality"
ASSET_NAME = "lawyer_with_embeddings"
BATCH_DEFINITION_NAME = "whole_table"
VALIDATION_DEFINITION_NAME = "lawyer_batch_validation"
CHECKPOINT_NAME = "lawyer_batch_checkpoint"

RESULT_FORMAT = {
    "result_format": "COMPLETE",
    "unexpected_index_column_names": UNEXPECTED_INDEX_COLUMN_NAMES,
}


def _get_or_create_asset(datasource):
    try:
        return datasource.get_asset(ASSET_NAME)
    except LookupError:
        return datasource.add_table_asset(
            ASSET_NAME, table_name=EMBEDDING_VIEW_TABLE_NAME, schema_name=SCHEMA_NAME
        )


def _get_or_create_batch_definition(asset):
    try:
        return asset.get_batch_definition(BATCH_DEFINITION_NAME)
    except (LookupError, KeyError, ValueError):
        return asset.add_batch_definition_whole_table(BATCH_DEFINITION_NAME)


def _replace_suite(context):
    try:
        context.suites.delete(BATCH_SUITE_NAME)
    except gx.exceptions.DataContextError:
        pass
    return context.suites.add(build_batch_suite())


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


def run() -> bool:
    context = gx.get_context(mode="file", project_root_dir=str(REPO_ROOT))

    datasource = context.data_sources.add_or_update_postgres(
        DATASOURCE_NAME, connection_string=get_database_url()
    )
    asset = _get_or_create_asset(datasource)
    batch_definition = _get_or_create_batch_definition(asset)

    suite = _replace_suite(context)
    validation_definition = _replace_validation_definition(context, batch_definition, suite)
    checkpoint = _replace_checkpoint(context, validation_definition)

    result = checkpoint.run()

    print(f"\nReference-Embedding Quality Gate against {EMBEDDING_VIEW_TABLE} (suite: {BATCH_SUITE_NAME})")
    print("=" * 72)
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
