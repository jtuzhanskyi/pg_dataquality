"""Single source of truth for the `legal.lawyer` schema.

The synthetic data generator, the embedding pipeline, and the Great Expectations
suite builder all read from this module. Adding a new attribute should only ever
require: (1) one new `Column` entry here, (2) one new SQL migration, per
Constitution Principle IV (Extensibility via Single Source of Truth).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

EMBEDDING_MODEL_NAME = os.environ.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
EMBEDDING_DIM = 384

SCHEMA_NAME = "legal"
TABLE_NAME = "lawyer"
QUALIFIED_TABLE = f"{SCHEMA_NAME}.{TABLE_NAME}"

# Wide reference corpus of curated profiles: one (<field>, <field>_vector) column pair per
# embedded field, replacing the EAV legal.lawyer_embedding (spec 006-embedding-corpus-redesign,
# sql/005_reference_corpus_and_validation_time_encoding.sql). No FK to legal.lawyer.id.
REFERENCE_CORPUS_TABLE_NAME = "lawyer_reference_corpus"
QUALIFIED_REFERENCE_CORPUS_TABLE = f"{SCHEMA_NAME}.{REFERENCE_CORPUS_TABLE_NAME}"

# Run-scoped scratch table holding the current run's validation-time-encoded vectors
# (lawyer_id, field_name, vector) — created/truncated and repopulated within a single checkpoint
# run, never persisted across runs (src/quality/encode_batch.py).
VALIDATION_VECTOR_TABLE_NAME = "lawyer_validation_vectors"
QUALIFIED_VALIDATION_VECTOR_TABLE = f"{SCHEMA_NAME}.{VALIDATION_VECTOR_TABLE_NAME}"

# Coverage floor: a field with fewer than this many non-null reference vectors in
# legal.lawyer_reference_corpus is reported "not checkable" for the run rather than passing or
# failing (research.md R4).
MIN_REFERENCE_EXAMPLES = 10

# Cross-bucket k-th-nearest-neighbor vote pilot (spec 009-cross-bucket-knn-vote): the two
# embedded fields checked by a bucket-size-invariant k-th-NN margin vote instead of the 1-NN
# argmin used by every other embedded field (research.md R2/R3/R4).
KNN_VOTE_FIELD_PAIR: tuple[str, str] = ("practice_areas", "education")
K_NEIGHBORS: int = MIN_REFERENCE_EXAMPLES
VOTE_MARGIN: float = 0.05
assert K_NEIGHBORS <= MIN_REFERENCE_EXAMPLES


@dataclass(frozen=True)
class Column:
    name: str
    nullable: bool
    embed: bool
    is_array: bool = False


# Order matches sql/001_init_schema.sql column order (excluding id/timestamps).
COLUMNS: list[Column] = [
    Column("name", nullable=False, embed=True),
    Column("firm_name", nullable=False, embed=True),
    Column("title", nullable=False, embed=True),
    Column("email", nullable=False, embed=False),
    Column("office", nullable=False, embed=True),
    Column("practice_areas", nullable=False, embed=True, is_array=True),
    Column("phone", nullable=True, embed=False),
    Column("experience", nullable=True, embed=True),
    Column("representative_matters", nullable=True, embed=True),
    Column("education", nullable=True, embed=True),
    Column("bar_admissions", nullable=True, embed=True),
    Column("recognitions", nullable=True, embed=True),
    Column("publications", nullable=True, embed=True),
    Column("languages", nullable=True, embed=True),
]

REQUIRED_COLUMNS = [c.name for c in COLUMNS if not c.nullable]
EMBEDDED_COLUMNS = [c.name for c in COLUMNS if c.embed]


def embedding_column(column_name: str) -> str:
    return f"{column_name}_embedding"


def vector_column(column_name: str) -> str:
    return f"{column_name}_vector"


# --- Synthetic data value pools -------------------------------------------------
# Modeled on the fetched Kirkland & Ellis reference profile (reference/kirkland_dagg_sample.json)
# and public big-law naming conventions, per Constitution Principle I (Grounded Realism).

TITLES = ["Partner", "Of Counsel", "Counsel", "Senior Associate", "Associate"]

FIRMS = [
    "Kirkland & Ellis LLP",
    "Latham & Watkins LLP",
    "Skadden, Arps, Slate, Meagher & Flom LLP",
    "Sullivan & Cromwell LLP",
    "Simpson Thacher & Bartlett LLP",
    "Davis Polk & Wardwell LLP",
    "Cravath, Swaine & Moore LLP",
    "Freshfields Bruckhaus Deringer LLP",
    "Clifford Chance LLP",
    "Allen & Overy LLP",
    "Linklaters LLP",
    "White & Case LLP",
    "Weil, Gotshal & Manges LLP",
    "Gibson, Dunn & Crutcher LLP",
    "Paul, Weiss, Rifkind, Wharton & Garrison LLP",
    "Ropes & Gray LLP",
    "Wachtell, Lipton, Rosen & Katz",
    "Baker McKenzie",
]

OFFICES = [
    "London",
    "New York",
    "Chicago",
    "Washington, D.C.",
    "San Francisco",
    "Los Angeles",
    "Boston",
    "Hong Kong",
    "Singapore",
    "Munich",
    "Paris",
    "Houston",
    "Dallas",
    "Palo Alto",
    "Dubai",
]

PRACTICE_AREAS = [
    "Intellectual Property",
    "Life Sciences Intellectual Property",
    "Patent Infringement Litigation",
    "Mergers & Acquisitions",
    "Private Equity",
    "Antitrust & Competition",
    "Capital Markets",
    "Restructuring",
    "Tax",
    "Real Estate",
    "Employment Law",
    "Litigation & Dispute Resolution",
    "White Collar Defense & Investigations",
    "Banking & Finance",
    "Environmental Law",
    "Data Privacy & Cybersecurity",
    "International Trade",
    "Trademark & Copyright",
    "Standard Essential Patents & FRAND Disputes",
    "Venture Capital",
]

# Narrative templates: {practice_area} / {firm_name} / {office} are filled in by the generator.
EXPERIENCE_TEMPLATES = [
    "Strategic advisory and litigation focus on {practice_area}, including cross-border "
    "enforcement and defense coordination for multinational clients.",
    "Advises clients on {practice_area} matters spanning transactional structuring, "
    "regulatory strategy, and contentious disputes.",
    "Represents clients in high-stakes {practice_area} matters, with particular depth in "
    "novel and first-of-their-kind disputes.",
    "Focuses on {practice_area}, advising both plaintiffs and defendants across multiple "
    "jurisdictions.",
]

REPRESENTATIVE_MATTERS_TEMPLATES = [
    "{client} ({practice_area} dispute); advised on strategy and led cross-functional teams "
    "through resolution.",
    "{client} (multi-jurisdictional {practice_area} matter); coordinated with local counsel "
    "across several offices.",
    "{client} ({practice_area} enforcement action); secured a favorable outcome after "
    "extended proceedings.",
]

REPRESENTATIVE_CLIENTS = [
    "Lenovo", "Pfizer", "Alcon", "Novartis", "Regeneron", "British American Tobacco",
    "Samsung", "Qualcomm", "General Electric", "Goldman Sachs", "BlackRock", "Meta",
    "Amazon", "Shell", "Nestlé", "Siemens", "Toyota", "Unilever",
]

EDUCATION_TEMPLATES = [
    "J.D., {law_school}",
    "LL.B., {law_school}",
    "M.A., {undergrad_field}, {undergrad_school}; J.D., {law_school}",
]

LAW_SCHOOLS = [
    "Harvard Law School", "Yale Law School", "Stanford Law School", "Columbia Law School",
    "University of Cambridge", "University of Oxford", "University College London",
    "University of Chicago Law School", "NYU School of Law", "University of Bristol",
]

UNDERGRAD_SCHOOLS = [
    "Newnham College, University of Cambridge", "Princeton University", "University of Michigan",
    "London School of Economics", "University of Edinburgh",
]

UNDERGRAD_FIELDS = ["Natural Sciences", "Economics", "Political Science", "History", "Physics"]

BAR_ADMISSIONS_TEMPLATES = [
    "Solicitor of England and Wales",
    "Admitted to practice in {state}",
    "Solicitor Advocate, Higher Court (Civil Proceedings)",
    "Member of the {state} Bar",
]

US_STATES = ["New York", "California", "Illinois", "Texas", "Massachusetts", "District of Columbia"]

RECOGNITION_TEMPLATES = [
    "Tier 1 ranking, {practice_area} ({source})",
    "Recognized as a leading {practice_area} practitioner ({source})",
    "\"Hall of Fame\" attorney designation ({source})",
    "Named to the \"Ones to Watch\" list ({source})",
]

RECOGNITION_SOURCES = [
    "Chambers Global", "Chambers UK", "The Legal 500", "IAM Patent 1000",
    "Managing IP", "Benchmark Litigation", "Who's Who Legal",
]

LANGUAGES = [
    "English", "French", "German", "Mandarin", "Spanish",
    "Portuguese", "Arabic", "Japanese", "Italian", "Korean",
]

PUBLICATION_TEMPLATES = [
    "Co-authored a practice guide on {practice_area} ({year}).",
    "Contributing author, \"{practice_area} Handbook\" ({year}).",
    "Published commentary on recent developments in {practice_area} ({year}).",
]
