"""Generate a mixed good/wrong dataset in legal.lawyer to negative-test the GX quality gate.

Targets `lawyer_batch_suite` (`src/quality/run_batch_checks.py`), specifically the
`expect_column_value_matches_own_field_bucket` check (spec 006-embedding-corpus-redesign): wrong
records are built with off-topic filler text for a given column, so its validation-time-encoded
vector classifies nearest to some other embedded field's bucket in `legal.lawyer_reference_corpus`
rather than its own — the check correctly reports a field-assignment mismatch. One additional
wrong-record category (`invalid_title`) exercises the batch suite's structural
`expect_column_values_to_be_in_set` check for comparison.

Inserts a configurable number of "good" records (pass every batch-suite rule) and "wrong"
records (each deliberately violates exactly one batch-suite rule), tags every inserted row for
later identification, and writes a manifest recording which wrong record maps to which intended
violation.

Usage:
    python -m src.generate_negative_dataset --good 75 --wrong 25 --seed 42 --truncate
    python -m src.generate_negative_dataset --cleanup
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from faker import Faker
from sqlalchemy import text

from src.config import QUALIFIED_TABLE, TITLES
from src.db import get_engine
from src.generate_synthetic_data import build_record

DEFAULT_GOOD_COUNT = 75
DEFAULT_WRONG_COUNT = 25
DEFAULT_SEED = 42

NAME_TAG = "[NEGTEST]"
EMAIL_DOMAIN_TAG = "negtest.pgquality.local"

MANIFEST_PATH = Path("gx/uncommitted/negative_dataset_manifest.json")

VIOLATION_BUILDERS_ORDER = [
    "invalid_title",
    "name_reference_mismatch",
    "firm_name_reference_mismatch",
    "practice_area_reference_mismatch",
]

EXPECTED_EXPECTATION_TYPE = {
    "invalid_title": "expect_column_values_to_be_in_set",
    "name_reference_mismatch": "expect_column_value_matches_own_field_bucket",
    "firm_name_reference_mismatch": "expect_column_value_matches_own_field_bucket",
    "practice_area_reference_mismatch": "expect_column_value_matches_own_field_bucket",
}

INSERT_SQL = text(
    f"""
    INSERT INTO {QUALIFIED_TABLE}
        (name, firm_name, title, practice_areas, email, phone, office, experience,
         representative_matters, education, bar_admissions, recognitions, publications,
         languages)
    VALUES
        (:name, :firm_name, :title, :practice_areas, :email, :phone, :office, :experience,
         :representative_matters, :education, :bar_admissions, :recognitions, :publications,
         :languages)
    ON CONFLICT (email) DO UPDATE SET
        name = EXCLUDED.name,
        firm_name = EXCLUDED.firm_name,
        title = EXCLUDED.title,
        practice_areas = EXCLUDED.practice_areas,
        phone = EXCLUDED.phone,
        office = EXCLUDED.office,
        experience = EXCLUDED.experience,
        representative_matters = EXCLUDED.representative_matters,
        education = EXCLUDED.education,
        bar_admissions = EXCLUDED.bar_admissions,
        recognitions = EXCLUDED.recognitions,
        publications = EXCLUDED.publications,
        languages = EXCLUDED.languages,
        updated_at = now()
    """
)

CLEANUP_SQL = text(f"DELETE FROM {QUALIFIED_TABLE} WHERE name LIKE :pattern")


def tag_record(record: dict, index: int) -> dict:
    """Prefix name and rewrite the email domain so this row is identifiable/removable later."""
    tagged = dict(record)
    tagged["name"] = f"{NAME_TAG} {record['name']}"
    tagged["email"] = f"negtest-{index}@{EMAIL_DOMAIN_TAG}"
    return tagged


def build_invalid_title_record(faker: Faker, rng: random.Random, index: int) -> dict:
    record = build_record(faker, rng, index)
    invalid_titles = [t for t in ["Managing Director", "Legal Intern", "Chairman"] if t not in TITLES]
    record["title"] = rng.choice(invalid_titles)
    return record


# Each phrase below is off-topic filler text, chosen so its vector lands far from every bucket
# in legal.lawyer_reference_corpus for the field it's inserted into — including that field's own
# bucket — so expect_column_value_matches_own_field_bucket's argmin lands on some other field's
# bucket instead, reporting a field-assignment mismatch.
NAME_MISMATCH_PHRASES = [
    "0101010101 1010101010 0101010101",
    "A committee of squirrels ratified the interstellar taco treaty",
]

FIRM_NAME_MISMATCH_PHRASES = [
    "Banana Spaceship Corp",
    "ACME Anvils & Rockets Cartoon Co",
]

PRACTICE_AREA_MISMATCH_PHRASES = [
    "The quick brown fox jumps over the lazy dog 88888",
    "Purple elephants ride bicycles across the moon at midnight",
    "Seventeen kazoos performed a symphony for the pineapple committee",
    "The disco ball hummed opera while riding a unicycle through Antarctica",
    "Bright neon jellyfish tap-danced across a frozen volcano at noon",
    "Seventeen accordions serenaded a submarine full of confused giraffes",
]


def build_name_reference_mismatch_record(faker: Faker, rng: random.Random, index: int) -> dict:
    record = build_record(faker, rng, index)
    record["name"] = NAME_MISMATCH_PHRASES[index % len(NAME_MISMATCH_PHRASES)]
    return record


def build_firm_name_reference_mismatch_record(
    faker: Faker, rng: random.Random, index: int
) -> dict:
    record = build_record(faker, rng, index)
    record["firm_name"] = FIRM_NAME_MISMATCH_PHRASES[index % len(FIRM_NAME_MISMATCH_PHRASES)]
    return record


def build_practice_area_reference_mismatch_record(
    faker: Faker, rng: random.Random, index: int
) -> dict:
    record = build_record(faker, rng, index)
    record["practice_areas"] = [
        PRACTICE_AREA_MISMATCH_PHRASES[index % len(PRACTICE_AREA_MISMATCH_PHRASES)]
    ]
    return record


BUILDERS = {
    "invalid_title": build_invalid_title_record,
    "name_reference_mismatch": build_name_reference_mismatch_record,
    "firm_name_reference_mismatch": build_firm_name_reference_mismatch_record,
    "practice_area_reference_mismatch": build_practice_area_reference_mismatch_record,
}


def build_wrong_records(
    faker: Faker, rng: random.Random, wrong_count: int, start_index: int
) -> tuple[list[dict], list[dict]]:
    """Return (wrong_records, violation_metadata)."""
    wrong_records: list[dict] = []
    violations: list[dict] = []

    for i in range(wrong_count):
        violation_type = VIOLATION_BUILDERS_ORDER[i % len(VIOLATION_BUILDERS_ORDER)]
        index = start_index + i
        record = BUILDERS[violation_type](faker, rng, index)

        wrong_records.append(record)
        violations.append(
            {
                "violation_type": violation_type,
                "expected_expectation_type": EXPECTED_EXPECTATION_TYPE[violation_type],
            }
        )

    return wrong_records, violations


def write_manifest(
    good_records: list[dict],
    wrong_records: list[dict],
    violations: list[dict],
    seed: int,
    path: Path = MANIFEST_PATH,
) -> None:
    manifest = {
        "seed": seed,
        "good_count": len(good_records),
        "wrong_count": len(wrong_records),
        "tag": {
            "name_prefix": NAME_TAG,
            "email_domain": EMAIL_DOMAIN_TAG,
        },
        "wrong_records": [
            {
                "email": record["email"],
                "name": record["name"],
                "firm_name": record["firm_name"],
                "violation_type": violation["violation_type"],
                "expected_expectation_type": violation["expected_expectation_type"],
            }
            for record, violation in zip(wrong_records, violations)
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        json.dump(manifest, f, indent=2)


def generate(
    good_count: int, wrong_count: int, seed: int, truncate: bool
) -> tuple[list[dict], list[dict], list[dict]]:
    faker = Faker()
    faker.seed_instance(seed)
    rng = random.Random(seed)

    wrong_records, violations = build_wrong_records(faker, rng, wrong_count, start_index=0)
    good_records = [build_record(faker, rng, wrong_count + i) for i in range(good_count)]

    tagged_good = [tag_record(r, i) for i, r in enumerate(good_records)]
    tagged_wrong = [tag_record(r, len(tagged_good) + i) for i, r in enumerate(wrong_records)]

    engine = get_engine()
    with engine.begin() as conn:
        if truncate:
            conn.execute(text(f"TRUNCATE {QUALIFIED_TABLE} RESTART IDENTITY CASCADE"))
        conn.execute(INSERT_SQL, tagged_good + tagged_wrong)

    write_manifest(tagged_good, tagged_wrong, violations, seed)

    print(
        f"Inserted {len(tagged_good)} good / {len(tagged_wrong)} wrong records into "
        f"{QUALIFIED_TABLE} (seed={seed}). Manifest: {MANIFEST_PATH}"
    )
    return tagged_good, tagged_wrong, violations


def cleanup() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        result = conn.execute(CLEANUP_SQL, {"pattern": f"{NAME_TAG}%"})
        print(f"Deleted {result.rowcount} tagged record(s) from {QUALIFIED_TABLE}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--good", type=int, default=DEFAULT_GOOD_COUNT, help="Number of good records")
    parser.add_argument("--wrong", type=int, default=DEFAULT_WRONG_COUNT, help="Number of wrong records")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Random seed for reproducibility")
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Truncate the table before inserting (otherwise upsert on email conflict)",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Delete previously inserted tagged records instead of generating new ones",
    )
    args = parser.parse_args()

    if args.cleanup:
        cleanup()
        return

    generate(args.good, args.wrong, args.seed, args.truncate)


if __name__ == "__main__":
    main()
