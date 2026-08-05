# Phase 0 Research: Lawyer Directory Data Quality Service

No `NEEDS CLARIFICATION` markers remained in the Technical Context — all technology choices
were already resolved via direct user decisions during specification. This document records
the rationale and alternatives considered for each, per the plan template's requirement.

## Postgres provisioning

- **Decision**: Docker Compose running the `pgvector/pgvector:pg16` image, on top of a
  Colima-managed Docker daemon (installed via Homebrew: `docker`, `docker-compose`, `colima`).
- **Rationale**: The target machine had no Docker runtime at all (no Docker CLI, no Desktop
  app, no Colima/Podman). Colima gives a real Docker daemon on macOS via CLI only, so the
  originally-preferred Docker Compose workflow (reproducible, disposable, version-pinned
  Postgres+pgvector) stays intact without requiring a GUI app install/launch step that can't be
  automated.
- **Alternatives considered**:
  - *Docker Desktop* — rejected because first-run typically requires a manual GUI
    launch/permission grant that can't be scripted.
  - *Native Homebrew Postgres + pgvector extension* — rejected because it's less portable/
    reproducible than a pinned container image, and the pgvector Homebrew formula requires
    building/linking against the exact Postgres version in use.

## Embedding model

- **Decision**: Local `sentence-transformers` model `all-MiniLM-L6-v2`, 384-dimensional
  output.
- **Rationale**: Runs fully offline with no API key, satisfying Constitution Principle III
  (Offline-First Embeddings). It's small (~80MB), fast enough to embed 1000 rows × 11 columns
  in a single local run, and its quality is sufficient for demonstrating near-duplicate/outlier
  detection on synthetic data — the use case doesn't need production-grade semantic search
  quality.
- **Alternatives considered**:
  - *OpenAI `text-embedding-3-small`* — rejected: requires an API key, incurs per-call cost and
    network dependency for ~11,000 embedding calls, and breaks the offline-first principle.
  - *Larger local sentence-transformers models (e.g. `all-mpnet-base-v2`)* — rejected for this
    feature: higher quality but slower and larger for a demo/reference dataset where
    `all-MiniLM-L6-v2` is already sufficient to separate near-duplicates from distinct records.

## Vector indexing strategy

- **Decision**: One `vector(384)` column per semantic text column, each with its own `hnsw`
  index using `vector_cosine_ops`.
- **Rationale**: HNSW is pgvector's current recommended index type for approximate nearest
  neighbor search — better query-time recall/latency tradeoff than IVFFlat, and (unlike
  IVFFlat) doesn't need to be built after a representative amount of data already exists,
  which suits a pipeline where the index is created once as part of the schema migration.
- **Alternatives considered**:
  - *IVFFlat* — rejected: requires choosing a `lists` parameter tuned to table size and
    ideally rebuilding as the table grows; adds operational complexity not justified at this
    scale.
  - *No index (sequential scan with exact cosine distance)* — rejected: works at 1000 rows but
    doesn't demonstrate the intended similarity-search capability at the scale the design
    should generalize to.
  - *A single combined "row embedding" instead of per-column embeddings* — rejected: the spec
    (User Story 3 / FR-007–FR-008) explicitly requires per-attribute semantic comparison (e.g.
    comparing practice-area text to practice-area text), which a single blended vector cannot
    support cleanly.

## Wiring similarity checks into Great Expectations

- **Decision**: Implement the near-duplicate, embedding/text-consistency, and outlier checks as
  raw SQL "bad rows" queries (using pgvector's `<=>` cosine-distance operator) supplied to GX's
  `UnexpectedRowsExpectation`, so they execute inside the same checkpoint/run as the standard
  not-null/uniqueness/format expectations.
- **Rationale**: GX has no native vector-similarity expectation. `UnexpectedRowsExpectation`
  lets a SQL query define exactly which rows are "unexpected" (count must be zero, or below an
  explicit threshold for the near-duplicate check per spec Assumptions), which keeps all
  quality signals — structural and semantic — in one checkpoint report and one pass/fail exit
  code (Constitution Principle V), rather than a separate ad hoc script that isn't part of the
  same CI gate.
- **Alternatives considered**:
  - *A fully custom GX Expectation class* — more idiomatic long-term but higher implementation
    cost than justified for three checks at this project's current scope; `UnexpectedRowsExpectation`
    is the supported, lower-effort mechanism for exactly this "arbitrary SQL defines bad rows"
    pattern.
  - *A standalone Python script outside GX* — rejected: would produce a second, disconnected
    pass/fail signal instead of a single quality gate, undermining Principle V and SC-003/SC-004.

## Synthetic data realism

- **Decision**: `Faker` combined with curated pools (firm names, titles, practice areas,
  offices) modeled on the fetched Kirkland & Ellis reference profile and public big-law naming
  conventions, rather than fully random `Faker` text for every field.
- **Rationale**: Constitution Principle I (Grounded Realism) requires the schema and data to
  reflect real-world structure; free-form `Faker` lorem-ipsum text would satisfy the not-null
  checks but produce meaningless similarity-check results (nothing would ever look like a
  plausible near-duplicate, undermining User Story 3 entirely).
- **Alternatives considered**:
  - *Pure `Faker` defaults (person/company providers only)* — rejected: doesn't produce
    legal-domain-plausible practice areas, titles, or matter narratives needed to exercise
    semantic similarity meaningfully.
  - *Scraping many real attorney profiles for training data* — rejected as disproportionate
    and unnecessary; one reference profile plus a modest curated pool is sufficient to derive
    realistic structure and vocabulary without depending on further scraping.
