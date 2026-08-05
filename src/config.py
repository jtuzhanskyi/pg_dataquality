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

# Per-row vector embeddings live in a sibling table, keyed by lawyer_id, decoupled from
# legal.lawyer's descriptive columns (spec 003-drop-embeddings-readable-reports).
EMBEDDING_ROW_TABLE_NAME = "lawyer_embedding_row"
EMBEDDING_ROW_TABLE = f"{SCHEMA_NAME}.{EMBEDDING_ROW_TABLE_NAME}"

# Reporting/quality-check view joining legal.lawyer to EMBEDDING_ROW_TABLE, exposing each
# descriptive column alongside its embedding as plain sibling columns of the same row (see
# sql/004_move_row_embeddings.sql). Used as the batch source for checks that need both, e.g.
# ExpectColumnEmbeddingToMatchReferenceSet.
EMBEDDING_VIEW_TABLE_NAME = "lawyer_with_embeddings"
EMBEDDING_VIEW_TABLE = f"{SCHEMA_NAME}.{EMBEDDING_VIEW_TABLE_NAME}"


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
