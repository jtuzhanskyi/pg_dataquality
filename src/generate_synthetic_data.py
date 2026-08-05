"""Populate legal.lawyer with reproducible, realistic synthetic records.

Usage:
    python -m src.generate_synthetic_data --count 1000 --seed 42 --truncate
"""

from __future__ import annotations

import argparse
import random
import string

from faker import Faker
from sqlalchemy import text

from src.config import (
    BAR_ADMISSIONS_TEMPLATES,
    EDUCATION_TEMPLATES,
    EXPERIENCE_TEMPLATES,
    FIRMS,
    LANGUAGES,
    LAW_SCHOOLS,
    OFFICES,
    PRACTICE_AREAS,
    PUBLICATION_TEMPLATES,
    QUALIFIED_TABLE,
    RECOGNITION_SOURCES,
    RECOGNITION_TEMPLATES,
    REPRESENTATIVE_CLIENTS,
    REPRESENTATIVE_MATTERS_TEMPLATES,
    TITLES,
    UNDERGRAD_FIELDS,
    UNDERGRAD_SCHOOLS,
    US_STATES,
)
from src.db import get_engine


def build_record(faker: Faker, rng: random.Random, index: int) -> dict:
    name = faker.name()
    firm_name = rng.choice(FIRMS)
    title = rng.choice(TITLES)
    office = rng.choice(OFFICES)
    practice_areas = rng.sample(PRACTICE_AREAS, k=rng.randint(1, 3))
    primary_area = practice_areas[0]

    local_part = "".join(ch for ch in name.lower() if ch in string.ascii_lowercase + " ").replace(
        " ", "."
    )
    email = f"{local_part}.{index}@{firm_name.split(',')[0].split(' ')[0].lower()}.com"

    education_template = rng.choice(EDUCATION_TEMPLATES)
    education = education_template.format(
        law_school=rng.choice(LAW_SCHOOLS),
        undergrad_school=rng.choice(UNDERGRAD_SCHOOLS),
        undergrad_field=rng.choice(UNDERGRAD_FIELDS),
    )

    bar_admissions = "; ".join(
        rng.choice(BAR_ADMISSIONS_TEMPLATES).format(state=rng.choice(US_STATES))
        for _ in range(rng.randint(1, 2))
    )

    recognitions = "; ".join(
        rng.choice(RECOGNITION_TEMPLATES).format(
            practice_area=primary_area, source=rng.choice(RECOGNITION_SOURCES)
        )
        for _ in range(rng.randint(1, 3))
    )

    representative_matters = "; ".join(
        rng.choice(REPRESENTATIVE_MATTERS_TEMPLATES).format(
            client=rng.choice(REPRESENTATIVE_CLIENTS), practice_area=primary_area
        )
        for _ in range(rng.randint(1, 3))
    )

    publications = "; ".join(
        rng.choice(PUBLICATION_TEMPLATES).format(
            practice_area=primary_area, year=rng.randint(2018, 2025)
        )
        for _ in range(rng.randint(0, 2))
    ) or None

    languages = ", ".join(rng.sample(LANGUAGES, k=rng.randint(1, 3)))

    return {
        "name": name,
        "firm_name": firm_name,
        "title": title,
        "practice_areas": practice_areas,
        "email": email,
        "phone": faker.phone_number(),
        "office": office,
        "experience": rng.choice(EXPERIENCE_TEMPLATES).format(practice_area=primary_area),
        "representative_matters": representative_matters,
        "education": education,
        "bar_admissions": bar_admissions,
        "recognitions": recognitions,
        "publications": publications,
        "languages": languages,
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


def generate(count: int, seed: int, truncate: bool) -> None:
    faker = Faker()
    faker.seed_instance(seed)
    rng = random.Random(seed)

    engine = get_engine()
    with engine.begin() as conn:
        if truncate:
            conn.execute(text(f"TRUNCATE {QUALIFIED_TABLE} RESTART IDENTITY"))

        records = [build_record(faker, rng, i) for i in range(count)]
        conn.execute(INSERT_SQL, records)

    print(f"Inserted/updated {count} records in {QUALIFIED_TABLE} (seed={seed}).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000, help="Number of records to generate")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Truncate the table before inserting (otherwise upsert on email conflict)",
    )
    args = parser.parse_args()
    generate(args.count, args.seed, args.truncate)


if __name__ == "__main__":
    main()
