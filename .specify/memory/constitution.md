<!--
Sync Impact Report
- Version change: (none) → 1.0.0 (initial ratification)
- Modified principles: n/a (new constitution)
- Added sections: Core Principles (5), Technology Constraints, Development Workflow, Governance
- Removed sections: none
- Deferred TODOs: RATIFICATION_DATE set to today (2026-08-04) as the adoption date since no
  prior constitution existed.
- Follow-up: none — no non-governance intents were present in the input.
-->

# PG Quality (Lawyer Directory Data Quality Service) Constitution

## Core Principles

### I. Grounded Realism
Schema design and synthetic data generation MUST reflect real-world lawyer-profile structure,
sourced from an actual reference profile (a Kirkland & Ellis attorney page, fields: name, firm,
title, office, email, phone, practice areas, experience narrative, education, bar admissions,
recognitions/awards, representative matters, publications) rather than arbitrary placeholder
fields. Any new column MUST be justified by a real-world analogue before being added.

### II. Reproducibility
Synthetic data generation MUST be seeded and deterministic given the same seed and row count,
and all generation/embedding scripts MUST be safely re-runnable (via truncate-and-reload or
upsert semantics) without manual cleanup. Non-deterministic generation without an explicit
`--seed` override is not acceptable, because reproducible runs are required to compare data
quality results across changes.

### III. Offline-First Embeddings
Per-column vector embeddings MUST be produced by a local model (sentence-transformers) with no
external API keys or network calls required at runtime. This keeps the service runnable
offline/in CI and avoids cost or availability dependence on third-party embedding APIs.

### IV. Extensibility via Single Source of Truth
The set of columns (and which columns receive embeddings) MUST be defined in exactly one
config module, read by the data generator, the embedding pipeline, and the data-quality suite
builder alike. Adding a column or a new embedded field MUST be achievable as a small,
localized change (one config entry plus one migration) — not a multi-file rewrite scattered
across generation, embedding, and test code.

### V. Quality-Gated (NON-NEGOTIABLE)
The data-quality checkpoint (Great Expectations) MUST produce an unambiguous pass/fail result
with a non-zero process exit code on any failed expectation, so it is safely usable as a CI
gate. The suite MUST cover both structural checks (not-null, uniqueness, format) and semantic
similarity checks (via pgvector cosine distance) for near-duplicate and outlier detection —
structural checks alone are insufficient because they cannot catch semantic data quality
problems (e.g., duplicate or nonsensical records that are individually well-formed).

## Technology Constraints

- Database: PostgreSQL with the `pgvector` extension (https://github.com/pgvector/pgvector),
  provisioned locally via Docker Compose on top of a Colima-managed Docker daemon.
- Language/runtime: Python for all generation, embedding, and quality-check scripts.
- Embedding model: `sentence-transformers` `all-MiniLM-L6-v2` (384 dimensions), run locally.
- Data quality framework: Great Expectations (GX Core), targeting Postgres via a
  SQLAlchemy datasource; custom similarity checks integrated as GX expectations (e.g.
  `UnexpectedRowsExpectation` backed by raw SQL) so they execute inside the same checkpoint
  as standard expectations rather than as a disconnected side script.
- Development process: driven by the Spec Kit workflow (constitution → specify → plan →
  tasks → analyze → implement); this constitution governs that entire workflow for this
  project.

## Development Workflow

- Every feature or schema change flows through `/speckit-specify` → `/speckit-plan` →
  `/speckit-tasks` → (`/speckit-analyze` recommended) → `/speckit-implement`.
- Schema changes MUST update: the SQL migration, the shared config module (Principle IV), the
  synthetic data generator's value pools, and the Great Expectations suite in the same change.
- Before a change is considered complete, the data-quality checkpoint MUST be run against
  freshly generated data and MUST pass; a deliberately corrupted row (null required field or
  near-duplicate) MUST be used to confirm the relevant expectation actually fails (a regression
  test for the checks themselves).

## Governance

This constitution supersedes ad-hoc practice for this project. Amendments require: (1) a
documented rationale for the change, (2) a version bump per the policy below, and (3) an
updated Sync Impact Report prepended to this file. Pull requests or generated implementation
plans that conflict with a Core Principle MUST either be revised or must amend this
constitution first — silent deviation is not permitted.

Versioning policy (semantic versioning applied to governance):
- MAJOR: backward-incompatible principle removal or redefinition.
- MINOR: a new principle or materially expanded guidance is added.
- PATCH: clarifications, wording, or non-semantic refinements.

Compliance is reviewed at the `/speckit-analyze` step of every feature cycle, cross-checking
the spec and plan against these principles before implementation begins.

**Version**: 1.0.0 | **Ratified**: 2026-08-04 | **Last Amended**: 2026-08-04
