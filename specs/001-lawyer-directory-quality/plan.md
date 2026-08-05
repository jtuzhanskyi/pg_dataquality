# Implementation Plan: Lawyer Directory Data Quality Service

**Branch**: `001-lawyer-directory-quality` | **Date**: 2026-08-04 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-lawyer-directory-quality/spec.md`

## Summary

Stand up a single-schema, single-table Postgres directory (`legal.lawyer`) modeled on real
law-firm attorney profile pages, populate it with 1000 reproducible synthetic records, give
every descriptive column a local vector embedding via `pgvector`, and gate the whole thing with
a Great Expectations suite that checks both structural completeness (not-null, uniqueness) and
semantic quality (near-duplicate/outlier detection via cosine similarity). A single config
module drives the generator, the embedder, and the GX suite so new columns are a one-touch-point
change (Constitution Principle IV).

## Technical Context

**Language/Version**: Python 3.11+ (all scripts); PostgreSQL 16 (server)

**Primary Dependencies**: `psycopg2`/SQLAlchemy (DB access), `Faker` (synthetic data),
`sentence-transformers` (local embeddings), `great_expectations` (GX Core, data quality),
`pgvector` Postgres extension (vector storage/similarity)

**Storage**: PostgreSQL 16 with the `pgvector` extension, run via Docker Compose on a
Colima-managed Docker daemon; single schema `legal`, single table `legal.lawyer`

**Testing**: Great Expectations checkpoint run (`pytest` optionally wraps it for CI, but the
GX checkpoint itself is the primary quality gate per Constitution Principle V)

**Target Platform**: Local developer machine / CI runner (Linux or macOS), containerized DB

**Project Type**: Single data-pipeline project (generator + embedder + quality-check scripts
against one database) — no frontend, no exposed network API

**Performance Goals**: Generate 1000 records and embed all descriptive columns in well under
5 minutes end-to-end (SC-001); similarity queries return in low-latency (sub-second) thanks to
HNSW indexes, though no hard SLA is required at this dataset size

**Constraints**: Offline-capable (no external API keys/network calls for embeddings, per
Constitution Principle III); reproducible via fixed random seed (Principle II); quality
checkpoint must exit non-zero on failure for CI use (Principle V)

**Scale/Scope**: 1000 rows initially (configurable count); 1 table, 11 embedded text columns;
single-machine/local-Docker scope, no multi-tenant or distributed requirements

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|---|---|---|
| I. Grounded Realism | Schema columns and synthetic value pools are derived from the fetched Kirkland & Ellis attorney profile (spec Input) | PASS |
| II. Reproducibility | Generator takes `--seed`; re-run is truncate-or-upsert, not ad hoc | PASS (enforced in data-model/quickstart) |
| III. Offline-First Embeddings | `sentence-transformers` `all-MiniLM-L6-v2` runs locally, no API key | PASS |
| IV. Extensibility / Single Source of Truth | All columns defined in one `config.py`, read by generator/embedder/GX suite builder | PASS (see Project Structure) |
| V. Quality-Gated | GX checkpoint covers not-null + uniqueness + similarity, non-zero exit on failure | PASS (see data-model.md / quickstart.md) |

No violations — Complexity Tracking table is not needed.

## Project Structure

### Documentation (this feature)

```text
specs/001-lawyer-directory-quality/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md         # Phase 1 output
└── tasks.md              # Phase 2 output (/speckit-tasks — not created here)
```

(No `contracts/` directory: this feature has no external API/network interface — it is an
internal data pipeline consumed via scripts and the database itself, not a service with a
public contract.)

### Source Code (repository root)

```text
pg_quality/
├── docker-compose.yml            # pgvector/pgvector:pg16 container + named volume
├── .env.example                  # DB host/port/user/password/db name, EMBEDDING_MODEL
├── requirements.txt               # psycopg2-binary, sqlalchemy, faker, sentence-transformers,
│                                   #   great_expectations, numpy
├── sql/
│   └── 001_init_schema.sql       # CREATE EXTENSION vector; CREATE SCHEMA legal;
│                                   #   CREATE TABLE legal.lawyer; HNSW indexes
├── src/
│   ├── config.py                  # single source of truth: column list + embedding metadata
│   │                               #   + synthetic-data value pools (firms/titles/practice
│   │                               #   areas/offices)
│   ├── db.py                      # SQLAlchemy engine/session helper shared by all scripts
│   ├── generate_synthetic_data.py # Faker-based generator; CLI: --count 1000 --seed --truncate
│   ├── generate_embeddings.py     # sentence-transformers encoder; fills vector columns
│   └── quality/
│       ├── suite.py               # builds GX ExpectationSuite from config.py column list
│       ├── similarity_checks.py   # pgvector cosine-distance SQL (duplicates, null-consistency,
│       │                           #   outliers) wired in as GX UnexpectedRowsExpectation
│       └── run_checks.py          # CLI: runs the GX checkpoint, prints summary, exits non-zero
│                                   #   on failure, writes Data Docs HTML
├── great_expectations/            # GX FileDataContext (scaffolded on first run of run_checks.py)
├── reference/
│   └── kirkland_dagg_sample.json # fetched reference profile used to seed realistic value pools
└── specs/                         # spec-kit artifacts (this directory tree)
```

**Structure Decision**: Single-project layout (no frontend/backend split, no mobile target) —
this is a self-contained data pipeline: one Postgres database, one Python package of scripts
(`src/`), driven entirely by CLI invocations and the shared `config.py`. Chosen over a
multi-package/service split because the scope (one table, three pipeline stages: generate →
embed → check) does not warrant the added indirection of separate services.

## Complexity Tracking

*No Constitution Check violations — table intentionally omitted.*
