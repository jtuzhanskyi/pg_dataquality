"""Run the Great Expectations data-quality checkpoint against legal.lawyer.

Prints a pass/fail summary per expectation, writes a Data Docs HTML report, and exits
non-zero if any expectation fails — suitable as a CI gate (Constitution Principle V).

Usage:
    python -m src.quality.run_checks
"""

from __future__ import annotations

import sys
from pathlib import Path

import great_expectations as gx

from src.config import QUALIFIED_TABLE, SCHEMA_NAME, TABLE_NAME
from src.db import get_database_url, get_engine
from src.quality.encode_batch import encode_current_batch
from src.quality.suite import SUITE_NAME, build_suite

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATASOURCE_NAME = "pg_quality"
ASSET_NAME = "lawyer"
BATCH_DEFINITION_NAME = "whole_table"
VALIDATION_DEFINITION_NAME = "lawyer_validation"
CHECKPOINT_NAME = "lawyer_checkpoint"


def _get_or_create_asset(datasource):
    try:
        return datasource.get_asset(ASSET_NAME)
    except LookupError:
        return datasource.add_table_asset(
            ASSET_NAME, table_name=TABLE_NAME, schema_name=SCHEMA_NAME
        )


def _get_or_create_batch_definition(asset):
    try:
        return asset.get_batch_definition(BATCH_DEFINITION_NAME)
    except (LookupError, KeyError, ValueError):
        return asset.add_batch_definition_whole_table(BATCH_DEFINITION_NAME)


def _replace_suite(context):
    try:
        context.suites.delete(SUITE_NAME)
    except gx.exceptions.DataContextError:
        pass
    return context.suites.add(build_suite())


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
        name=CHECKPOINT_NAME, validation_definitions=[validation_definition]
    )
    return context.checkpoints.add(checkpoint)


def run() -> bool:
    # SIMILARITY_CHECKS (build_suite(), src/quality/similarity_checks.py) read per-row vectors
    # from the run-scoped legal.lawyer_validation_vectors scratch table — encode current text
    # into it before validating, same as run_batch_checks.py, so there is no stale-vector risk
    # here either (spec 006-embedding-corpus-redesign).
    encode_current_batch(get_engine())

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

    print(f"\nData Quality Check Run against {QUALIFIED_TABLE} (suite: {SUITE_NAME})")
    print("=" * 72)
    for run_result in result.run_results.values():
        for expectation_result in run_result.results:
            status = "PASS" if expectation_result.success else "FAIL"
            exp_type = expectation_result.expectation_config.type
            description = expectation_result.expectation_config.notes or ""
            detail = ""
            if not expectation_result.success and expectation_result.result:
                detail = f" -> {expectation_result.result.get('observed_value', expectation_result.result)}"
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
